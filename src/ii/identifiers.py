from __future__ import annotations

import re

_TICKER_CLEAN = re.compile(r"\s+")


def cik10(value: str | int) -> str:
    """Normalise a CIK to the 10-digit zero-padded form used in SEC URLs."""
    digits = re.sub(r"\D", "", str(value))
    if not digits:
        raise ValueError(f"not a CIK: {value!r}")
    return digits.zfill(10)


def normalize_ticker(value: str) -> str:
    """Canonical ticker form used for joins.

    SEC writes class shares as BRK-B; TradingView writes BRK.A. Both become BRK-A.
    """
    ticker = _TICKER_CLEAN.sub("", str(value)).strip().upper()
    return ticker.replace(".", "-").replace("/", "-")


def company_id_for_cik(cik: str | int) -> str:
    return f"cik{cik10(cik)}"
