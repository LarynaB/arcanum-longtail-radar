# Arcanum Long-Tail Radar

**Deterministic (no-LLM) Solana pool risk scanner, momentum view and wallet inspector. It runs 13 checks per pool: 5 token-risk checks and 8 market-structure checks.**  
Built for the **CoinGecko API × Superteam Solana "Long Tail" Hackathon (AI Agents Track, Dec 1–15, 2026)**.

- **Live App**: https://arcanumfleet.tech/longtail
- **Attribution**: Data powered by [CoinGecko API](https://www.coingecko.com/en/api) · On-chain data provided by [GeckoTerminal](https://www.geckoterminal.com)

## Built From Dec 1, 2026
This entire standalone module (`radar.py`, `index.html`, verifiable API call trace, 13-check pool risk engine, and Solana wallet + 24h market chart inspector) was built from scratch starting **Dec 1, 2026** for the Long Tail Hackathon.

## How CoinGecko API Is Used
| Endpoint | What it powers |
|----------|----------------|
| `GET /onchain/networks/solana/trending_pools` | Pool Radar, trending mode (liquidity, volume, FDV, price change, buys/sells) |
| `GET /onchain/networks/solana/new_pools` | Pool Radar, new-pool mode |
| `GET /onchain/networks/solana/tokens/{mint}/info` | Token-risk checks per pool: mint and freeze authority, GT Score, top-10 holder share (one call per token, cached 5 minutes) |
| `GET /onchain/wallets/{address}/balances?networks=solana` | Wallet Inspector holdings with USD value and 24h change |
| `GET /coins/{id}/market_chart?vs_currency=usd&days=1` | 24h price chart |
| `GET /simple/price` | Market Agent paper-portfolio pricing |
| `GET /search/trending` | Market Agent "trending, not held" |

Every number in the brief links to its call (c1, c2, ...) with HTTP status, latency and a raw response sample.

## How Solana Is Used
- Live Solana DEX pool screening across trending and newly launched pools via CoinGecko's `solana` onchain network.
- 5 token-risk checks per pool (`T1`–`T5`): mint authority renounced, freeze authority renounced, GT Score of 50 or more, top-10 holders at 60% or less, and pool age of 24 hours or more.
- 8 market-structure checks per pool (`G1`–`G8`): liquidity floor, 24h volume, FDV/liquidity sanity, buy/sell balance, tx participation, dump protection, parabolic-move filter and 1h flow. These use pool statistics only and cannot see inside a token.
- Any Solana base58 wallet address can be scanned live for priced holdings, liquidity depth, and 24h performance, with direct Solscan & GeckoTerminal deep links.
- The optional Market Agent tab answers from a deterministic, cited template; an LLM is only used if you set LLM_BASE_URL and LLM_MODEL, and it may only rephrase the cited facts.

## What the checks do and do not tell you
- A pool that passes all 13 checks has passed these checks, which is not a guarantee that it is safe. Nothing here detects every rug, and this is not financial advice.
- A value CoinGecko does not return is shown as unknown (a question mark) and never counts as a pass, so a pool with unverifiable data can reach at most Watchlist.
- Hard flags send a pool straight to High Risk: a honeypot flag, mint and freeze authority both active, GT Score under 30, or top-10 holders above 90%.
- Not checked: liquidity-lock status, wash trading, social or contract audits, and who is behind the token.
- Brand-new pools usually fail the age, liquidity and volume checks, so in New mode most pools are High Risk, which is expected.

## Quickstart
```bash
git clone https://github.com/LarynaB/arcanum-longtail-radar.git
cd arcanum-longtail-radar
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# then put your CoinGecko API key in .env
python server.py
```
Open http://localhost:8000. Without a key the page shows a clear 'No CoinGecko API key found' message.

## How this differs from the Builder Kit recipes
- The core product is a pool risk screen of new and trending Solana pools with a 13-check pass/fail/unknown breakdown per pool, including token authority, GT Score and holder concentration, which is not in any recipe.
- A Solana wallet inspector that prices any wallet's holdings with a 24h chart.
- The Market Agent tab works with no LLM at all, so every answer is reproducible from the cited calls.

## Screenshots & Demo Video
- **Demo video (<= 3 min)**: https://youtu.be/CSDAONglts4
- Screenshots and the demo video show the earlier 8-gate view and are being refreshed to show the 13-check view.

### 1. Long-Tail Pool Radar (Live CoinGecko Analyst Pro + 13-Check Pool Risk Inspector)
![Long-Tail Pool Radar](docs/screenshots/01_pool_radar.png)

### 2. Portfolio Market Agent (Paper Solana Vault + Deterministic Cited Brief)
![Portfolio Market Agent](docs/screenshots/03_grounded_agent.png)

### 3. Solana Wallet Inspector (49 Live Holdings + 24h CoinGecko Market Chart)
![Solana Wallet Inspector](docs/screenshots/02_wallet_inspector.png)

Data powered by CoinGecko API (https://www.coingecko.com/en/api).

## License
MIT, see LICENSE.
