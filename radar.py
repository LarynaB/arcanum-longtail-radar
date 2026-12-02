"""
Arcanum Long-Tail Radar — Solana On-Chain Anti-Rug, Momentum & Wallet Intel Agent
Built for the CoinGecko API x Superteam Solana "Long Tail" Hackathon (Dec 1-15, 2026).
Attribution: Data by CoinGecko API.
"""

import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import httpx

ATTRIBUTION = "Data by CoinGecko API"
PRO_API_ROOT = "https://pro-api.coingecko.com/api/v3"
PRO_BASE = f"{PRO_API_ROOT}/onchain"
PUBLIC_BASE = "https://api.geckoterminal.com/api/v2"

_CACHE: Dict[str, Dict[str, Any]] = {}
_WALLET_CACHE: Dict[str, Dict[str, Any]] = {}
CACHE_TTL_SECONDS = 45
WALLET_CACHE_TTL_SECONDS = 60

_CG_ENV_VARS = (
    "COINGECKO_ANALYSTPLAN_KEY",
    "COINGECKO_ANALYST_KEY",
    "COINGECKO_API_KEY",
    "CG_API_KEY",
)

_SOLANA_ADDR_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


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


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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
    fdv_to_liq = round(fdv_usd / reserve_usd, 2) if (fdv_usd > 0 and reserve_usd > 0) else 0.0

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
        "fdv_to_liq": fdv_to_liq,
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
    and score each pool through the 8 deterministic anti-rug safety gates, with full API call provenance.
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
    api_calls: List[Dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=12.0) as client:
        if cg_key:
            t0 = time.perf_counter()
            try:
                r = await client.get(
                    f"{PRO_BASE}/{endpoint}",
                    headers={"x-cg-pro-api-key": cg_key, "Accept": "application/json"},
                )
                latency_ms = int((time.perf_counter() - t0) * 1000)
                if r.status_code == 200:
                    raw_pools = r.json().get("data", [])
                    source = "coingecko-analyst-pro"
                api_calls.append({
                    "id": "c1",
                    "tool": "scan_solana_pools",
                    "method": "GET",
                    "path": f"/onchain/{endpoint}",
                    "status": r.status_code,
                    "latency_ms": latency_ms,
                    "summary": f"Returned {len(raw_pools)} live Solana pools via CoinGecko Analyst Pro",
                    "sample": [
                        {
                            "name": (p.get("attributes") or {}).get("name"),
                            "address": (p.get("attributes") or {}).get("address"),
                            "reserve_in_usd": (p.get("attributes") or {}).get("reserve_in_usd"),
                        }
                        for p in raw_pools[:3]
                    ],
                })
            except Exception as exc:
                api_calls.append({
                    "id": "c1",
                    "tool": "scan_solana_pools",
                    "method": "GET",
                    "path": f"/onchain/{endpoint}",
                    "status": 0,
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                    "summary": f"Pro endpoint error: {type(exc).__name__}",
                    "sample": [],
                })

        if not raw_pools:
            t0 = time.perf_counter()
            r = await client.get(
                f"{PUBLIC_BASE}/{endpoint}",
                headers={"Accept": "application/json"},
            )
            latency_ms = int((time.perf_counter() - t0) * 1000)
            if r.status_code == 200:
                raw_pools = r.json().get("data", [])
            api_calls.append({
                "id": f"c{len(api_calls) + 1}",
                "tool": "scan_solana_pools_fallback",
                "method": "GET",
                "path": f"/api/v2/{endpoint}",
                "status": r.status_code,
                "latency_ms": latency_ms,
                "summary": f"Returned {len(raw_pools)} Solana pools via public GeckoTerminal fallback",
                "sample": [
                    {
                        "name": (p.get("attributes") or {}).get("name"),
                        "address": (p.get("attributes") or {}).get("address"),
                        "reserve_in_usd": (p.get("attributes") or {}).get("reserve_in_usd"),
                    }
                    for p in raw_pools[:3]
                ],
            })

    scored = [evaluate_8_safety_gates(p) for p in raw_pools[:20]]
    scored.sort(key=lambda x: (x["safety_score"], x["volume_24h_usd"]), reverse=True)

    safe_count = sum(1 for x in scored if x["verdict"] == "SAFE_ALPHA")
    watch_count = sum(1 for x in scored if x["verdict"] == "WATCHLIST")
    rug_count = sum(1 for x in scored if x["verdict"] == "HIGH_RISK_RUG")
    top_pool = scored[0] if scored else None
    total_liq = round(sum(x["liquidity_usd"] for x in scored), 2)
    primary_call_id = api_calls[-1]["id"] if api_calls else "c1"

    payload = {
        "ok": True,
        "attribution": ATTRIBUTION,
        "network": "solana",
        "mode": mode,
        "data_source": source,
        "scanned_at": _utc_now_iso(),
        "total_scanned": len(scored),
        "safe_alpha_count": safe_count,
        "watchlist_count": watch_count,
        "high_risk_count": rug_count,
        "total_liquidity_usd": total_liq,
        "top_pool": {
            "name": top_pool["name"],
            "safety_score": top_pool["safety_score"],
            "liquidity_usd": top_pool["liquidity_usd"],
            "verdict": top_pool["verdict"],
        } if top_pool else None,
        "primary_call_id": primary_call_id,
        "api_calls": api_calls,
        "pools": scored,
    }
    _CACHE[mode] = {"ts": now, "payload": payload}
    return payload


