"""Quick smoke test for news_fetcher service. Run with: python tests/test_news_fetcher.py"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import asyncio
from app.services.news_fetcher import run_news_fetch
from app.core.database import AsyncSessionLocal
from sqlalchemy import text


async def main():
    print("Fetching news...")
    await run_news_fetch(tickers=["NVDA", "TSLA"])

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            text("SELECT COUNT(*) FROM news_articles")
        )
        total = result.scalar()

        result = await session.execute(
            text("SELECT title, source, published_at FROM news_articles ORDER BY fetched_at DESC LIMIT 10")
        )
        rows = result.fetchall()

    print(f"\nTotal articles in DB: {total}")
    print("\nLatest 10 articles:")
    for row in rows:
        print(f"  [{row.source}] {row.title[:60]}... ({row.published_at})")


asyncio.run(main())
