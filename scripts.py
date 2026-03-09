#!/usr/bin/env python3
"""Simple ticket-market bid engine.

Reads an events JSON file and prints section-level bid decisions to stdout.
The heuristics are designed to be conservative and risk-adjusted:
- use section ATP, not ask prices, as the resale anchor
- subtract 10% resale costs
- prefer sold-out sections and liquid sections
- avoid bidding when current bids are already too close to expected net resale value
- size capital by a score that combines unit economics and liquidity

Usage:
    python bid_engine.py events.json
"""

from __future__ import annotations

import json
import math
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

TOTAL_CAPITAL = 50_000
RESALE_COST_RATE = 0.10
MIN_EDGE_RATIO = 0.15       # require at least 12% edge vs expected net resale
MAX_BID_TO_NET_ATP = 0.82   # never bid above 82% of expected net resale
DEFAULT_SPLIT_QTY = 2
MIN_SECTION_DAILY_VOLUME = 3


@dataclass
class SectionDecision:
    event_id: str
    event_name: str
    section: str
    bid: bool
    bid_price: float = 0.0
    capital_at_risk: int = 0
    reason: str = ""
    score: float = 0.0


def normalize_section(section: str) -> str:
    s = section.upper().strip()
    s = s.replace("-", " ")
    s = re.sub(r"\bSEC\b", "SECTION", s)
    s = re.sub(r"\bSECT\b", "SECTION", s)
    s = re.sub(r"\bFL\b", "FLOOR", s)
    s = re.sub(r"\bORCH\b", "ORCHESTRA", s)
    s = re.sub(r"\bMEZZ\b", "MEZZANINE", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def pretty_section(section: str) -> str:
    return " ".join(word.capitalize() for word in normalize_section(section).split())


def round_bid_increment(price: float) -> float:
    if price < 100:
        return round(price)
    if price < 500:
        return round(price / 5) * 5
    return round(price / 10) * 10


def load_json(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def build_lookup(items: Iterable[dict], key_field: str = "section") -> Dict[str, dict]:
    lookup: Dict[str, dict] = {}
    for item in items:
        lookup[normalize_section(item[key_field])] = item
    return lookup


def aggregate_secondary(listings: Iterable[dict]) -> Dict[str, dict]:
    grouped: Dict[str, dict] = {}
    for item in listings:
        key = normalize_section(item["section"])
        group = grouped.setdefault(
            key,
            {
                "prices": [],
                "quantities": [],
                "sources": set(),
                "display_section": pretty_section(item["section"]),
            },
        )
        group["prices"].append(float(item["price"]))
        group["quantities"].append(int(item.get("quantity", 0)))
        group["sources"].add(item.get("source", "unknown"))
    for key, group in grouped.items():
        prices = sorted(group["prices"])
        group["min_price"] = prices[0]
        mid = len(prices) // 2
        group["median_price"] = prices[mid] if len(prices) % 2 else (prices[mid - 1] + prices[mid]) / 2
        group["listing_count"] = len(prices)
    return grouped


def evaluate_event(event: dict) -> List[SectionDecision]:
    event_id = event["event_id"]
    event_name = event["name"]
    event_level = event["sales_data"]["event_level"]
    secondary = aggregate_secondary(event.get("secondary_listings", []))
    primary = build_lookup(event.get("primary_availability", []))
    sales = build_lookup(event["sales_data"].get("section_level", []))
    bids = build_lookup(event.get("current_highest_bids", []))

    decisions: List[SectionDecision] = []

    for key, sale in sales.items():
        display_section = pretty_section(sale["section"])
        atp = float(sale["atp"])
        section_daily_volume = float(sale["daily_volume"])
        total_qty = max(float(sale.get("total_qty", 1)), 1.0)
        expected_net_resale = atp * (1 - RESALE_COST_RATE)

        primary_row = primary.get(key, {})
        pct_available = float(primary_row.get("pct_available", 100.0))
        face_value = float(primary_row.get("face_value", 0.0))

        bid_row = bids.get(key, {})
        current_bid = float(bid_row.get("bid_price", 0.0))
        split_qty = int(bid_row.get("split_qty", DEFAULT_SPLIT_QTY))

        sec = secondary.get(key, {})
        min_ask = float(sec.get("min_price", expected_net_resale * 1.15))
        median_ask = float(sec.get("median_price", min_ask))

        # Conservative candidate bid anchored to realized resale value, not asks.
        ceiling_from_resale = expected_net_resale * MAX_BID_TO_NET_ATP
        ceiling_from_market = min(min_ask * 0.88, median_ask * 0.85)
        raw_bid = min(ceiling_from_resale, ceiling_from_market)
        if current_bid > 0:
            # Step in front of the current best bid, but only modestly.
            raw_bid = max(raw_bid, current_bid * 1.03)
        bid_price = round_bid_increment(raw_bid)

        edge_dollars = expected_net_resale - bid_price
        edge_ratio = edge_dollars / expected_net_resale if expected_net_resale else -1.0
        sell_through = min(section_daily_volume / total_qty, 0.35)
        sellout_bonus = 1.0 if pct_available == 0 else max(0.1, 1 - pct_available / 100)
        event_liquidity = min(float(event_level["daily_volume"]) / 100.0, 2.0)

        reasons = [
            f"ATP={atp:.0f}",
            f"net_resale≈{expected_net_resale:.0f}",
            f"current_bid={current_bid:.0f}",
            f"primary_avail={pct_available:.0f}%",
            f"sec_dv={section_daily_volume:.0f}/day",
        ]

        no_bid_reason: Optional[str] = None
        if section_daily_volume < MIN_SECTION_DAILY_VOLUME:
            no_bid_reason = "too little section-level liquidity"
        elif pct_available >= 10:
            no_bid_reason = "too much primary inventory still available"
        elif bid_price >= expected_net_resale:
            no_bid_reason = "no spread versus expected net resale"
        elif edge_ratio < MIN_EDGE_RATIO:
            no_bid_reason = "edge is too thin after fees"
        elif current_bid and current_bid >= expected_net_resale * 0.93:
            no_bid_reason = "competitor bid already too aggressive"

        if no_bid_reason:
            decisions.append(
                SectionDecision(
                    event_id=event_id,
                    event_name=event_name,
                    section=display_section,
                    bid=False,
                    reason=f"PASS: {no_bid_reason} ({', '.join(reasons)})",
                )
            )
            continue

        unit_profit = max(expected_net_resale - bid_price, 0.0)
        score = unit_profit * (0.5 + 2.5 * sell_through) * sellout_bonus * (0.5 + event_liquidity / 2)
        decision_reason = (
            f"BID: positive spread after fees; bid below net resale and below asks "
            f"({', '.join(reasons)}, bid={bid_price:.0f}, min_ask={min_ask:.0f}, fv={face_value:.0f})"
        )
        decisions.append(
            SectionDecision(
                event_id=event_id,
                event_name=event_name,
                section=display_section,
                bid=True,
                bid_price=bid_price,
                reason=decision_reason,
                score=score,
            )
        )

    return decisions


def allocate_capital(decisions: List[SectionDecision], total_capital: int = TOTAL_CAPITAL) -> None:
    bid_decisions = [d for d in decisions if d.bid and d.score > 0]
    if not bid_decisions:
        return

    total_score = sum(d.score for d in bid_decisions)
    raw_allocations = []
    for d in bid_decisions:
        alloc = total_capital * (d.score / total_score)
        # round to nearest $500 to keep output clean
        alloc = int(round(alloc / 500.0) * 500)
        # keep a floor so each live bid is meaningful
        alloc = max(alloc, 2_000)
        raw_allocations.append(alloc)

    # normalize to exact total capital
    diff = total_capital - sum(raw_allocations)
    idx = 0
    while diff != 0 and raw_allocations:
        step = 500 if diff > 0 else -500
        new_value = raw_allocations[idx] + step
        if new_value >= 2_000:
            raw_allocations[idx] = new_value
            diff -= step
        idx = (idx + 1) % len(raw_allocations)

    for d, alloc in zip(bid_decisions, raw_allocations):
        d.capital_at_risk = alloc


def print_decisions(decisions: List[SectionDecision]) -> None:
    for d in decisions:
        if d.bid:
            print(
                f"BID  {d.event_id:<8} | {d.section:<18} | bid_price=${d.bid_price:>6.0f} | capital=${d.capital_at_risk:>6,d}"
            )
            print(f"     {d.reason}")
        else:
            print(f"PASS {d.event_id:<8} | {d.section:<18}")
            print(f"     {d.reason}")
    total_risk = sum(d.capital_at_risk for d in decisions if d.bid)
    print(f"\nTOTAL CAPITAL AT RISK: ${total_risk:,.0f}")


def main(argv: List[str]) -> int:
    if len(argv) != 2:
        print("Usage: python bid_engine.py <events.json>", file=sys.stderr)
        return 2

    path = Path(argv[1])
    payload = load_json(path)
    events = payload.get("events", [])

    all_decisions: List[SectionDecision] = []
    for event in events:
        all_decisions.extend(evaluate_event(event))

    allocate_capital(all_decisions, TOTAL_CAPITAL)
    print_decisions(all_decisions)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
