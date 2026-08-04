import asyncio
from datetime import datetime, timezone
from typing import Literal

import yfinance as yf
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db


# ── Pydantic schemas ─────────────────────────────────────────────────────────

class OpenPositionRequest(BaseModel):
    ticker: str
    direction: Literal["LONG", "SHORT"]
    entry_price: float
    quantity: float
    stop_loss: float | None = None
    target_price: float | None = None


class ClosePositionRequest(BaseModel):
    exit_price: float

router = APIRouter(prefix="/api")


@router.get("/dashboard")
async def get_dashboard(db: AsyncSession = Depends(get_db)):
    result = await db.execute(text("""
        WITH ranked AS (
            SELECT ticker, direction, confidence_score, price_at_signal,
                   target_price, stop_loss, pattern_name, reasoning, created_at,
                   ROW_NUMBER() OVER (PARTITION BY ticker ORDER BY created_at DESC) AS rn
            FROM trade_signals
        )
        SELECT * FROM ranked WHERE rn <= 2
    """))
    rows = result.mappings().fetchall()

    prev_directions = {r.ticker: r.direction for r in rows if r.rn == 2}
    latest_rows = [r for r in rows if r.rn == 1]

    signals = []
    max_created_at = None
    for row in latest_rows:
        first_line = row.reasoning.split("\n")[0].strip() if row.reasoning else ""
        prev_dir = prev_directions.get(row.ticker)
        is_new = prev_dir is None or prev_dir != row.direction

        if row.created_at and (max_created_at is None or row.created_at > max_created_at):
            max_created_at = row.created_at

        signals.append({
            "ticker": row.ticker,
            "direction": row.direction,
            "confidence_score": float(row.confidence_score) if row.confidence_score else None,
            "price_at_signal": float(row.price_at_signal) if row.price_at_signal else None,
            "target_price": float(row.target_price) if row.target_price else None,
            "stop_loss": float(row.stop_loss) if row.stop_loss else None,
            "pattern_name": row.pattern_name,
            "reasoning_short": first_line,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "is_new": is_new,
        })

    last_analyzed_at = max_created_at.isoformat() if max_created_at else None

    long_signals = [s for s in signals if s["direction"] == "LONG"]
    short_signals = [s for s in signals if s["direction"] == "SHORT"]
    neutral_signals = [s for s in signals if s["direction"] == "NEUTRAL"]

    return {
        "last_analyzed_at": last_analyzed_at,
        "signals": signals,
        "summary": {
            "long_count": len(long_signals),
            "short_count": len(short_signals),
            "neutral_count": len(neutral_signals),
            "long_new": sum(1 for s in long_signals if s["is_new"]),
            "short_new": sum(1 for s in short_signals if s["is_new"]),
            "neutral_new": sum(1 for s in neutral_signals if s["is_new"]),
        },
    }


@router.get("/news")
async def get_news(db: AsyncSession = Depends(get_db)):
    result = await db.execute(text("""
        WITH top_articles AS (
            SELECT id, title, url, source, published_at, fetched_at
            FROM news_articles
            WHERE fetched_at >= NOW() - INTERVAL '3 days'
              AND is_analyzed = TRUE
            ORDER BY fetched_at DESC
            LIMIT 80
        )
        SELECT ta.id, ta.title, ta.url, ta.source, ta.published_at, ta.fetched_at,
               ns.ticker, ns.sentiment_score, ns.key_points
        FROM top_articles ta
        LEFT JOIN news_sentiment ns ON ns.news_id = ta.id
        ORDER BY ta.fetched_at DESC, ns.sentiment_score DESC NULLS LAST
    """))
    rows = result.mappings().fetchall()

    if not rows:
        return []

    articles_map: dict[int, dict] = {}
    seen_order: list[int] = []
    for r in rows:
        if r.id not in articles_map:
            articles_map[r.id] = {
                "id": r.id,
                "title": r.title,
                "url": r.url,
                "source": r.source,
                "published_at": r.published_at.isoformat() if r.published_at else None,
                "fetched_at": r.fetched_at.isoformat() if r.fetched_at else None,
                "sentiments": [],
            }
            seen_order.append(r.id)
        if r.ticker:
            articles_map[r.id]["sentiments"].append({
                "ticker": r.ticker,
                "sentiment_score": float(r.sentiment_score) if r.sentiment_score else 0.0,
                "key_points": r.key_points or [],
            })

    return [articles_map[aid] for aid in seen_order]


