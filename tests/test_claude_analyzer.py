"""
Test claude_analyzer with real market data (yfinance) and real DB news sentiment.
Runs 4 tickers: AMD, NVDA, TSLA, XOM
"""
import asyncio
import json
import logging

import anthropic

from app.core.config import settings
from app.services.market_data import fetch_all_stocks
from app.services.claude_analyzer import _fetch_news_sentiment, _analyze_ticker

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(message)s")
logger = logging.getLogger(__name__)

TEST_TICKERS = ["AMD", "NVDA", "TSLA", "XOM"]


async def main():
    print("=== Claude Analyzer — 4-ticker live test ===\n")

    # Step 1: fetch real market data from yfinance
    print(f"[market] fetching {TEST_TICKERS} from yfinance ...")
    raw = fetch_all_stocks(tickers=TEST_TICKERS)
    stock_data = raw["results"]
    failed = raw["failed"]

    if failed:
        print(f"[market] WARNING: failed tickers: {failed}")
    print(f"[market] fetched: {list(stock_data.keys())}\n")

    if not stock_data:
        print("[FAIL] no market data, aborting")
        return

    # Step 2: fetch news sentiment from DB + call Claude for each ticker
    client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)

    results = []
    from app.core.database import AsyncSessionLocal

    for ticker, ticker_data in stock_data.items():
        print(f"[{ticker}] fetching news from DB ...")
        async with AsyncSessionLocal() as session:
            news = await _fetch_news_sentiment(session, ticker)
        print(f"[{ticker}] news articles: {news['article_count']} | avg sentiment: {news['avg_score']}")

        print(f"[{ticker}] calling Claude API ...")
        result = await _analyze_ticker(client, ticker_data, news)

        if result is None:
            print(f"[{ticker}] FAIL — Claude returned None\n")
            continue

        results.append(result)
        direction = result.get("direction", "?")
        confidence = result.get("confidence_score", 0)
        pattern = result.get("pattern_name", "—")
        target = result.get("target_price")
        sl = result.get("stop_loss")
        price = result.get("price_at_signal")

        print(f"[{ticker}] {direction} | confidence: {confidence:.2f} | pattern: {pattern}")
        print(f"[{ticker}] price: {price} | target: {target} | stop: {sl}")
        print(f"[{ticker}] reasoning: {result.get('reasoning', '')[:120]}...")
        print()

    # Summary
    print("=" * 50)
    print(f"SUMMARY: {len(results)}/{len(stock_data)} succeeded\n")
    for r in results:
        ticker = r["ticker"]
        direction = r["direction"]
        confidence = r.get("confidence_score", 0)
        mark = "✓" if direction in ("LONG", "SHORT") else "·"
        print(f"  {mark} {ticker:6s} {direction:7s} confidence={confidence:.2f}")

    signals = [r for r in results if r["direction"] in ("LONG", "SHORT")]
    print(f"\nActionable signals (LONG/SHORT): {len(signals)}")
    for s in signals:
        print(f"  → {s['ticker']} {s['direction']} | target={s['target_price']} | stop={s['stop_loss']}")


if __name__ == "__main__":
    asyncio.run(main())
