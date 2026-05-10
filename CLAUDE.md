# Trading Application

Personal US stock analysis tool built with FastAPI, PostgreSQL (Neon), and Claude AI.

## Code Style

- **All comments in code must be written in English.** This applies to inline comments, docstrings, and any explanatory text inside source files.

## Tech Stack
- **Backend**: FastAPI + Python 3.11
- **Database**: PostgreSQL on Neon (async via asyncpg + SQLAlchemy 2.0)
- **Migrations**: Alembic
- **AI Analysis**: Anthropic Claude API
- **Market Data**: yfinance (1h/4h OHLCV) + ta (technical indicators)
- **News Data**: Finnhub (company news per ticker + general news)
- **Scheduler**: EC2 crontab（排程邏輯不放在 app 裡）
- **Email**: aiosmtplib + Jinja2

## Project Structure

```
app/
├── models/      # SQLAlchemy ORM models (DB layer)
├── services/    # Business logic (data fetching, AI analysis, email)
│   ├── market_data.py   # yfinance OHLCV + ta indicators for 12 tickers
│   └── news_fetcher.py  # Finnhub company & general news → news_articles table
├── api/         # FastAPI route handlers
└── core/        # Config, database session
```

## Service Notes

### market_data.py
- Entry point: `fetch_all_stocks()` — returns `{ results, failed }`
- 1h data fetched from yfinance, resampled to 4h internally
- Returns latest indicator values only (not full history), plus last 200 1h / 100 4h OHLCV bars

### news_fetcher.py
- Entry point: `run_news_fetch()` — async, meant to be called by EC2 crontab every 15 min
- Company news: Finnhub company-news API, last 24h, all 12 tickers
- General news: Finnhub general API, filtered to Reuters / Bloomberg / CNBC / WSJ only
- Deduplication: `ON CONFLICT (url) DO NOTHING`

## Common Commands

```bash
# Run development server
uvicorn app.main:app --reload

# Run Alembic migration
alembic upgrade head

# Generate new migration after model changes
alembic revision --autogenerate -m "description"
```
