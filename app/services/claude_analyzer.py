import json
import logging
from datetime import datetime, timedelta, timezone

import anthropic

from app.core.config import settings, TICKERS
from app.core.database import AsyncSessionLocal
from sqlalchemy import text

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are a professional futures trading analyst specializing in short-term \
swing trading on 1-hour and 4-hour timeframes.

Trading context:
- Instruments: perpetual futures contracts (can go LONG or SHORT)
- Leverage is used — precise stop-loss placement is critical
- Capital preservation takes priority over maximizing gains

Analysis rules:
- Use 4H trend and structure as the primary direction filter
- Use 1H for entry timing and pattern confirmation
- Only output LONG or SHORT when the setup is clear; otherwise NEUTRAL
- Stop-loss must be placed at a logical structure level (S/R, swing high/low)
- Minimum acceptable Risk:Reward is 1:1.5

Preferred patterns (in priority order):
1. Breakout with momentum confirmation
2. Pullback to key 4H level on 1H timeframe
3. Trend continuation after consolidation

News sentiment is supplementary — technical structure takes priority.

Output valid JSON only. No markdown, no explanation outside the JSON.
Required schema:
{
  "ticker": string,
  "direction": "LONG" | "SHORT" | "NEUTRAL",
  "confidence_score": float (0.0 to 1.0),
  "pattern_name": string,
  "price_at_signal": float,
  "target_price": float or null,
  "stop_loss": float or null,
  "reasoning": string[] (3 to 5 bullets, each under 20 words, covering: structure, momentum, and risk)
}"""


async def _fetch_news_sentiment(session, ticker: str) -> dict:
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).replace(tzinfo=None)

    result = await session.execute(
        text("""
            SELECT ns.sentiment_score, ns.key_points, na.title
            FROM news_sentiment ns
            JOIN news_articles na ON ns.news_id = na.id
            WHERE ns.ticker = :ticker AND ns.analyzed_at >= :cutoff
            ORDER BY ns.analyzed_at DESC
            LIMIT 5
        """),
        {"ticker": ticker, "cutoff": cutoff},
    )
    rows = result.fetchall()

    if not rows:
        return {"avg_score": None, "article_count": 0, "headlines": []}

    scores = [float(r.sentiment_score) for r in rows if r.sentiment_score is not None]
    avg_score = round(sum(scores) / len(scores), 3) if scores else None

    return {
        "avg_score": avg_score,
        "article_count": len(rows),
        "headlines": [
            {
                "score": float(r.sentiment_score),
                "title": r.title,
                "key_points": r.key_points or [],
            }
            for r in rows
            if r.sentiment_score is not None
        ],
    }


def _build_prompt(ticker_data: dict, news: dict) -> str:
    ticker = ticker_data["ticker"]
    price = ticker_data["current_price"]
    ind_1h = ticker_data["indicators"]["1h"]
    ind_4h = ticker_data["indicators"]["4h"]
    ohlcv_1h = ticker_data["ohlcv"]["1h"][-48:]
    ohlcv_4h = ticker_data["ohlcv"]["4h"][-50:]

    lines = [f"Analyze {ticker} for a futures swing trade.", f"Current price: {price}\n"]

    lines.append("### 4H Indicators")
    lines.append(f"EMA20: {ind_4h['ema20']} | EMA50: {ind_4h['ema50']}")
    lines.append(f"RSI14: {ind_4h['rsi14']}")
    lines.append(f"MACD: {ind_4h['macd']} | Signal: {ind_4h['macd_signal']} | Hist: {ind_4h['macd_hist']}")
    lines.append(f"Stoch K: {ind_4h['stoch_k']} | D: {ind_4h['stoch_d']}")
    lines.append(f"BB Upper: {ind_4h['bb_upper']} | Mid: {ind_4h['bb_mid']} | Lower: {ind_4h['bb_lower']}")
    lines.append(f"ATR14: {ind_4h['atr14']} | Volume MA20: {ind_4h['volume_ma20']}\n")

    lines.append("### 1H Indicators")
    lines.append(f"EMA20: {ind_1h['ema20']} | EMA50: {ind_1h['ema50']}")
    lines.append(f"RSI14: {ind_1h['rsi14']}")
    lines.append(f"MACD: {ind_1h['macd']} | Signal: {ind_1h['macd_signal']} | Hist: {ind_1h['macd_hist']}")
    lines.append(f"Stoch K: {ind_1h['stoch_k']} | D: {ind_1h['stoch_d']}")
    lines.append(f"BB Upper: {ind_1h['bb_upper']} | Mid: {ind_1h['bb_mid']} | Lower: {ind_1h['bb_lower']}")
    lines.append(f"ATR14: {ind_1h['atr14']} | Volume MA20: {ind_1h['volume_ma20']}\n")

    lines.append("### Recent 4H OHLCV (last 50 bars)")
    lines.append(json.dumps(ohlcv_4h))

    lines.append("\n### Recent 1H OHLCV (last 48 bars)")
    lines.append(json.dumps(ohlcv_1h))

    lines.append("\n### News Sentiment (last 24h)")
    if news["article_count"] > 0:
        lines.append(f"Average score: {news['avg_score']} | Articles: {news['article_count']}")
        for h in news["headlines"]:
            lines.append(f"  [{h['score']:+.2f}] {h['title']}")
            for point in h["key_points"]:
                lines.append(f"    - {point}")
    else:
        lines.append("No recent news available.")

    return "\n".join(lines)


async def _analyze_ticker(client: anthropic.AsyncAnthropic, ticker_data: dict, news: dict) -> dict | None:
    ticker = ticker_data["ticker"]
    prompt = _build_prompt(ticker_data, news)

    try:
        response = await client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            system=[{
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }],
            messages=[{"role": "user", "content": prompt}],
        )

        text_block = next((b for b in response.content if b.type == "text"), None)
        if not text_block:
            logger.warning("No text content in Claude response for %s", ticker)
            return None

        raw = text_block.text.strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()

        result = json.loads(raw)
        result["ticker"] = ticker
        return result

    except json.JSONDecodeError as exc:
        logger.warning("Failed to parse Claude JSON for %s: %s", ticker, exc)
        return None
    except anthropic.APIError as exc:
        logger.warning("Claude API error for %s: %s", ticker, exc)
        return None


async def _save_signal(session, result: dict) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    await session.execute(
        text("""
            INSERT INTO trade_signals
                (ticker, direction, confidence_score, pattern_name,
                 price_at_signal, target_price, stop_loss, reasoning, created_at)
            VALUES
                (:ticker, :direction, :confidence_score, :pattern_name,
                 :price_at_signal, :target_price, :stop_loss, :reasoning, :created_at)
        """),
        {
            "ticker": result["ticker"],
            "direction": result["direction"],
            "confidence_score": result.get("confidence_score"),
            "pattern_name": result.get("pattern_name"),
            "price_at_signal": result.get("price_at_signal"),
            "target_price": result.get("target_price"),
            "stop_loss": result.get("stop_loss"),
            "reasoning": "\n".join(result["reasoning"]) if isinstance(result.get("reasoning"), list) else result.get("reasoning"),
            "created_at": now,
        },
    )
    await session.commit()


async def run_claude_analysis(stock_data: dict) -> None:
    """Analyze each ticker with Claude and save LONG/SHORT signals to DB."""
    logger.info("Claude analysis started for %d tickers", len(stock_data))

    client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)
    saved = 0

    for ticker, ticker_data in stock_data.items():
        async with AsyncSessionLocal() as session:
            news = await _fetch_news_sentiment(session, ticker)

        result = await _analyze_ticker(client, ticker_data, news)

        if result is None:
            continue

        direction = result.get("direction", "NEUTRAL")
        logger.info(
            "%s → %s | confidence: %.2f | pattern: %s",
            ticker, direction,
            result.get("confidence_score", 0),
            result.get("pattern_name", "—"),
        )

        async with AsyncSessionLocal() as session:
            await _save_signal(session, result)
        if direction in ("LONG", "SHORT"):
            saved += 1

    logger.info("Claude analysis done. saved=%d signals", saved)
