from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.database import engine, AsyncSessionLocal
from app.services.market_data import fetch_all_stocks
from app.services.news_fetcher import run_news_fetch
from app.services.news_analyzer import run_news_analysis
from app.services.claude_analyzer import run_claude_analysis
from app.services.email_reporter import send_trading_report


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup — verify DB connection
    async with engine.connect() as conn:
        await conn.run_sync(lambda _: None)  # ping
    print("Starting Trading Analysis App... DB connected.")
    yield
    # Shutdown — close connection pool
    await engine.dispose()
    print("Shutting down... DB connection closed.")


app = FastAPI(
    title="Trading Analysis",
    description="Personal US Stock Analysis Tool",
    version="0.1.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.post("/run-analysis")
async def run_analysis():
    """Run the full pipeline: market data → news → Claude analysis → email report."""
    stock_data = fetch_all_stocks()
    await run_news_fetch()
    await run_news_analysis()
    await run_claude_analysis(stock_data["results"])

    async with AsyncSessionLocal() as db:
        await send_trading_report(db)

    return {"status": "done"}
