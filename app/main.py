import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router as api_router
from app.core.database import engine, AsyncSessionLocal
from app.services.market_data import fetch_all_stocks
from app.services.news_fetcher import run_news_fetch
from app.services.news_analyzer import run_news_analysis
from app.services.claude_analyzer import run_claude_analysis
from app.services.email_reporter import send_trading_report

TEMPLATES_DIR = Path(__file__).parent / "templates"
STATIC_DIR = Path(__file__).parent / "static"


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

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(api_router)


@app.get("/")
async def root():
    return FileResponse(TEMPLATES_DIR / "dashboard.html")


@app.get("/dashboard")
async def dashboard():
    return FileResponse(TEMPLATES_DIR / "dashboard.html")


@app.get("/stock")
async def stock():
    return FileResponse(TEMPLATES_DIR / "detail.html")


@app.get("/news")
async def news():
    return FileResponse(TEMPLATES_DIR / "news.html")


@app.get("/positions")
async def positions():
    return FileResponse(TEMPLATES_DIR / "positions.html")


@app.get("/health")
async def health_check():
    return {"status": "ok"}


@app.post("/run-analysis")
async def run_analysis():
    """Run the full pipeline: market data → news → Claude analysis → email report."""
    stock_data, _ = await asyncio.gather(
        asyncio.to_thread(fetch_all_stocks),
        run_news_fetch(),
    )
    await run_news_analysis()
    await run_claude_analysis(stock_data["results"])

    async with AsyncSessionLocal() as db:
        await send_trading_report(db)

    return {"status": "done"}
