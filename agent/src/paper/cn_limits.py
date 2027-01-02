"""Dated mainland price bands. Market-data windows never establish listing age."""

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from functools import lru_cache
from pathlib import Path

import yaml

CONFIG = yaml.safe_load(Path(__file__).with_name("price_limits.yaml").read_text(encoding="utf-8"))


@lru_cache(maxsize=8192)
def segment(symbol: str, fund: bool | None = None) -> str:
    """Select the applicable row in the price table.

    Args:
        symbol: Exchange code, with or without suffix.
        fund: Explicit fund metadata when available.

    Returns:
        Board or fund category.
    """
    code = symbol.partition(".")[0]
    if fund is None:
        fund = code.startswith(("5", "15", "16", "18"))
    if fund:
        if code.startswith(("506", "587", "588", "589")):
            return "star_etf"
        return "chinext_etf" if code in CONFIG["chinext_etfs"] else "etf"
    if code.startswith(("300", "301", "302")):
        return "chinext"
    if code.startswith(("688", "689")):
        return "star"
    if len(code) == 6 and code.startswith(("4", "8", "920")):
        return "bse"
    return "main"


def price_step(board: str) -> Decimal:
    """Return the price increment.

    Args:
        board: Category returned by segment.

    Returns:
        Exchange tick in yuan.
    """
    return Decimal(CONFIG["ticks"]["cn_etf" if board.endswith("etf") else "cn_stock"])


def width(board: str, day: date | None, is_st: bool = False) -> Decimal | None:
    """Look up the effective daily limit, using the latest rule for undated bars.

    Args:
        board: Security category.
        day: Exchange session date.
        is_st: Confirmed risk warning for that session.

    Returns:
        Fractional width or None before the first applicable rule.
    """
    for key in ([board + "_st", board] if is_st else [board]):
        for row in reversed(CONFIG["boards"].get(key, ())):
            if day is None or day >= row["from"]:
                return Decimal(row["band"])
    return None


def bounds(reference: Decimal, ratio: Decimal, tick: Decimal) -> tuple[Decimal, Decimal]:
    """Compute both tick-rounded prices.

    Args:
        reference: Previous close or ex-date reference price.
        ratio: Applicable daily limit.
        tick: Exchange tick.

    Returns:
        Lower and upper prices, in that order.
    """
    base = reference.quantize(tick, rounding=ROUND_HALF_UP)
    return ((base * (1 - ratio)).quantize(tick, rounding=ROUND_HALF_UP),
            (base * (1 + ratio)).quantize(tick, rounding=ROUND_HALF_UP))


@lru_cache(maxsize=8192)
def ipo_exempt(symbol: str, board: str, listing: date | None, day: date) -> bool:
    """Count exchange sessions from a documented IPO date.

    Args:
        symbol: Mainland security code.
        board: Security category.
        listing: Explicit IPO date, if known.
        day: Session under evaluation.

    Returns:
        Whether the initial unrestricted period covers the session.
    """
    if not listing or listing > day or board.endswith("etf"):
        return False
    from .calendar import session

    key = board
    if board == "main":
        key = "main_sh" if symbol.startswith(("6", "9")) else "main_sz"
    rows = CONFIG["ipo"].get(key, ())
    remaining = next((row.get("unrestricted_sessions", 0) for row in reversed(rows)
                      if listing >= row["from"]), 0)
    if not remaining or session("cn_a", listing) is None:
        return False
    while listing < day and remaining:
        if session("cn_a", listing):
            remaining -= 1
        listing += timedelta(days=1)
    return remaining > 0 and session("cn_a", day) is not None
