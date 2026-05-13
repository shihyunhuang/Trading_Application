# Trading Application

Personal US stock analysis tool built with FastAPI, PostgreSQL (Neon), and Claude AI.

## Code Style

- **All comments in code must be written in English.** This applies to inline comments, docstrings, and any explanatory text inside source files.

## Tech Stack
- **Backend**: FastAPI + Python 3.11
- **Database**: PostgreSQL on Neon (async via asyncpg + SQLAlchemy 2.0)
- **AI Analysis**: Anthropic Claude API
- **Market Data**: yfinance (1h/4h OHLCV) + ta (technical indicators)
- **News Data**: Finnhub (company news per ticker + general news)
- **Scheduler**: EC2 crontab(Scheduling logic is not placed within the app)
- **Email**: aiosmtplib (Gmail SMTP, App Password)
- **Frontend**: TradingView Lightweight Charts + FastAPI serving static HTML (planned)

## Project Structure

```
app/
├── models/      # SQLAlchemy ORM models (DB layer)
├── services/    # Business logic (data fetching, AI analysis, email)
│   ├── market_data.py    # yfinance OHLCV + ta indicators for 12 tickers
│   ├── news_fetcher.py   # Finnhub company & general news → news_articles table
│   ├── news_analyzer.py  # Gemini news sentiment analysis → news_sentiment table
│   ├── claude_analyzer.py # Claude technical analysis → trade_signals table
│   └── email_reporter.py  # Gmail HTML report → sends after Claude analysis
├── api/         # FastAPI route handlers
└── core/        # Config, database session
```

**To add/remove tickers**: edit `TICKERS` in `app/core/config.py` — all services import from there.

## Analysis Architecture

- **Market data**: Claude API — technical indicator analysis per ticker, one ticker at a time
- **News sentiment**: Gemini 2.5 Flash — batch analyze all unanalyzed articles, identify relevant tickers, score -1.0 to 1.0
- **News is supplementary**: Finnhub free tier only provides short summaries, not full articles. News sentiment is reference only, not primary signal.

## Service Notes

### market_data.py
- Entry point: `fetch_all_stocks()` — returns `{ results, failed }`
- 1h data fetched from yfinance, resampled to 4h internally
- Returns latest indicator values only (not full history), plus last 200 1h / 100 4h OHLCV bars

### news_fetcher.py
- Entry point: `run_news_fetch(tickers=None)` — async, called by EC2 crontab hourly
- Company news: Finnhub company-news API, last 24h, **max 2 articles per ticker**
- General news: Finnhub general API, filtered to Reuters / Bloomberg / CNBC / WSJ, **max 10 articles**
- Deduplication: `ON CONFLICT (url) DO NOTHING`
- Total: ~34 articles per run max

### news_analyzer.py
- Entry point: `run_news_analysis(limit=None)` — async, called after news_fetcher
- Fetches articles where `is_analyzed = FALSE`, sends batch to Gemini
- Gemini identifies relevant tickers and scores sentiment per article
- Marks all processed articles as `is_analyzed = TRUE` regardless of result
- Stores results in `news_sentiment` table (one row per ticker per article)

### claude_analyzer.py
- Entry point: `run_claude_analysis(stock_data)` — async, takes output from `fetch_all_stocks()`
- Analyzes each ticker one at a time using Claude (claude-sonnet-4-6)
- Fetches last 24h news sentiment from DB as supplementary context (max 5 records per ticker)
- Outputs LONG / SHORT / NEUTRAL signal; all signals saved to `trade_signals` table (including NEUTRAL)
- System prompt uses prompt caching (`cache_control: ephemeral`)
- Reasoning field capped at 80 words to reduce output token cost

## Data Retention
- News older than 3 days should be deleted via crontab cleanup script
- `news_sentiment` cascades on delete from `news_articles`
- Cleanup SQL: `DELETE FROM news_articles WHERE fetched_at < NOW() - INTERVAL '3 days'`

### email_reporter.py
- Entry point: `send_trading_report(db)` — async, takes AsyncSession
- Fetches latest signal per ticker from `trade_signals` (one row per ticker)
- Renders HTML email with summary (LONG/SHORT/NEUTRAL counts) + details table
- Sends via Gmail SMTP (aiosmtplib) using App Password in `.env`

## Pipeline
- Full pipeline triggered via `POST /run-analysis` in `main.py`
- Order: `fetch_all_stocks()` → `run_news_fetch()` → `run_news_analysis()` → `run_claude_analysis()` → `send_trading_report()`
- `fetch_all_stocks()` is synchronous (not async) — do not await it
- Full run takes ~2 minutes for 12 tickers

## Scheduler (EC2 Crontab)
- Scheduling logic is NOT in the app — EC2 crontab calls `POST /run-analysis`
- Planned schedule: hourly during market hours
- Cleanup: daily deletion of news older than 3 days

## Common Commands

```bash
# Run development server
uvicorn app.main:app --reload
```
