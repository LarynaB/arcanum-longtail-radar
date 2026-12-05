# Arcanum Long-Tail Radar

**Deterministic (no-LLM) Solana Anti-Rug, Momentum & Wallet Intelligence Agent**  
Built for the **CoinGecko API × Superteam Solana "Long Tail" Hackathon (AI Agents Track, Dec 1–15, 2026)**.

- **Live App**: https://arcanumfleet.tech/longtail
- **Attribution**: Data powered by [CoinGecko API](https://www.coingecko.com/en/api) · On-chain data provided by [GeckoTerminal](https://www.geckoterminal.com)

## Built From Dec 1, 2026
This entire standalone module (`radar.py`, `index.html`, verifiable API call trace, 8-gate anti-rug engine, and Solana wallet + 24h market chart inspector) was built from scratch starting **Dec 1, 2026** for the Long Tail Hackathon.

## How CoinGecko API Is Used
| Endpoint | What it powers |
|----------|----------------|
| `GET /onchain/networks/solana/trending_pools` | Pool Radar, trending mode (liquidity, volume, FDV, price change, buys/sells) |
| `GET /onchain/networks/solana/new_pools` | Pool Radar, new-pool mode |
| `GET /onchain/wallets/{address}/balances?networks=solana` | Wallet Inspector holdings with USD value and 24h change |
| `GET /coins/{id}/market_chart?vs_currency=usd&days=1` | 24h price chart |
| `GET /simple/price` | Market Agent paper-portfolio pricing |
| `GET /search/trending` | Market Agent "trending, not held" |

Every number in the brief links to its call (c1, c2, ...) with HTTP status, latency and a raw response sample.

## How Solana Is Used
- Live Solana DEX pool screening across trending and newly launched pools via CoinGecko's `solana` onchain network.
- 8 deterministic anti-rug safety gates (`G1`–`G8`: liquidity floor, 24h volume, FDV/liquidity sanity, buy/sell balance, tx participation, dump protection, parabolic trap filter, and 1h flow).
- Any Solana base58 wallet address can be scanned live for priced holdings, liquidity depth, and 24h performance, with direct Solscan & GeckoTerminal deep links.
- The optional Market Agent tab answers from a deterministic, cited template; an LLM is only used if you set LLM_BASE_URL and LLM_MODEL, and it may only rephrase the cited facts.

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
- The core product is an anti-rug screen of new and trending Solana pools with an 8-check pass/fail breakdown per pool, which is not in any recipe.
- A Solana wallet inspector that prices any wallet's holdings with a 24h chart.
- The Market Agent tab works with no LLM at all, so every answer is reproducible from the cited calls.

## Screenshots & Demo Video
- **Demo video (<= 3 min)**: https://youtu.be/CSDAONglts4

### 1. Long-Tail Pool Radar (Live CoinGecko Analyst Pro + 8-Gate Anti-Rug Inspector)
![Long-Tail Pool Radar](screenshots/01_pool_radar.png)

### 2. Portfolio Market Agent (Paper Solana Vault + OPSEC-Filtered Local Bridge LLM + Cited Calls)
![Portfolio Market Agent](screenshots/02_portfolio_agent.png)

### 3. Solana Wallet Inspector (49 Live Holdings + 24h CoinGecko Market Chart)
![Solana Wallet Inspector](screenshots/03_wallet_inspector.png)

Data powered by CoinGecko API (https://www.coingecko.com/en/api).

## License
MIT, see LICENSE.
