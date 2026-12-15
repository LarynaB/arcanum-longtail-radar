"""
Deterministic grounding verifier & template builder for Arcanum Long-Tail Radar.
Python 3.9 typing. Zero secrets. Every numeric claim in an agent bullet is verified
against the cited CoinGecko API call payload; failed bullets fall back to templates.
"""

import re
from typing import Any, Dict, List, Optional, Set, Tuple

_NUM_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?\$?\d[\d,]*(?:\.\d+)?%?(?![A-Za-z0-9_])")
_CITE_RE = re.compile(r"\[c\d+\]")
_IGNORE_LABELS_RE = re.compile(r"\b(?:24h|7d|1h|top-10|8-gate|8/8|13/13)\b", re.IGNORECASE)


def _extract_payload_numbers(obj: Any, acc: Set[float]) -> None:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        acc.add(float(obj))
        acc.add(abs(float(obj)))
        return
    if isinstance(obj, dict):
        for val in obj.values():
            _extract_payload_numbers(val, acc)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _extract_payload_numbers(item, acc)


def _parse_bullet_numbers(bullet: str) -> List[float]:
    cleaned = _CITE_RE.sub("", bullet)
    cleaned = _IGNORE_LABELS_RE.sub("", cleaned)
    nums: List[float] = []
    for raw in _NUM_RE.findall(cleaned):
        stripped = raw.replace("$", "").replace(",", "").replace("%", "")
        try:
            nums.append(float(stripped))
        except ValueError:
            continue
    return nums


def _num_matches(val: float, allowed: Set[float]) -> bool:
    for ref in allowed:
        tol = max(0.05, abs(ref) * 0.005)
        if abs(val - ref) <= tol or abs(abs(val) - abs(ref)) <= tol:
            return True
    return False


def verify_bullet_grounding(
    bullet: str,
    call_id: str,
    call_payload: Any,
    held_symbols: Optional[Set[str]] = None,
) -> Tuple[bool, str]:
    """Verify every number in bullet matches call_payload and 'not held' claims are true."""
    allowed: Set[float] = set()
    _extract_payload_numbers(call_payload, allowed)
    if isinstance(call_payload, list):
        allowed.add(float(len(call_payload)))
    elif isinstance(call_payload, dict):
        for val in call_payload.values():
            if isinstance(val, list):
                allowed.add(float(len(val)))

    bullet_nums = _parse_bullet_numbers(bullet)
    for num in bullet_nums:
        if not _num_matches(num, allowed):
            return False, f"ungrounded number {num} not in {call_id}"

    if held_symbols and re.search(r"\bnot held\b|\bdon't hold\b|\bdo not hold\b", bullet, re.IGNORECASE):
        upper_bullet = bullet.upper()
        parts = re.split(r"not held|don't hold|do not hold", upper_bullet, flags=re.IGNORECASE)
        tail = parts[-1] if len(parts) > 1 else upper_bullet
        for sym in held_symbols:
            s_up = sym.strip().upper()
            if s_up and re.search(rf"\b{re.escape(s_up)}\b", tail):
                return False, f"claimed {s_up} is not held but it is in holdings"

    return True, f"✓ grounded to {call_id}"


def pool_passed_all_checks(pool: Dict[str, Any]) -> bool:
    """True only when BOTH market-structure AND token-risk checks all pass (unknown/fail = not passed)."""
    if int(pool.get("safety_score", 0)) < 100:
        return False
    checks = pool.get("checks")
    if isinstance(checks, list) and checks:
        has_risk_check = any(str(c.get("id", "")).startswith("T") for c in checks)
        if not has_risk_check:
            return False
        return all(c.get("status") == "pass" for c in checks)
    return False


def pool_base_symbol(pool: Dict[str, Any]) -> str:
    """Extract only the BASE asset symbol from a pool name like 'WIF / SOL'."""
    raw = str(pool.get("name", "")).strip()
    if "/" in raw:
        return raw.split("/", 1)[0].strip().upper()
    return raw.split()[0].strip().upper() if raw else ""


def _format_name_list(names: List[str]) -> str:
    if len(names) <= 5:
        return ", ".join(names)
    return f"{', '.join(names[:5])} and {len(names) - 5} more"


