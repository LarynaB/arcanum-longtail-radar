"""
Token-level risk checks for Arcanum Long-Tail Radar.

The original eight "gates" only look at pool statistics (liquidity, volume, FDV, buy/sell mix, price moves).
They cannot tell a safe token from a rug, so they are now labelled "market-structure checks" and are combined with
five token-risk checks read from CoinGecko's onchain token endpoint:

  T1  Mint authority renounced        (token info: mint_authority)
  T2  Freeze authority renounced      (token info: freeze_authority)
  T3  GT Score >= 50                  (token info: gt_score, CoinGecko / GeckoTerminal's own risk score)
  T4  Top-10 holders <= 60%           (token info: holders.distribution_percentage.top_10)
  T5  Pool age >= 24 hours            (pool attribute: pool_created_at)

An unreadable or missing value is "unknown" and is NEVER counted as a pass, so a pool whose token cannot be
verified can never be labelled SAFE_ALPHA. Data powered by CoinGecko API.
"""

import asyncio
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx

TOKEN_INFO_TTL = 300
MAX_TOKENS_PER_SCAN = 20
_INFO_CACHE: Dict[str, Dict[str, Any]] = {}

TOKEN_CHECK_LABELS = {
    "T1_mint_authority": "T1 Mint authority renounced",
    "T2_freeze_authority": "T2 Freeze authority renounced",
    "T3_gt_score": "T3 GT Score ≥ 50",
    "T4_holder_concentration": "T4 Top-10 holders ≤ 60%",
    "T5_pool_age": "T5 Pool age ≥ 24h",
}
MARKET_CHECK_LABELS = {
    "G1_liquidity_floor": "G1 Liquidity ≥ $15K",
    "G2_volume_activity": "G2 24h Vol ≥ $10K",
    "G3_fdv_to_liq_sanity": "G3 FDV/Liq ≤ 150x",
    "G4_buy_sell_balance": "G4 Buy Ratio 35–85%",
    "G5_tx_participation": "G5 24h Txs ≥ 25",
    "G6_no_extreme_dump": "G6 24h Chg > -45%",
    "G7_no_parabolic_trap": "G7 1h Chg < +120%",
    "G8_active_1h_flow": "G8 1h Vol ≥ $500",
}
TOTAL_CHECKS = len(TOKEN_CHECK_LABELS) + len(MARKET_CHECK_LABELS)


def _f(val: Any) -> Optional[float]:
    try:
        return float(val) if val is not None and val != "" else None
    except (TypeError, ValueError):
        return None


def base_mint_of(raw_pool: Dict[str, Any]) -> str:
    bid = ((((raw_pool.get("relationships") or {}).get("base_token") or {}).get("data") or {}).get("id")) or ""
    return bid.replace("solana_", "", 1) if bid.startswith("solana_") else bid


async def _fetch_one(client: httpx.AsyncClient, sem: asyncio.Semaphore, root: str, headers: Dict[str, str], mint: str) -> Tuple[str, Optional[Dict[str, Any]], int]:
    cached = _INFO_CACHE.get(mint)
    if cached and time.time() - cached["ts"] < TOKEN_INFO_TTL:
        return mint, cached["info"], 200
    async with sem:
        try:
            r = await client.get(f"{root}/onchain/networks/solana/tokens/{mint}/info", headers=headers)
            if r.status_code == 200:
                info = ((r.json().get("data") or {}).get("attributes")) or {}
                _INFO_CACHE[mint] = {"ts": time.time(), "info": info}
                return mint, info, 200
            return mint, None, r.status_code
        except Exception:
            return mint, None, 0


async def fetch_token_infos(client: httpx.AsyncClient, root: str, headers: Dict[str, str], mints: List[str]) -> Tuple[Dict[str, Optional[Dict[str, Any]]], Dict[str, Any]]:
    """Fetch token info for up to MAX_TOKENS_PER_SCAN distinct mints, concurrently. Returns (mint -> info or None, api_call summary)."""
    uniq = []
    for m in mints:
        if m and m not in uniq:
            uniq.append(m)
    uniq = uniq[:MAX_TOKENS_PER_SCAN]
    t0 = time.perf_counter()
    sem = asyncio.Semaphore(8)
    results = await asyncio.gather(*[_fetch_one(client, sem, root, headers, m) for m in uniq])
    infos = {m: info for m, info, _ in results}
    ok = sum(1 for _, info, _ in results if info is not None)
    sample = []
    for m, info, st in results[:3]:
        sample.append({
            "mint": f"{m[:6]}...{m[-4:]}", "status": st,
            "gt_score": (round(_f((info or {}).get("gt_score")) or 0, 1) if info else None),
            "mint_authority": (info or {}).get("mint_authority"), "freeze_authority": (info or {}).get("freeze_authority"),
        })
    call = {
        "tool": "get_token_info", "method": "GET", "path": "/onchain/networks/solana/tokens/{mint}/info",
        "status": 200 if ok == len(uniq) and uniq else (207 if ok else 0),
        "latency_ms": int((time.perf_counter() - t0) * 1000),
        "summary": f"Read token risk data (GT Score, mint/freeze authority, holder concentration) for {ok} of {len(uniq)} tokens, one call each",
        "sample": sample, "calls_made": len(uniq),
    }
    return infos, call


def _chk(cid: str, group: str, label: str, status: str, detail: str) -> Dict[str, str]:
    return {"id": cid, "group": group, "label": label, "status": status, "detail": detail}


