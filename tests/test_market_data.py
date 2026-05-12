"""Quick smoke test for market_data service. Run with: python tests/test_market_data.py"""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import json
from app.services.market_data import fetch_all_stocks

# Test with just 2 tickers to keep it fast
data = fetch_all_stocks(tickers=["NVDA", "COIN"])

print(f"\nFailed: {data['failed']}")
print(f"Success: {list(data['results'].keys())}\n")

for ticker, result in data["results"].items():
    ind_1h = result["indicators"]["1h"]
    ohlcv_1h = result["ohlcv"]["1h"]
    ohlcv_4h = result["ohlcv"]["4h"]

    print(f"=== {ticker} ===")
    print(f"  current_price : {result['current_price']}")
    print(f"  fetched_at    : {result['fetched_at']}")
    print(f"  1h bars       : {len(ohlcv_1h)}")
    print(f"  4h bars       : {len(ohlcv_4h)}")
    print(f"  indicators 1h :")
    for k, v in ind_1h.items():
        print(f"    {k:15s}: {v}")
    print()

# Basic assertions
for ticker, result in data["results"].items():
    assert result["current_price"] > 0, f"{ticker}: invalid price"
    assert len(result["ohlcv"]["1h"]) > 0, f"{ticker}: no 1h bars"
    assert len(result["ohlcv"]["4h"]) > 0, f"{ticker}: no 4h bars"
    assert result["indicators"]["1h"]["ema20"] is not None, f"{ticker}: ema20 is None"
    assert result["indicators"]["1h"]["rsi14"] is not None, f"{ticker}: rsi14 is None"

print("All assertions passed.")
