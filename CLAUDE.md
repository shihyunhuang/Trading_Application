# Trading Application

Personal US stock analysis tool built with FastAPI, PostgreSQL (Neon), and Claude AI.

## Code Style

- **All comments in code must be written in English.** This applies to inline comments, docstrings, and any explanatory text inside source files.

## Tech Stack
- **Backend**: FastAPI + Python 3.11
- **Database**: PostgreSQL on Neon (async via asyncpg + SQLAlchemy 2.0)
- **Migrations**: Alembic
- **AI Analysis**: Anthropic Claude API
- **Stock Data**: Alpha Vantage API
- **Scheduler**: APScheduler
- **Email**: aiosmtplib + Jinja2

## Project Structure

```
app/
├── models/      # SQLAlchemy ORM models (DB layer)
├── services/    # Business logic (data fetching, AI analysis, email)
├── api/         # FastAPI route handlers
└── core/        # Config, database session
```

## Common Commands

```bash
# Run development server
uvicorn app.main:app --reload

# Run Alembic migration
alembic upgrade head

# Generate new migration after model changes
alembic revision --autogenerate -m "description"
```
