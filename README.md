# Arcanum Long-Tail Radar

**Zero-LLM Deterministic Solana Anti-Rug, Momentum & Wallet Intelligence Agent**  
Built for the **CoinGecko API × Superteam Solana "Long Tail" Hackathon (AI Agents Track, Dec 1–15, 2026)**.

- **Live App**: https://arcanumfleet.tech/longtail
- **Attribution**: Data by [CoinGecko API](https://www.coingecko.com/en/api)

## Built From Dec 1, 2026
This entire standalone module (`radar.py`, `index.html`, verifiable API call trace, 8-gate anti-rug engine, and Solana wallet + 24h market chart inspector) was built from scratch starting **Dec 1, 2026** for the Long Tail Hackathon.

## How CoinGecko API Is Used
- **`GET /api/v3/onchain/networks/solana/trending_pools`** & **`new_pools`** (Analyst Pro): Streams live Solana DEX pool liquidity, 24h/1h volume, FDV, price changes, and buy/sell transaction counts.
- **`GET /api/v3/onchain/wallets/{address}/balances?networks=solana`**: Prices every Solana token holding in any wallet address with USD value, 24h change, and CoinGecko coin ID.
- **`GET /api/v3/coins/{id}/market_chart?vs_currency=usd&days=1`**: Renders a live 24h price chart for the wallet's largest CoinGecko-listed holding.
- **Verifiable Provenance**: Every number in the agent's executive brief cites and links directly to the exact CoinGecko API call (`c1`, `c2`) with HTTP status, latency (`ms`), and raw response sample.

## How Solana Is Used
- Live Solana DEX pool screening across trending and newly launched pools via CoinGecko's `solana` onchain network.
- 8 deterministic anti-rug safety gates (`G1`–`G8`: liquidity floor, 24h volume, FDV/liquidity sanity, buy/sell balance, tx participation, dump protection, parabolic trap filter, and 1h flow).
- Any Solana base58 wallet address can be scanned live for priced holdings, liquidity depth, and 24h performance, with direct Solscan & GeckoTerminal deep links.

## Quickstart
```bash
git clone https://github.com/LarynaB/arcanum-longtail-radar.git
cd arcanum-longtail-radar
cp .env.example .env
# Add your CoinGecko Analyst Pro API key to .env
pip install httpx fastapi uvicorn
python3 -c "import asyncio; from radar import scan_solana_longtail; print(asyncio.run(scan_solana_longtail('trending'))['data_source'])"
```

## Screenshots & Demo Video
- **Demo video (<= 3 min)**: https://youtu.be/CSDAONglts4

### 1. Long-Tail Pool Radar (Live CoinGecko Analyst Pro + 8-Gate Anti-Rug Inspector)
![Long-Tail Pool Radar](screenshots/01_pool_radar.png)

### 2. Portfolio Market Agent (Paper Solana Vault + OPSEC-Filtered Local Bridge LLM + Cited Calls)
![Portfolio Market Agent](screenshots/02_portfolio_agent.png)

### 3. Solana Wallet Inspector (49 Live Holdings + 24h CoinGecko Market Chart)
![Solana Wallet Inspector](screenshots/03_wallet_inspector.png)

Data powered by CoinGecko API (https://www.coingecko.com/en/api).