@router.get("/signals/{ticker}")
async def get_signal(ticker: str, db: AsyncSession = Depends(get_db)):
    ticker = ticker.upper()

    sig_result = await db.execute(text("""
        SELECT ticker, direction, confidence_score, price_at_signal,
               target_price, stop_loss, pattern_name, reasoning, created_at
        FROM trade_signals
        WHERE ticker = :ticker
        ORDER BY created_at DESC
        LIMIT 1
    """), {"ticker": ticker})
    row = sig_result.mappings().fetchone()

    if not row:
        raise HTTPException(status_code=404, detail=f"No signal found for {ticker}")

    news_result = await db.execute(text("""
        SELECT ns.sentiment_score, na.title, na.source, na.published_at
        FROM news_sentiment ns
        JOIN news_articles na ON ns.news_id = na.id
        WHERE ns.ticker = :ticker
          AND ns.analyzed_at >= NOW() - INTERVAL '24 hours'
        ORDER BY ns.analyzed_at DESC
        LIMIT 10
    """), {"ticker": ticker})
    news_rows = news_result.fetchall()

    reasoning_lines = [
        line.strip() for line in row.reasoning.split("\n") if line.strip()
    ] if row.reasoning else []

    return {
        "ticker": row.ticker,
        "direction": row.direction,
        "confidence_score": float(row.confidence_score) if row.confidence_score else None,
        "price_at_signal": float(row.price_at_signal) if row.price_at_signal else None,
        "target_price": float(row.target_price) if row.target_price else None,
        "stop_loss": float(row.stop_loss) if row.stop_loss else None,
        "pattern_name": row.pattern_name,
        "reasoning": reasoning_lines,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "news": [
            {
                "title": n.title,
                "source": n.source,
                "sentiment_score": float(n.sentiment_score) if n.sentiment_score else None,
                "published_at": n.published_at.isoformat() if n.published_at else None,
            }
            for n in news_rows
        ],
    }


# ── Positions ────────────────────────────────────────────────────────────────

def _fmt_position(row, latest_prices: dict) -> dict:
    entry = float(row.entry_price)
    qty   = float(row.quantity)
    direction = row.direction or "LONG"
    current   = latest_prices.get(row.ticker)

    float_pnl = None
    float_pct = None
    if current is not None and row.status == "OPEN":
        if direction == "LONG":
            float_pnl = (current - entry) * qty
        else:
            float_pnl = (entry - current) * qty
        float_pct = (float_pnl / (entry * qty)) * 100 if entry else None

    realized_pnl = None
    if row.status == "CLOSED" and row.exit_price is not None:
        exit_p = float(row.exit_price)
        if direction == "LONG":
            realized_pnl = (exit_p - entry) * qty
        else:
            realized_pnl = (entry - exit_p) * qty

    return {
        "id": row.id,
        "ticker": row.ticker,
        "direction": direction,
        "entry_price": entry,
        "quantity": qty,
        "stop_loss": float(row.stop_loss) if row.stop_loss else None,
        "target_price": float(row.target_price) if row.target_price else None,
        "status": row.status,
        "opened_at": row.opened_at.isoformat() if row.opened_at else None,
        "exit_price": float(row.exit_price) if row.exit_price else None,
        "closed_at": row.closed_at.isoformat() if row.closed_at else None,
        "float_pnl": round(float_pnl, 2) if float_pnl is not None else None,
        "float_pct": round(float_pct, 2) if float_pct is not None else None,
        "realized_pnl": round(realized_pnl, 2) if realized_pnl is not None else None,
        "current_price": current,
    }