def token_checks(raw_pool: Dict[str, Any], info: Optional[Dict[str, Any]], now_ts: Optional[float] = None) -> Tuple[List[Dict[str, str]], Dict[str, Any]]:
    now_ts = now_ts or time.time()
    G = "token"
    out: List[Dict[str, str]] = []
    facts: Dict[str, Any] = {"info_available": info is not None}
    info = info or {}

    def authority(key: str, cid: str):
        v = str(info.get(key) or "").strip().lower()
        facts[key] = v or None
        if v == "no":
            return _chk(cid, G, TOKEN_CHECK_LABELS[cid], "pass", "renounced")
        if v == "yes":
            return _chk(cid, G, TOKEN_CHECK_LABELS[cid], "fail", "authority is still active, so the creator can still use it")
        return _chk(cid, G, TOKEN_CHECK_LABELS[cid], "unknown", "CoinGecko returned no value")

    out.append(authority("mint_authority", "T1_mint_authority"))
    out.append(authority("freeze_authority", "T2_freeze_authority"))

    gt = _f(info.get("gt_score"))
    facts["gt_score"] = round(gt, 1) if gt is not None else None
    if gt is None:
        out.append(_chk("T3_gt_score", G, TOKEN_CHECK_LABELS["T3_gt_score"], "unknown", "no GT Score"))
    else:
        out.append(_chk("T3_gt_score", G, TOKEN_CHECK_LABELS["T3_gt_score"], "pass" if gt >= 50 else "fail", f"GT Score {gt:.0f}/100"))

    top10 = _f(((info.get("holders") or {}).get("distribution_percentage") or {}).get("top_10"))
    facts["top10_holders_pct"] = round(top10, 1) if top10 is not None else None
    facts["holders_count"] = (info.get("holders") or {}).get("count")
    if top10 is None:
        out.append(_chk("T4_holder_concentration", G, TOKEN_CHECK_LABELS["T4_holder_concentration"], "unknown", "holder data not available yet"))
    else:
        out.append(_chk("T4_holder_concentration", G, TOKEN_CHECK_LABELS["T4_holder_concentration"], "pass" if top10 <= 60 else "fail", f"top 10 hold {top10:.0f}%"))

    created = (raw_pool.get("attributes") or {}).get("pool_created_at")
    age_h = None
    if created:
        try:
            age_h = (now_ts - datetime.strptime(created, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()) / 3600.0
        except ValueError:
            age_h = None
    facts["pool_age_hours"] = round(age_h, 1) if age_h is not None else None
    if age_h is None:
        out.append(_chk("T5_pool_age", G, TOKEN_CHECK_LABELS["T5_pool_age"], "unknown", "no creation time"))
    else:
        txt = f"{age_h:.0f}h old" if age_h >= 1 else f"{max(0, age_h * 60):.0f} min old"
        out.append(_chk("T5_pool_age", G, TOKEN_CHECK_LABELS["T5_pool_age"], "pass" if age_h >= 24 else "fail", txt))

    hp = str(info.get("is_honeypot") or "").strip().lower()
    facts["is_honeypot"] = hp or None
    facts["gt_verified"] = info.get("gt_verified")
    return out, facts


def combine(market_eval: Dict[str, Any], tok_checks: List[Dict[str, str]], facts: Dict[str, Any]) -> Dict[str, Any]:
    """Merge the eight market-structure checks and five token checks into one verdict, score and 'why flagged' list."""
    checks: List[Dict[str, str]] = []
    for gid, ok in (market_eval.get("gates") or {}).items():
        checks.append(_chk(gid, "market", MARKET_CHECK_LABELS.get(gid, gid), "pass" if ok else "fail", ""))
    checks.extend(tok_checks)

    passed = sum(1 for c in checks if c["status"] == "pass")
    failed = [c for c in checks if c["status"] == "fail"]
    unknown = [c for c in checks if c["status"] == "unknown"]
    st = {c["id"]: c["status"] for c in checks}

    gt = facts.get("gt_score")
    top10 = facts.get("top10_holders_pct")
    hard = []
    if facts.get("is_honeypot") in ("yes", "true"):
        hard.append("flagged as a honeypot")
    if st.get("T1_mint_authority") == "fail" and st.get("T2_freeze_authority") == "fail":
        hard.append("mint and freeze authority both still active")
    if gt is not None and gt < 30:
        hard.append(f"GT Score only {gt:.0f}")
    if top10 is not None and top10 > 90:
        hard.append(f"top 10 holders own {top10:.0f}%")
    authority_active = "fail" in (st.get("T1_mint_authority"), st.get("T2_freeze_authority"))

    token_ids = [c["id"] for c in tok_checks]
    token_unknown = any(st[i] == "unknown" for i in token_ids)
    if hard or len(failed) > 4:
        verdict = "HIGH_RISK_RUG"
    elif not failed and not token_unknown and not authority_active:
        verdict = "SAFE_ALPHA"
    elif len(failed) <= 2:
        verdict = "WATCHLIST"
    else:
        verdict = "HIGH_RISK_RUG"

    why = [f"{c['label']} ({c['detail']})" if c["detail"] else c["label"] for c in failed]
    why += [f"{c['label']}: could not verify" for c in unknown]
    return {
        "checks": checks,
        "checks_passed": passed,
        "checks_total": len(checks),
        "safety_score": int(round(passed / max(1, len(checks)) * 100)),
        "verdict": verdict,
        "failed_checks": [c["label"] for c in failed],
        "unknown_checks": [c["label"] for c in unknown],
        "why_flagged": why,
        "hard_flags": hard,
        "token": facts,
    }
