import logging
from datetime import datetime, timezone

import pandas as pd
import pandas_ta as ta
import yfinance as yf

logger = logging.getLogger(__name__)

TICKERS = ["NVDA", "AMD", "TSM", "TSLA", "PLTR", "AMZN", "NFLX", "XOM", "CVX", "JPM", "GS", "COIN"]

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
    return df[["Open", "High", "Low", "Close", "Volume"]].rename(
        columns={"Open": "open", "High": "high", "Low": "low", "Close": "close", "Volume": "volume"}
    ).to_dict(orient="records")


def _calc_indicators(df: pd.DataFrame) -> dict:
    """Calculate all technical indicators and return the latest values."""
    df = df.copy()

    df.ta.ema(length=20, append=True)
    df.ta.ema(length=50, append=True)
    df.ta.macd(append=True)
    df.ta.rsi(length=14, append=True)
    df.ta.stoch(append=True)
    df.ta.bbands(append=True)
    df.ta.atr(length=14, append=True)
    df["VMA_20"] = df["Volume"].rolling(20).mean()

    last = df.iloc[-1]

    def _val(series_name: str):
        return round(float(last[series_name]), 6) if series_name in last.index and pd.notna(last[series_name]) else None

    return {
        "ema20": _val("EMA_20"),
        "ema50": _val("EMA_50"),
        "macd": _val("MACD_12_26_9"),
        "macd_signal": _val("MACDs_12_26_9"),
        "macd_hist": _val("MACDh_12_26_9"),
        "rsi14": _val("RSI_14"),
        "stoch_k": _val("STOCHk_14_3_3"),
        "stoch_d": _val("STOCHd_14_3_3"),
        "bb_upper": _val("BBU_5_2.0"),
        "bb_mid": _val("BBM_5_2.0"),
        "bb_lower": _val("BBL_5_2.0"),
        "atr14": _val("ATRr_14"),
        "volume_ma20": _val("VMA_20"),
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
