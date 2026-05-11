import logging
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal

logger = logging.getLogger(__name__)

TICKERS = ["NVDA", "AMD", "TSM", "TSLA", "PLTR", "AMZN", "NFLX", "XOM", "CVX", "JPM", "GS", "COIN"]

GENERAL_NEWS_SOURCES = {"Reuters", "Bloomberg", "CNBC", "The Wall Street Journal"}

FINNHUB_BASE = "https://finnhub.io/api/v1"


def _naive_utc(dt: datetime) -> datetime:
    """Convert timezone-aware datetime to naive UTC for DB storage."""
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _date_str(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d")


def _is_within_24h(unix_ts: int) -> bool:
    published = datetime.fromtimestamp(unix_ts, tz=timezone.utc)
    return datetime.now(timezone.utc) - published <= timedelta(hours=24)


async def _save_articles(session: AsyncSession, articles: list[dict]) -> int:
    if not articles:
        return 0

    saved = 0
    for article in articles:
        result = await session.execute(
            text("""
                INSERT INTO news_articles (url, title, content, source, published_at, fetched_at)
                VALUES (:url, :title, :content, :source, :published_at, :fetched_at)
                ON CONFLICT (url) DO NOTHING
            """),
            article,
        )
        saved += result.rowcount

    await session.commit()
    return saved


async def _fetch_company_news(client: httpx.AsyncClient, ticker: str) -> list[dict]:
    now = datetime.now(timezone.utc)
    params = {
        "symbol": ticker,
        "from": _date_str(now - timedelta(hours=24)),
        "to": _date_str(now),
        "token": settings.FINNHUB_API_KEY,
    }
    resp = await client.get(f"{FINNHUB_BASE}/company-news", params=params)
    resp.raise_for_status()

    fetched_at = now
    articles = []
    for item in resp.json():
        if not _is_within_24h(item.get("datetime", 0)):
            continue
        articles.append({
            "url": item["url"],
            "title": item.get("headline", ""),
            "content": item.get("summary") or None,
            "source": item.get("source") or None,
            "published_at": _naive_utc(datetime.fromtimestamp(item["datetime"], tz=timezone.utc)),
            "fetched_at": _naive_utc(fetched_at),
        })
        if len(articles) >= 2:
            break
    return articles


async def _fetch_general_news(client: httpx.AsyncClient) -> list[dict]:
    params = {"category": "general", "token": settings.FINNHUB_API_KEY}
    resp = await client.get(f"{FINNHUB_BASE}/news", params=params)
    resp.raise_for_status()

    fetched_at = datetime.now(timezone.utc)
    articles = []
    for item in resp.json():
        source = item.get("source", "")
        if source not in GENERAL_NEWS_SOURCES:
            continue
        if not _is_within_24h(item.get("datetime", 0)):
            continue
        articles.append({
            "url": item["url"],
            "title": item.get("headline", ""),
            "content": item.get("summary") or None,
            "source": source,
            "published_at": _naive_utc(datetime.fromtimestamp(item["datetime"], tz=timezone.utc)),
            "fetched_at": _naive_utc(fetched_at),
        })
        if len(articles) >= 10:
            break
    return articles


async def run_news_fetch(tickers: list[str] | None = None) -> None:
    """Fetch company and general news, deduplicate by URL, and persist to DB."""
    logger.info("News fetch started")
    total_saved = 0
    target_tickers = tickers or TICKERS

    async with httpx.AsyncClient(timeout=15) as client:
        async with AsyncSessionLocal() as session:
            # Company news — one ticker at a time
            for ticker in target_tickers:
                try:
                    articles = await _fetch_company_news(client, ticker)
                    saved = await _save_articles(session, articles)
                    logger.info("%s: fetched %d articles, saved %d new", ticker, len(articles), saved)
                    total_saved += saved
                except Exception as exc:
                    logger.error("Failed to fetch news for %s: %s", ticker, exc)

            # General news
            try:
                articles = await _fetch_general_news(client)
                saved = await _save_articles(session, articles)
                logger.info("General news: fetched %d articles, saved %d new", len(articles), saved)
                total_saved += saved
            except Exception as exc:
                logger.error("Failed to fetch general news: %s", exc)

    logger.info("News fetch done. total_saved=%d", total_saved)
