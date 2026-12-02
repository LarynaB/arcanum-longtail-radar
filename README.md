# 🦎 Arcanum Long-Tail Radar

**Real-time Solana Long-Tail DEX Pool Anti-Rug & Momentum Agent**

Built for the **CoinGecko API × Superteam Solana "Long Tail" Hackathon (Dec 1–15, 2026)** — Track 2: *AI Agents (research, monitor & act on live data)*.

> **Data by CoinGecko API**

## What It Does
- **Live Long-Tail Solana Ingestion:** Queries CoinGecko's Onchain API (`pro-api.coingecko.com/api/v3/onchain/networks/solana/trending_pools` & `new_pools`) using `COINGECKO_API_KEY`.
- **8 Deterministic Anti-Rug Safety Gates (`$0` cloud LLM burn):**
  1. `G1_liquidity_floor` (`>= $15,000`)
  2. `G2_volume_activity` (`24h vol >= $10,000`)
  3. `G3_fdv_to_liq_sanity` (`FDV / Liquidity <= 150x`)
  4. `G4_buy_sell_balance` (`35%–85% buy ratio`)
  5. `G5_tx_participation` (`>= 25 tx / 24h`)
  6. `G6_no_extreme_dump` (`24h change > -45%`)
  7. `G7_no_parabolic_trap` (`1h change < +120%`)
  8. `G8_active_1h_flow` (`1h vol >= $500`)
- **Agent-Ready JSON API:** Exposes `GET /api/longtail/scan?mode=trending|new` with `"attribution": "Data by CoinGecko API"` and per-pool safety verdicts (`SAFE_ALPHA`, `WATCHLIST`, `HIGH_RISK_RUG`).

## Live Demo
- **UI:** `https://arcanumfleet.tech/longtail`
- **Agent JSON API:** `https://arcanumfleet.tech/api/longtail/scan?mode=trending`
