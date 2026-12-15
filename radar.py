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

try:  # imported as part of a package
    from .longtail_risk import TOTAL_CHECKS, base_mint_of, combine, fetch_token_infos, token_checks
    from .grounding import build_grounded_bullets, verify_bullet_grounding
except ImportError:  # run standalone (python server.py)
    from longtail_risk import TOTAL_CHECKS, base_mint_of, combine, fetch_token_infos, token_checks
    from grounding import build_grounded_bullets, verify_bullet_grounding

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
    # Optional: read the CoinGecko key from a .env file next to this module (gitignored),
    # or from the file named by COINGECKO_ENV_FILE. Only COINGECKO_* key names are read; the value is never logged.
    env_file = Path(os.getenv("COINGECKO_ENV_FILE", "").strip() or (Path(__file__).resolve().parent / ".env"))
    if env_file.is_file():
        try:
            for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() in _CG_ENV_VARS:
                    val = v.strip().strip('"').strip("'")
                    if val and not val.lower().startswith("your_"):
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
    Run the 8 deterministic market-structure checks on a Solana DEX pool (liquidity, volume, FDV, buy/sell mix, price moves).
    These look at pool statistics only. Token-level risk (mint/freeze authority, GT Score, holder concentration, pool age)
    is added by longtail_risk.combine(). No LLM calls: 100% deterministic scoring.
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
    and score each pool with 8 market-structure checks plus 5 token-risk checks read from CoinGecko's token info endpoint,
    with full API call provenance.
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

    raw20 = raw_pools[:20]
    infos: Dict[str, Any] = {}
    info_call: Dict[str, Any] = {}
    if cg_key and source == "coingecko-analyst-pro":
        async with httpx.AsyncClient(timeout=12.0) as tclient:
            infos, info_call = await fetch_token_infos(
                tclient, PRO_API_ROOT, {"x-cg-pro-api-key": cg_key, "Accept": "application/json"},
                [base_mint_of(p) for p in raw20],
            )
    now_ts = time.time()
    scored = []
    for p in raw20:
        base = evaluate_8_safety_gates(p)
        mint = base_mint_of(p)
        tchecks, facts = token_checks(p, infos.get(mint), now_ts)
        facts["mint"] = mint
        base.update(combine(base, tchecks, facts))
        scored.append(base)
    scored.sort(key=lambda x: (x["safety_score"], x["volume_24h_usd"]), reverse=True)
    reject_counts: Dict[str, int] = {}
    for x in scored:
        for lab in x.get("failed_checks", []) + x.get("unknown_checks", []):
            reject_counts[lab] = reject_counts.get(lab, 0) + 1
    rejected_summary = sorted(reject_counts.items(), key=lambda kv: kv[1], reverse=True)[:6]

    safe_count = sum(1 for x in scored if x["verdict"] == "SAFE_ALPHA")
    watch_count = sum(1 for x in scored if x["verdict"] == "WATCHLIST")
    rug_count = sum(1 for x in scored if x["verdict"] == "HIGH_RISK_RUG")
    top_pool = scored[0] if scored else None
    total_liq = round(sum(x["liquidity_usd"] for x in scored), 2)
    primary_call_id = api_calls[-1]["id"] if api_calls else "c1"
    if info_call:
        info_call["id"] = f"c{len(api_calls) + 1}"
        api_calls.append(info_call)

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
        "checks_total": TOTAL_CHECKS,
        "token_checks_enabled": bool(info_call),
        "coingecko_calls": 1 + int(info_call.get("calls_made", 0)) if info_call else len(api_calls),
        "rejected_summary": [[lab, n] for lab, n in rejected_summary],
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
    total_usd = 0.0
    total_holdings_count = 0
    chart_coin: Dict[str, Any] = {}

    async with httpx.AsyncClient(timeout=14.0) as client:
        # c1: Wallet balances (JSON:API data.attributes.balances)
        bal_path = f"/onchain/wallets/{address}/balances?networks=solana&per_page=50&value_usd_min=1"
        t0 = time.perf_counter()
        try:
            r_bal = await client.get(f"{PRO_API_ROOT}{bal_path}", headers=headers)
            lat1 = int((time.perf_counter() - t0) * 1000)
            if r_bal.status_code == 200:
                body = r_bal.json()
                attrs = (body.get("data") or {}).get("attributes") or {}
                total_usd = round(_safe_float(attrs.get("total_value_usd")), 2)
                total_holdings_count = int(attrs.get("total_holdings") or 0)
                raw_items = attrs.get("balances") or []

                for item in raw_items:
                    if not isinstance(item, dict):
                        continue
                    symbol = str(item.get("symbol") or "?").upper()
                    name = str(item.get("name") or symbol)
                    coin_id = str(item.get("coingecko_coin_id") or "").strip()
                    val_usd = _safe_float(item.get("value_usd"))
                    bal = _safe_float(item.get("balance"))
                    chg_24h = _safe_float(item.get("h24_price_change_percentage"))
                    liq_usd = _safe_float(item.get("total_reserve_in_usd"))
                    if val_usd <= 0 and bal <= 0:
                        continue
                    holdings.append({
                        "symbol": symbol,
                        "name": name,
                        "coin_id": coin_id,
                        "balance": round(bal, 4),
                        "value_usd": round(val_usd, 2),
                        "change_24h_pct": round(chg_24h, 2),
                        "liquidity_usd": round(liq_usd, 2),
                    })
                    if coin_id:
                        coin_ids.append(coin_id)

            holdings.sort(key=lambda x: x["value_usd"], reverse=True)
            if not total_usd and holdings:
                total_usd = round(sum(h["value_usd"] for h in holdings), 2)
            if not total_holdings_count:
                total_holdings_count = len(holdings)

            api_calls.append({
                "id": "c1",
                "tool": "get_wallet_holdings",
                "method": "GET",
                "path": bal_path,
                "status": r_bal.status_code,
                "latency_ms": lat1,
                "summary": f"Loaded {total_holdings_count} Solana holdings (${total_usd:,.0f} total, {len(set(coin_ids))} CoinGecko IDs)",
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

        # c2: 24h Market Chart for the wallet's top CoinGecko-listed holding
        top_listed = next((h for h in holdings if h.get("coin_id")), None)
        if top_listed:
            cid = top_listed["coin_id"]
            chart_path = f"/coins/{cid}/market_chart?vs_currency=usd&days=1"
            t1 = time.perf_counter()
            try:
                r_ch = await client.get(f"{PRO_API_ROOT}{chart_path}", headers=headers)
                lat2 = int((time.perf_counter() - t1) * 1000)
                pts: List[float] = []
                if r_ch.status_code == 200:
                    raw_pts = r_ch.json().get("prices") or []
                    step = max(1, len(raw_pts) // 48)
                    pts = [round(float(p[1]), 6) for p in raw_pts[::step] if len(p) >= 2]
                pct_24h = round(((pts[-1] - pts[0]) / pts[0]) * 100, 2) if len(pts) >= 2 and pts[0] else 0.0
                chart_coin = {
                    "symbol": top_listed["symbol"],
                    "coin_id": cid,
                    "points": pts,
                    "change_24h_pct": pct_24h,
                    "latest_price": pts[-1] if pts else 0.0,
                }
                api_calls.append({
                    "id": "c2",
                    "tool": "get_price_history",
                    "method": "GET",
                    "path": chart_path,
                    "status": r_ch.status_code,
                    "latency_ms": lat2,
                    "summary": f"Fetched 24h price history for {top_listed['symbol']} ({len(pts)} sampled points, {pct_24h:+.2f}%)",
                    "sample": {"coin_id": cid, "points_count": len(pts), "first": pts[0] if pts else None, "last": pts[-1] if pts else None},
                })
            except Exception as exc:
                api_calls.append({
                    "id": "c2",
                    "tool": "get_price_history",
                    "method": "GET",
                    "path": chart_path,
                    "status": 0,
                    "latency_ms": int((time.perf_counter() - t1) * 1000),
                    "summary": f"Market chart call failed: {type(exc).__name__}",
                    "sample": [],
                })

    payload = {
        "ok": True,
        "attribution": ATTRIBUTION,
        "data_source": "coingecko-analyst-pro",
        "scanned_at": _utc_now_iso(),
        "address": address,
        "total_usd": total_usd,
        "holdings_count": total_holdings_count,
        "holdings": holdings[:25],
        "chart_coin": chart_coin,
        "api_calls": api_calls,
    }
    _WALLET_CACHE[address] = {"ts": now, "payload": payload}
    return payload


_PAPER_PORTFOLIO = [
    {"symbol": "SOL", "name": "Solana", "coin_id": "solana", "amount": 120.0},
    {"symbol": "RENDER", "name": "Render", "coin_id": "render-token", "amount": 1800.0},
    {"symbol": "JUP", "name": "Jupiter", "coin_id": "jupiter-exchange-solana", "amount": 9500.0},
    {"symbol": "BONK", "name": "Bonk", "coin_id": "bonk", "amount": 250_000_000.0},
    {"symbol": "WIF", "name": "dogwifhat", "coin_id": "dogwifcoin", "amount": 3200.0},
    {"symbol": "PYTH", "name": "Pyth Network", "coin_id": "pyth-network", "amount": 14000.0},
]


_OPSEC_PATTERNS = (
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    re.compile(r"\b(?:CG|sk|re|ghp|gho|xoxb|xoxp)[-_][A-Za-z0-9_-]{8,}\b"),
    re.compile(r"/(?:Users|home|etc|var|tmp)/[^\s\"']+"),
    re.compile(r"\b(?:127\.0\.0\.1|localhost|\d{1,3}(?:\.\d{1,3}){3})(?::\d+)?\b"),
    re.compile(r"\b0x[a-fA-F0-9]{48,}\b"),
)


def _opsec_sanitize_public(text: str) -> str:
    """Public safety filter for optional LLM output: redact emails, keys, paths, and internal hosts."""
    clean = (text or "").strip()
    for pat in _OPSEC_PATTERNS:
        clean = pat.sub("[REDACTED]", clean)
    return clean


async def run_portfolio_market_agent(question: str = "What moved my portfolio today?") -> Dict[str, Any]:
    """
    Portfolio Market Agent powered by live CoinGecko API data. Answers come from a deterministic, cited template;
    an optional OpenAI-compatible LLM (LLM_BASE_URL + LLM_MODEL) may only rephrase those cited facts.
    Every number in the brief cites its exact CoinGecko API call ID ([c1], [c2], [c3]).
    """
    t_start = time.perf_counter()
    question = (question or "What moved my portfolio today?").strip()[:280]
    cg_key = _get_cg_key()
    headers = {"x-cg-pro-api-key": cg_key, "Accept": "application/json"} if cg_key else {"Accept": "application/json"}
    api_calls: List[Dict[str, Any]] = []

    ids_csv = ",".join(p["coin_id"] for p in _PAPER_PORTFOLIO)
    holdings: List[Dict[str, Any]] = []
    trending_pools: List[Dict[str, Any]] = []
    trending_coins: List[Dict[str, Any]] = []
    chart_points: List[float] = []

    async with httpx.AsyncClient(timeout=14.0) as client:
        # c1: Live prices & 24h changes for paper portfolio
        p_path = f"/simple/price?ids={ids_csv}&vs_currencies=usd&include_24hr_change=true"
        t0 = time.perf_counter()
        try:
            r1 = await client.get(f"{PRO_API_ROOT}{p_path}", headers=headers)
            lat1 = int((time.perf_counter() - t0) * 1000)
            prices = r1.json() if r1.status_code == 200 else {}
            for item in _PAPER_PORTFOLIO:
                pdata = prices.get(item["coin_id"]) or {}
                px = _safe_float(pdata.get("usd"))
                chg = _safe_float(pdata.get("usd_24h_change"))
                val = round(px * item["amount"], 2)
                holdings.append({
                    "symbol": item["symbol"],
                    "name": item["name"],
                    "coin_id": item["coin_id"],
                    "amount": item["amount"],
                    "price_usd": round(px, 6),
                    "value_usd": val,
                    "change_24h_pct": round(chg, 2),
                })
            holdings.sort(key=lambda x: x["value_usd"], reverse=True)
            api_calls.append({
                "id": "c1",
                "tool": "get_paper_portfolio_prices",
                "method": "GET",
                "path": p_path,
                "status": r1.status_code,
                "latency_ms": lat1,
                "summary": f"Priced {len(holdings)} paper Solana holdings live via CoinGecko Analyst Pro",
                "sample": holdings[:4],
            })
        except Exception as exc:
            api_calls.append({"id": "c1", "tool": "get_paper_portfolio_prices", "method": "GET", "path": p_path, "status": 0, "latency_ms": 0, "summary": str(exc), "sample": []})

        # c2: Trending Solana DEX pools (8-gate scored)
        pool_path = "/onchain/networks/solana/trending_pools"
        t1 = time.perf_counter()
        try:
            r2 = await client.get(f"{PRO_API_ROOT}{pool_path}", headers=headers)
            lat2 = int((time.perf_counter() - t1) * 1000)
            raw_p = r2.json().get("data", []) if r2.status_code == 200 else []
            scored_p = [evaluate_8_safety_gates(p) for p in raw_p[:8]]
            mints = [m for m in (base_mint_of(p) for p in raw_p[:8]) if m]
            infos, _info_meta = await fetch_token_infos(client, PRO_BASE, headers, mints) if mints else ({}, {})
            trending_pools = []
            for raw_item, sc in zip(raw_p[:8], scored_p):
                mint_addr = base_mint_of(raw_item)
                t_checks, t_facts = token_checks(raw_item, infos.get(mint_addr) if mint_addr else None)
                merged = combine(sc, t_checks, t_facts)
                trending_pools.append(merged)
            api_calls.append({
                "id": "c2",
                "tool": "get_solana_trending_pools",
                "method": "GET",
                "path": pool_path,
                "status": r2.status_code,
                "latency_ms": lat2,
                "summary": f"Scored {len(trending_pools)} trending Solana DEX pools with both market-structure and token-risk checks",
                "sample": [{"name": p["name"], "safety_score": p["safety_score"], "change_24h_pct": p["change_24h_pct"]} for p in trending_pools[:3]],
            })
        except Exception as exc:
            api_calls.append({"id": "c2", "tool": "get_solana_trending_pools", "method": "GET", "path": pool_path, "status": 0, "latency_ms": 0, "summary": str(exc), "sample": []})

        # c3: CoinGecko global trending coins (what's trending that I don't hold)
        tr_path = "/search/trending"
        t2 = time.perf_counter()
        try:
            r3 = await client.get(f"{PRO_API_ROOT}{tr_path}", headers=headers)
            lat3 = int((time.perf_counter() - t2) * 1000)
            held_ids = {h["coin_id"] for h in holdings}
            if r3.status_code == 200:
                for entry in (r3.json().get("coins") or [])[:10]:
                    it = entry.get("item") or {}
                    cid = it.get("id") or ""
                    if cid and cid not in held_ids:
                        trending_coins.append({
                            "symbol": str(it.get("symbol") or "").upper(),
                            "name": it.get("name") or "",
                            "coin_id": cid,
                            "rank": it.get("market_cap_rank"),
                        })
            api_calls.append({
                "id": "c3",
                "tool": "get_trending_not_held",
                "method": "GET",
                "path": tr_path,
                "status": r3.status_code,
                "latency_ms": lat3,
                "summary": f"Found {len(trending_coins)} trending CoinGecko coins not in paper portfolio",
                "sample": trending_coins[:4],
            })
        except Exception as exc:
            api_calls.append({"id": "c3", "tool": "get_trending_not_held", "method": "GET", "path": tr_path, "status": 0, "latency_ms": 0, "summary": str(exc), "sample": []})

        # c4: 24h SOL chart for portfolio sparkline
        ch_path = "/coins/solana/market_chart?vs_currency=usd&days=1"
        t3 = time.perf_counter()
        try:
            r4 = await client.get(f"{PRO_API_ROOT}{ch_path}", headers=headers)
            lat4 = int((time.perf_counter() - t3) * 1000)
            if r4.status_code == 200:
                raw_pts = r4.json().get("prices") or []
                step = max(1, len(raw_pts) // 40)
                chart_points = [round(float(p[1]), 4) for p in raw_pts[::step] if len(p) >= 2]
            api_calls.append({
                "id": "c4",
                "tool": "get_portfolio_chart",
                "method": "GET",
                "path": ch_path,
                "status": r4.status_code,
                "latency_ms": lat4,
                "summary": f"Loaded {len(chart_points)} 24h price points for portfolio sparkline",
                "sample": {"points": len(chart_points), "first": chart_points[0] if chart_points else None, "last": chart_points[-1] if chart_points else None},
            })
        except Exception:
            pass

    total_usd = round(sum(h["value_usd"] for h in holdings), 2)
    weighted_24h = round(sum(h["value_usd"] * h["change_24h_pct"] for h in holdings) / total_usd, 2) if total_usd > 0 else 0.0
    top_mover = max(holdings, key=lambda x: abs(x["change_24h_pct"])) if holdings else None
    top_pool = trending_pools[0] if trending_pools else None

    # Deterministic cited brief first; optional OpenAI-compatible LLM may only rephrase.
    # Every bullet is checked by verify_bullet_grounding(); failures fall back to template.
    llm_engine = "deterministic-grounded"
    template_bullets = build_grounded_bullets(
        question, holdings, trending_pools, trending_coins, total_usd, weighted_24h
    )
    held_syms = {str(h.get("symbol", "")).upper() for h in holdings if h.get("symbol")}
    call_payloads: Dict[str, Any] = {
        "c1": {"total_usd": total_usd, "weighted_24h": weighted_24h, "holdings": holdings},
        "c2": {"pools": trending_pools, "passing_count": len([p for p in trending_pools if int(p.get("safety_score", 0)) == 100])},
        "c3": trending_coins,
    }
    verified_bullets: List[Dict[str, Any]] = list(template_bullets)

    llm_base = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
    llm_model = os.getenv("LLM_MODEL", "").strip()
    llm_cred = os.getenv("LLM_API_KEY", "").strip()
    if llm_base and llm_model:
        try:
            rephrase_prompt = (
                "Rephrase each numbered bullet below into concise, clear English while keeping EVERY number, "
                "percentage, symbol, 'thin liquidity' flag, and [cN] citation tag identical. Do not add new numbers.\n"
                + "\n".join(f"{idx + 1}. {b['text']}" for idx, b in enumerate(template_bullets))
            )
            llm_headers = {"Content-Type": "application/json"}
            if llm_cred:
                llm_headers["Authorization"] = f"Bearer {llm_cred}"
            async with httpx.AsyncClient(timeout=20.0) as llm_client:
                lr = await llm_client.post(
                    f"{llm_base}/chat/completions",
                    headers=llm_headers,
                    json={
                        "model": llm_model,
                        "messages": [{"role": "user", "content": rephrase_prompt}],
                        "temperature": 0.1,
                        "max_tokens": 320,
                    },
                )
                if lr.status_code == 200:
                    choices = lr.json().get("choices") or [{}]
                    txt = ((choices[0].get("message") or {}).get("content") or "").strip()
                    if txt:
                        raw_lines = [re.sub(r"^\d+[\.\)]\s*", "", ln.lstrip("-•* ").strip()) for ln in txt.splitlines() if ln.strip()]
                        rebuilt: List[Dict[str, Any]] = []
                        for idx, tmpl in enumerate(template_bullets):
                            cid = tmpl["call_id"]
                            cand = _opsec_sanitize_public(raw_lines[idx]) if idx < len(raw_lines) else ""
                            if cand:
                                ok_g, badge_g = verify_bullet_grounding(cand, cid, call_payloads.get(cid), held_syms)
                                if ok_g:
                                    rebuilt.append({"text": cand, "call_id": cid, "badge": badge_g, "grounded": True, "source": f"llm:{llm_model}"})
                                    continue
                            rebuilt.append(tmpl)
                        verified_bullets = rebuilt
                        llm_engine = f"llm-verified:{llm_model}"
        except Exception:
            pass

    answer_lines = [b["text"] for b in verified_bullets]

    return {
        "ok": True,
        "attribution": ATTRIBUTION,
        "data_source": "coingecko-analyst-pro",
        "llm_engine": llm_engine,
        "scanned_at": _utc_now_iso(),
        "run_time_s": round(time.perf_counter() - t_start, 2),
        "question": question,
        "portfolio": {
            "label": "Arcanum Paper Vault (Solana)",
            "total_usd": total_usd,
            "change_24h_pct": weighted_24h,
            "holdings": holdings,
            "chart_points": chart_points,
        },
        "trending_not_held": trending_coins[:6],
        "answer_bullets": answer_lines[:5],
        "grounded_bullets": verified_bullets[:5],
        "api_calls": api_calls,
    }
