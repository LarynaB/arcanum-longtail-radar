"""
Arcanum Long-Tail Radar — Solana On-Chain Anti-Rug & Momentum Agent
Built for the CoinGecko API x Superteam Solana "Long Tail" Hackathon (Dec 1-15, 2026).
Attribution: Data by CoinGecko API.
"""

import os
import time
from pathlib import Path
from typing import Any, Dict, List

import httpx

ATTRIBUTION = "Data by CoinGecko API"
PRO_BASE = "https://pro-api.coingecko.com/api/v3/onchain"
PUBLIC_BASE = "https://api.geckoterminal.com/api/v2"

_CACHE: Dict[str, Dict[str, Any]] = {}
CACHE_TTL_SECONDS = 45


_CG_ENV_VARS = (
    "COINGECKO_ANALYSTPLAN_KEY",
    "COINGECKO_ANALYST_KEY",
    "COINGECKO_API_KEY",
    "CG_API_KEY",
)


def _get_cg_key() -> str:
    for var in _CG_ENV_VARS:
        val = os.getenv(var, "").strip()
        if val:
            return val
    # Fallback: read from local secrets/.env without mutating global env or logging secrets
    secrets_env = Path(__file__).resolve().parents[2] / "secrets" / ".env"
    if secrets_env.is_file():
        try:
            for line in secrets_env.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                if k in _CG_ENV_VARS:
                    val = v.strip().strip('"').strip("'")
                    if val:
                        return val
        except OSError:
            pass
    return ""


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val) if val is not None else default
    except (TypeError, ValueError):
        return default


def evaluate_8_safety_gates(pool: Dict[str, Any]) -> Dict[str, Any]:
    """
    Run 8 deterministic anti-rug & momentum safety gates on a Solana DEX pool.
    Zero cloud LLM calls — 100% deterministic local scoring.
    """
    attrs = pool.get("attributes") or {}
    name = attrs.get("name") or "UNKNOWN"
    address = attrs.get("address") or ""
    price_usd = _safe_float(attrs.get("base_token_price_usd"))
    reserve_usd = _safe_float(attrs.get("reserve_in_usd"))
    fdv_usd = _safe_float(attrs.get("fdv_usd"))
    vol_24h = _safe_float((attrs.get("volume_usd") or {}).get("h24"))
    vol_1h = _safe_float((attrs.get("volume_usd") or {}).get("h1"))
    chg_24h = _safe_float((attrs.get("price_change_percentage") or {}).get("h24"))
    chg_1h = _safe_float((attrs.get("price_change_percentage") or {}).get("h1"))

    tx_24h = (attrs.get("transactions") or {}).get("h24") or {}
    buys_24h = int(tx_24h.get("buys") or 0)
    sells_24h = int(tx_24h.get("sells") or 0)
    total_tx = buys_24h + sells_24h
    buy_ratio = (buys_24h / total_tx) if total_tx > 0 else 0.0

    # 8 Deterministic Anti-Rug Safety Gates
    gates = {
        "G1_liquidity_floor": reserve_usd >= 15_000,
        "G2_volume_activity": vol_24h >= 10_000,
        "G3_fdv_to_liq_sanity": (fdv_usd == 0) or (reserve_usd > 0 and (fdv_usd / reserve_usd) <= 150),
        "G4_buy_sell_balance": 0.35 <= buy_ratio <= 0.85 if total_tx >= 10 else False,
        "G5_tx_participation": total_tx >= 25,
        "G6_no_extreme_dump": chg_24h > -45.0,
        "G7_no_parabolic_trap": chg_1h < 120.0,
        "G8_active_1h_flow": vol_1h >= 500,
    }
    passed = sum(1 for v in gates.values() if v)
    score = int((passed / 8) * 100)

    if passed >= 7:
        verdict = "SAFE_ALPHA"
    elif passed >= 5:
        verdict = "WATCHLIST"
    else:
        verdict = "HIGH_RISK_RUG"

    return {
        "name": name,
        "pool_address": address,
        "price_usd": round(price_usd, 8),
        "liquidity_usd": round(reserve_usd, 2),
        "fdv_usd": round(fdv_usd, 2),
        "volume_24h_usd": round(vol_24h, 2),
        "volume_1h_usd": round(vol_1h, 2),
        "change_24h_pct": round(chg_24h, 2),
        "change_1h_pct": round(chg_1h, 2),
        "buys_24h": buys_24h,
        "sells_24h": sells_24h,
        "buy_ratio": round(buy_ratio, 3),
        "gates_passed": passed,
        "safety_score": score,
        "verdict": verdict,
        "gates": gates,
    }


async def scan_solana_longtail(mode: str = "trending") -> Dict[str, Any]:
    """
    Fetch live Solana long-tail pools from CoinGecko Onchain API (Analyst Pro or GeckoTerminal fallback)
    and score each pool through the 8 deterministic anti-rug safety gates.
    """
    mode = "new" if mode == "new" else "trending"
    now = time.time()
    cached = _CACHE.get(mode)
    if cached and (now - cached["ts"] < CACHE_TTL_SECONDS):
        return cached["payload"]

    endpoint = "networks/solana/new_pools" if mode == "new" else "networks/solana/trending_pools"
    cg_key = _get_cg_key()
    raw_pools: List[Dict[str, Any]] = []
    source = "coingecko-onchain-public"

    async with httpx.AsyncClient(timeout=12.0) as client:
        if cg_key:
            try:
                r = await client.get(
                    f"{PRO_BASE}/{endpoint}",
                    headers={"x-cg-pro-api-key": cg_key, "Accept": "application/json"},
                )
                if r.status_code == 200:
                    raw_pools = r.json().get("data", [])
                    source = "coingecko-analyst-pro"
            except Exception:
                pass

        if not raw_pools:
            r = await client.get(
                f"{PUBLIC_BASE}/{endpoint}",
                headers={"Accept": "application/json"},
            )
            if r.status_code == 200:
                raw_pools = r.json().get("data", [])

    scored = [evaluate_8_safety_gates(p) for p in raw_pools[:20]]
    scored.sort(key=lambda x: (x["safety_score"], x["volume_24h_usd"]), reverse=True)

    payload = {
        "ok": True,
        "attribution": ATTRIBUTION,
        "network": "solana",
        "mode": mode,
        "data_source": source,
        "total_scanned": len(scored),
        "safe_alpha_count": sum(1 for x in scored if x["verdict"] == "SAFE_ALPHA"),
        "watchlist_count": sum(1 for x in scored if x["verdict"] == "WATCHLIST"),
        "high_risk_count": sum(1 for x in scored if x["verdict"] == "HIGH_RISK_RUG"),
        "pools": scored,
    }
    _CACHE[mode] = {"ts": now, "payload": payload}
    return payload
