"""Quick smoke test for news_analyzer service. Run with: python tests/test_news_analyzer.py"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import asyncio
import logging

logging.basicConfig(level=logging.INFO)

from app.services.news_analyzer import run_news_analysis
from app.core.database import AsyncSessionLocal
from sqlalchemy import text


async def main():
    await run_news_analysis(limit=20)

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT COUNT(*) FROM news_sentiment")
        )
        total = result.scalar()

        result = await session.execute(
            text("""
                SELECT ns.ticker, ns.sentiment_score, ns.key_points, na.title
                FROM news_sentiment ns
                JOIN news_articles na ON ns.news_id = na.id
                ORDER BY ns.analyzed_at DESC
                LIMIT 10
            """)
        )
        rows = result.fetchall()

    print(f"\nTotal sentiment records in DB: {total}")
    print("\nLatest 10 sentiment records:")
    for row in rows:
        print(f"  [{row.ticker}] score={row.sentiment_score} | {row.title[:50]}...")
        print(f"    key_points: {row.key_points}")


asyncio.run(main())