async def _latest_prices(db: AsyncSession, ticker: str | None = None) -> dict:
    if ticker:
        result = await db.execute(text("""
            SELECT DISTINCT ON (ticker) ticker, price_at_signal
            FROM trade_signals
            WHERE ticker = :ticker
            ORDER BY ticker, created_at DESC
        """), {"ticker": ticker})
    else:
        result = await db.execute(text("""
            SELECT DISTINCT ON (ticker) ticker, price_at_signal
            FROM trade_signals
            ORDER BY ticker, created_at DESC
        """))
    return {r.ticker: float(r.price_at_signal) for r in result.fetchall() if r.price_at_signal}


@router.get("/positions")
async def get_positions(db: AsyncSession = Depends(get_db)):
    result = await db.execute(text("""
        SELECT id, ticker, direction, entry_price, quantity, stop_loss, target_price,
               status, opened_at, exit_price, closed_at
        FROM positions
        ORDER BY opened_at DESC
    """))
    rows = result.mappings().fetchall()
    prices = await _latest_prices(db)
    return [_fmt_position(r, prices) for r in rows]


@router.get("/positions/ticker/{ticker}")
async def get_positions_by_ticker(ticker: str, db: AsyncSession = Depends(get_db)):
    ticker = ticker.upper()
    result = await db.execute(text("""
        SELECT id, ticker, direction, entry_price, quantity, stop_loss, target_price,
               status, opened_at, exit_price, closed_at
        FROM positions
        WHERE ticker = :ticker
        ORDER BY opened_at DESC
    """), {"ticker": ticker})
    rows = result.mappings().fetchall()
    prices = await _latest_prices(db, ticker)
    return [_fmt_position(r, prices) for r in rows]


@router.post("/positions", status_code=201)
async def open_position(body: OpenPositionRequest, db: AsyncSession = Depends(get_db)):
    direction = body.direction
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    result = await db.execute(text("""
        INSERT INTO positions (ticker, direction, entry_price, quantity, stop_loss, target_price, status, opened_at)
        VALUES (:ticker, :direction, :entry_price, :quantity, :stop_loss, :target_price, 'OPEN', :opened_at)
        RETURNING id
    """), {
        "ticker": body.ticker.upper(),
        "direction": direction,
        "entry_price": body.entry_price,
        "quantity": body.quantity,
        "stop_loss": body.stop_loss,
        "target_price": body.target_price,
        "opened_at": now,
    })
    await db.commit()
    new_id = result.scalar()
    return {"id": new_id, "status": "open"}


@router.patch("/positions/{position_id}/close")
async def close_position(position_id: int, body: ClosePositionRequest, db: AsyncSession = Depends(get_db)):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    result = await db.execute(text("""
        UPDATE positions
        SET status = 'CLOSED', exit_price = :exit_price, closed_at = :closed_at
        WHERE id = :id AND status = 'OPEN'
        RETURNING id
    """), {"id": position_id, "exit_price": body.exit_price, "closed_at": now})
    await db.commit()
    if not result.scalar():
        raise HTTPException(status_code=404, detail="Position not found or already closed")
    return {"id": position_id, "status": "closed"}


# ── Current price ────────────────────────────────────────────────────────────

@router.get("/price/{ticker}")
async def get_current_price(ticker: str):
    """Fetch the latest market price for a ticker via yfinance (≈15 min delay)."""
    ticker = ticker.upper()

    def _fetch() -> float:
        data = yf.download(ticker, period="1d", interval="5m", progress=False, auto_adjust=True)
        if data.empty:
            raise ValueError(f"No price data returned for {ticker}")
        if hasattr(data.columns, "levels"):
            data.columns = data.columns.get_level_values(0)
        return float(data["Close"].iloc[-1])

    try:
        price = await asyncio.to_thread(_fetch)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Price fetch failed: {e}")

    return {"ticker": ticker, "price": round(price, 4)}
