import logging
from datetime import datetime, timezone

import pandas as pd
import ta
import ta.momentum
import ta.trend
import ta.volatility
import yfinance as yf

from app.core.config import TICKERS

logger = logging.getLogger(__name__)

# 4h resample aggregation rules
_RESAMPLE_AGG = {
    "Open": "first",
    "High": "max",
    "Low": "min",
    "Close": "last",
    "Volume": "sum",
}


def _ohlcv_to_records(df: pd.DataFrame) -> list[dict]:
    df = df.copy()
    df.index = df.index.astype(str)
    return [
        {
            "time": idx,
            "open": round(float(row["Open"]), 4),
            "high": round(float(row["High"]), 4),
            "low": round(float(row["Low"]), 4),
            "close": round(float(row["Close"]), 4),
            "volume": int(row["Volume"]),
        }
        for idx, row in df.iterrows()
    ]


def _last(series: pd.Series):
    val = series.iloc[-1]
    return round(float(val), 6) if pd.notna(val) else None


def _calc_indicators(df: pd.DataFrame) -> dict:
    """Calculate all technical indicators and return the latest values."""
    close = df["Close"]
    high = df["High"]
    low = df["Low"]
    volume = df["Volume"]

    macd_obj = ta.trend.MACD(close=close)
    stoch_obj = ta.momentum.StochasticOscillator(high=high, low=low, close=close)
    bb_obj = ta.volatility.BollingerBands(close=close)

    return {
        "ema20": _last(ta.trend.EMAIndicator(close=close, window=20).ema_indicator()),
        "ema50": _last(ta.trend.EMAIndicator(close=close, window=50).ema_indicator()),
        "macd": _last(macd_obj.macd()),
        "macd_signal": _last(macd_obj.macd_signal()),
        "macd_hist": _last(macd_obj.macd_diff()),
        "rsi14": _last(ta.momentum.RSIIndicator(close=close, window=14).rsi()),
        "stoch_k": _last(stoch_obj.stoch()),
        "stoch_d": _last(stoch_obj.stoch_signal()),
        "bb_upper": _last(bb_obj.bollinger_hband()),
        "bb_mid": _last(bb_obj.bollinger_mavg()),
        "bb_lower": _last(bb_obj.bollinger_lband()),
        "atr14": _last(ta.volatility.AverageTrueRange(high=high, low=low, close=close, window=14).average_true_range()),
        "volume_ma20": _last(volume.rolling(20).mean()),
    }


def _fetch_one(ticker: str) -> dict:
    raw = yf.download(ticker, period="60d", interval="1h", auto_adjust=True, progress=False)

    if raw.empty:
        raise ValueError(f"No data returned for {ticker}")

    # yfinance may return MultiIndex columns when downloading a single ticker
    if isinstance(raw.columns, pd.MultiIndex):
        raw.columns = raw.columns.get_level_values(0)

    # Ensure timezone-aware index then convert to UTC
    if raw.index.tzinfo is None:
        raw.index = raw.index.tz_localize("UTC")
    else:
        raw.index = raw.index.tz_convert("UTC")

    df_1h = raw.tail(200).copy()

    # Resample 1h → 4h
    df_4h = raw.resample("4h", closed="left", label="left").agg(_RESAMPLE_AGG).dropna().tail(100).copy()

    indicators_1h = _calc_indicators(df_1h)
    indicators_4h = _calc_indicators(df_4h)

    current_price = round(float(df_1h["Close"].iloc[-1]), 4)

    return {
        "ticker": ticker,
        "current_price": current_price,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "indicators": {
            "1h": indicators_1h,
            "4h": indicators_4h,
        },
        "ohlcv": {
            "1h": _ohlcv_to_records(df_1h),
            "4h": _ohlcv_to_records(df_4h),
        },
    }


def fetch_all_stocks(tickers: list[str] = TICKERS) -> dict:
    """
    Fetch OHLCV + technical indicators for all tickers.

    Returns:
        {
            "results": { "NVDA": {...}, ... },
            "failed":  ["AMD", ...],
        }
    """
    results = {}
    failed = []

    for ticker in tickers:
        try:
            results[ticker] = _fetch_one(ticker)
            logger.info("Fetched %s — price: %s", ticker, results[ticker]["current_price"])
        except Exception as exc:
            logger.warning("Failed to fetch %s: %s", ticker, exc)
            failed.append({"ticker": ticker, "error": str(exc)})

    logger.info("Done. success=%d failed=%d", len(results), len(failed))
    return {"results": results, "failed": failed}