def build_grounded_bullets(
    question: str,
    holdings: List[Dict[str, Any]],
    trending_pools: List[Dict[str, Any]],
    trending_coins: List[Dict[str, Any]],
    total_usd: float,
    weighted_24h: float,
) -> List[Dict[str, Any]]:
    """Build deterministic template bullets strictly from actual API responses."""
    q_low = (question or "").lower()
    held_syms = {str(h.get("symbol", "")).upper() for h in holdings if h.get("symbol")}
    not_held = [c for c in trending_coins if str(c.get("symbol", "")).upper() not in held_syms]

    top_mover = max(holdings, key=lambda x: abs(float(x.get("change_24h_pct", 0.0)))) if holdings else None
    passing_pools = [p for p in trending_pools if pool_passed_all_checks(p)]
    top_pool = trending_pools[0] if trending_pools else None

    def _pool_phrase(p: Dict[str, Any]) -> str:
        liq = float(p.get("liquidity_usd", 0.0))
        chg = float(p.get("change_24h_pct", 0.0))
        score = int(p.get("safety_score", 0))
        thin = " (thin liquidity)" if liq < 50_000 else ""
        return f"{p['name']} ({chg:+.2f}% 24h{thin}, liquidity ${liq:,.0f}, score {score}%)"

    bullets: List[Dict[str, Any]] = []

    if "passed all" in q_low or "new pool" in q_low or "all checks" in q_low:
        if passing_pools:
            names_str = _format_name_list([p["name"] for p in passing_pools])
            bullets.append({
                "text": f"{len(passing_pools)} of {len(trending_pools)} scanned pools passed all market-structure and token-risk checks: {names_str} [c2].",
                "call_id": "c2",
                "badge": "✓ grounded to c2",
                "grounded": True,
                "source": "template",
            })
        else:
            bullets.append({
                "text": f"0 of {len(trending_pools)} scanned pools passed all market-structure and token-risk checks [c2].",
                "call_id": "c2",
                "badge": "✓ grounded to c2",
                "grounded": True,
                "source": "template",
            })
        if top_pool:
            bullets.append({
                "text": f"Highest-ranked scanned pool: {_pool_phrase(top_pool)} [c2].",
                "call_id": "c2",
                "badge": "✓ grounded to c2",
                "grounded": True,
                "source": "template",
            })
    elif "trending pool" in q_low and ("holding" in q_low or "wallet" in q_low):
        # Match ONLY on the pool's BASE asset, never the quote asset (SOL/USDC/USDT)
        matched = [p for p in trending_pools if pool_base_symbol(p) in held_syms]
        if matched:
            names_str = _format_name_list([p["name"] for p in matched])
            bullets.append({
                "text": f"{len(matched)} of {len(trending_pools)} trending Solana pools match your holdings by base asset: {names_str} [c2].",
                "call_id": "c2",
                "badge": "✓ grounded to c2",
                "grounded": True,
                "source": "template",
            })
        else:
            bullets.append({
                "text": f"0 of {len(trending_pools)} trending Solana pools match your holdings by base asset [c2].",
                "call_id": "c2",
                "badge": "✓ grounded to c2",
                "grounded": True,
                "source": "template",
            })
        if not_held:
            bullets.append({
                "text": f"Trending coins not held in your portfolio: {_format_name_list([c['symbol'] for c in not_held])} ({len(not_held)} found) [c3].",
                "call_id": "c3",
                "badge": "✓ grounded to c3",
                "grounded": True,
                "source": "template",
            })
    else:
        bullets.append({
            "text": f"Paper portfolio totals ${total_usd:,.2f} ({weighted_24h:+.2f}% 24h weighted) across {len(holdings)} Solana holdings [c1].",
            "call_id": "c1",
            "badge": "✓ grounded to c1",
            "grounded": True,
            "source": "template",
        })
        if top_mover:
            bullets.append({
                "text": f"Biggest portfolio mover: {top_mover['symbol']} ({top_mover['change_24h_pct']:+.2f}% 24h, ${top_mover['value_usd']:,.2f} held) [c1].",
                "call_id": "c1",
                "badge": "✓ grounded to c1",
                "grounded": True,
                "source": "template",
            })
        if top_pool:
            bullets.append({
                "text": f"Top Solana DEX pool: {_pool_phrase(top_pool)} [c2].",
                "call_id": "c2",
                "badge": "✓ grounded to c2",
                "grounded": True,
                "source": "template",
            })
        if not_held:
            bullets.append({
                "text": f"Trending coins not held: {_format_name_list([c['symbol'] for c in not_held])} ({len(not_held)} found) [c3].",
                "call_id": "c3",
                "badge": "✓ grounded to c3",
                "grounded": True,
                "source": "template",
            })

    return bullets
