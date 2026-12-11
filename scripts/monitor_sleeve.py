#!/usr/bin/env python3
"""Standalone sleeve monitor: `uv run python scripts/monitor_sleeve.py [--refresh]`.

Prints the healthcare sub-portfolio's forward performance since inception.
With --refresh it first re-downloads prices for the sleeve holdings (+SPY)
from yfinance into prices_daily, then reports. The /portfolio page shows
the same numbers (computed from stored prices on each request).
"""
import sys

sys.path.insert(0, "src")

from ii.cli import main

if __name__ == "__main__":
    args = ["ranking", "monitor", *sys.argv[1:]]
    raise SystemExit(main(args))
