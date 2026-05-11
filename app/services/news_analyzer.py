import json
import logging
from datetime import datetime, timezone

from google import genai
from google.genai import types
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.news import NewsArticle

logger = logging.getLogger(__name__)

TICKERS = ["NVDA", "AMD", "TSM", "TSLA", "PLTR", "AMZN", "NFLX", "XOM", "CVX", "JPM", "GS", "COIN"]

SYSTEM_PROMPT = f"""You are a professional financial analyst specializing in US equities.
You will receive a batch of news articles. For each article, identify which of the following tickers are relevant: {", ".join(TICKERS)}.
Then provide a sentiment analysis for each relevant ticker.

Rules:
- Only include tickers that are meaningfully affected by the article.
- sentiment_score must be a float between -1.0 (very bearish) and 1.0 (very bullish), 0.0 means neutral.
- key_points must be a list of 1-3 concise English strings explaining why.
- If an article is not relevant to any of the listed tickers, return an empty analyses list for it.
- Return results for every news_id provided, even if analyses is empty.
"""

RESPONSE_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "news_id": {"type": "integer"},
            "analyses": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "ticker": {"type": "string"},
                        "sentiment_score": {"type": "number"},
                        "key_points": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                    "required": ["ticker", "sentiment_score", "key_points"],
                },
            },
        },
        "required": ["news_id", "analyses"],
    },
}


def _build_prompt(articles: list[NewsArticle]) -> str:
    lines = ["Analyze the following news articles:\n"]
    for article in articles:
        lines.append(f"[news_id: {article.id}]")
        lines.append(f"Title: {article.title}")
        if article.content:
            lines.append(f"Summary: {article.content}")
        if article.source:
            lines.append(f"Source: {article.source}")
        lines.append("")
    return "\n".join(lines)


async def _fetch_unanalyzed(session: AsyncSession, limit: int | None = None) -> list[NewsArticle]:
    """Return articles that have not been analyzed yet."""
    query = select(NewsArticle).where(
        NewsArticle.is_analyzed == False
    ).order_by(NewsArticle.published_at.desc())

    if limit:
        query = query.limit(limit)

    result = await session.execute(query)
    return list(result.scalars().all())


async def _save_sentiments(session: AsyncSession, results: list[dict]) -> int:
    saved = 0
    now = datetime.now(timezone.utc).replace(tzinfo=None)

    for item in results:
        news_id = item.get("news_id")
        for analysis in item.get("analyses", []):
            ticker = analysis.get("ticker")
            if ticker not in TICKERS:
                continue
            await session.execute(
                text("""
                    INSERT INTO news_sentiment (news_id, ticker, sentiment_score, key_points, analyzed_at)
                    VALUES (:news_id, :ticker, :sentiment_score, CAST(:key_points AS jsonb), :analyzed_at)
                    ON CONFLICT DO NOTHING
                """),
                {
                    "news_id": news_id,
                    "ticker": ticker,
                    "sentiment_score": analysis.get("sentiment_score"),
                    "key_points": json.dumps(analysis.get("key_points", [])),
                    "analyzed_at": now,
                },
            )
            saved += 1

    # Mark all analyzed articles regardless of whether they had relevant tickers
    analyzed_ids = [item.get("news_id") for item in results]
    if analyzed_ids:
        await session.execute(
            text("UPDATE news_articles SET is_analyzed = TRUE WHERE id = ANY(:ids)"),
            {"ids": analyzed_ids},
        )

    await session.commit()
    return saved


async def run_news_analysis(limit: int | None = None) -> None:
    """Fetch unanalyzed articles, send to Gemini, and store sentiment results."""
    logger.info("News analysis started")

    async with AsyncSessionLocal() as session:
        articles = await _fetch_unanalyzed(session, limit=limit)

    if not articles:
        logger.info("No unanalyzed articles found, skipping")
        return

    logger.info("Sending %d articles to Gemini for analysis", len(articles))

    client = genai.Client(api_key=settings.GEMINI_API_KEY)
    prompt = _build_prompt(articles)

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            response_mime_type="application/json",
            response_schema=RESPONSE_SCHEMA,
            temperature=0.1,
        ),
    )

    results = json.loads(response.text)

    async with AsyncSessionLocal() as session:
        saved = await _save_sentiments(session, results)

    logger.info("News analysis done. saved=%d sentiment records", saved)