async def scan_solana_wallet(address: str) -> Dict[str, Any]:
    """
    Fetch live Solana wallet token balances via CoinGecko Analyst Pro (/onchain/wallets/{address}/balances)
    and match CoinGecko /news headlines against the wallet's CoinGecko coin IDs.
    """
    address = (address or "").strip()
    if not _SOLANA_ADDR_RE.match(address):
        return {"ok": False, "error": "Invalid Solana wallet address format (expected base58, 32-44 chars)."}

    now = time.time()
    cached = _WALLET_CACHE.get(address)
    if cached and (now - cached["ts"] < WALLET_CACHE_TTL_SECONDS):
        return cached["payload"]

    cg_key = _get_cg_key()
    if not cg_key:
        return {"ok": False, "error": "CoinGecko Analyst Pro key not configured on server."}

    headers = {"x-cg-pro-api-key": cg_key, "Accept": "application/json"}
    api_calls: List[Dict[str, Any]] = []
    holdings: List[Dict[str, Any]] = []
    coin_ids: List[str] = []
    matched_news: List[Dict[str, Any]] = []
    all_news_count = 0

    async with httpx.AsyncClient(timeout=14.0) as client:
        # c1: Wallet balances
        bal_path = f"/onchain/wallets/{address}/balances?networks=solana&per_page=50&value_usd_min=1"
        t0 = time.perf_counter()
        try:
            r_bal = await client.get(f"{PRO_API_ROOT}{bal_path}", headers=headers)
            lat1 = int((time.perf_counter() - t0) * 1000)
            raw_items: List[Dict[str, Any]] = []
            if r_bal.status_code == 200:
                body = r_bal.json()
                raw_items = body.get("data") or body.get("tokens") or []
                if isinstance(raw_items, dict):
                    raw_items = raw_items.get("tokens") or raw_items.get("balances") or []

            for item in raw_items:
                attrs = item.get("attributes") if isinstance(item, dict) and "attributes" in item else item
                if not isinstance(attrs, dict):
                    continue
                symbol = str(attrs.get("symbol") or attrs.get("token_symbol") or "?").upper()
                name = str(attrs.get("name") or attrs.get("token_name") or symbol)
                coin_id = str(attrs.get("coingecko_coin_id") or attrs.get("coin_id") or "").strip()
                val_usd = _safe_float(attrs.get("value_usd") or attrs.get("usd_value"))
                bal = _safe_float(attrs.get("balance") or attrs.get("amount"))
                chg_24h = _safe_float(attrs.get("price_change_percentage_24h") or attrs.get("change_24h_pct"))
                if val_usd <= 0 and bal <= 0:
                    continue
                holdings.append({
                    "symbol": symbol,
                    "name": name,
                    "coin_id": coin_id,
                    "balance": round(bal, 4),
                    "value_usd": round(val_usd, 2),
                    "change_24h_pct": round(chg_24h, 2),
                })
                if coin_id:
                    coin_ids.append(coin_id)

            holdings.sort(key=lambda x: x["value_usd"], reverse=True)
            api_calls.append({
                "id": "c1",
                "tool": "get_wallet_holdings",
                "method": "GET",
                "path": bal_path,
                "status": r_bal.status_code,
                "latency_ms": lat1,
                "summary": f"Loaded {len(holdings)} priced Solana holdings ({len(set(coin_ids))} CoinGecko IDs)",
                "sample": holdings[:4],
            })
        except Exception as exc:
            api_calls.append({
                "id": "c1",
                "tool": "get_wallet_holdings",
                "method": "GET",
                "path": bal_path,
                "status": 0,
                "latency_ms": int((time.perf_counter() - t0) * 1000),
                "summary": f"Wallet balance call failed: {type(exc).__name__}",
                "sample": [],
            })

        # c2: CoinGecko News matched against wallet coin IDs
        news_path = "/news?per_page=25&page=1"
        t1 = time.perf_counter()
        try:
            r_news = await client.get(f"{PRO_API_ROOT}{news_path}", headers=headers)
            lat2 = int((time.perf_counter() - t1) * 1000)
            news_items: List[Dict[str, Any]] = []
            if r_news.status_code == 200:
                news_items = r_news.json().get("data") or []
            all_news_count = len(news_items)
            cid_set = set(coin_ids)
            sym_map = {h["coin_id"]: h["symbol"] for h in holdings if h["coin_id"]}

            for n in news_items:
                related = n.get("related_coin_ids") or []
                hits = [cid for cid in related if cid in cid_set]
                if hits:
                    matched_news.append({
                        "title": n.get("title") or "",
                        "url": n.get("url") or "",
                        "site": n.get("news_site") or n.get("author") or "CoinGecko News",
                        "created_at": n.get("created_at") or n.get("updated_at") or "",
                        "matched_coins": [sym_map.get(c, c) for c in hits],
                    })

            api_calls.append({
                "id": "c2",
                "tool": "get_news",
                "method": "GET",
                "path": news_path,
                "status": r_news.status_code,
                "latency_ms": lat2,
                "summary": f"Scanned {all_news_count} headlines; {len(matched_news)} matched wallet coin IDs",
                "sample": [
                    {"title": n.get("title"), "related_coin_ids": n.get("related_coin_ids", [])}
                    for n in news_items[:3]
                ],
            })
        except Exception as exc:
            api_calls.append({
                "id": "c2",
                "tool": "get_news",
                "method": "GET",
                "path": news_path,
                "status": 0,
                "latency_ms": int((time.perf_counter() - t1) * 1000),
                "summary": f"News call failed: {type(exc).__name__}",
                "sample": [],
            })

    total_usd = round(sum(h["value_usd"] for h in holdings), 2)
    payload = {
        "ok": True,
        "attribution": ATTRIBUTION,
        "data_source": "coingecko-analyst-pro",
        "scanned_at": _utc_now_iso(),
        "address": address,
        "total_usd": total_usd,
        "holdings_count": len(holdings),
        "all_news_count": all_news_count,
        "matched_news_count": len(matched_news),
        "holdings": holdings[:25],
        "matched_news": matched_news[:12],
        "api_calls": api_calls,
    }
    _WALLET_CACHE[address] = {"ts": now, "payload": payload}
    return payload
