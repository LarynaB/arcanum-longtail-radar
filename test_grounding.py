"""Unit tests for deterministic grounding check & thin-liquidity flags (Python 3.9)."""

import unittest
from grounding import build_grounded_bullets, verify_bullet_grounding


class TestGroundingVerifier(unittest.TestCase):
    def setUp(self) -> None:
        self.holdings = [
            {"symbol": "SOL", "value_usd": 1250.50, "change_24h_pct": 4.25},
            {"symbol": "JUP", "value_usd": 310.00, "change_24h_pct": -1.80},
        ]
        self.pools = [
            {"name": "ALPHA / SOL", "liquidity_usd": 22000.0, "change_24h_pct": 18.4, "safety_score": 100},
            {"name": "BETA / USDC", "liquidity_usd": 180000.0, "change_24h_pct": -3.2, "safety_score": 75},
        ]
        self.trending_coins = [
            {"symbol": "SOL", "name": "Solana"},
            {"symbol": "BONK", "name": "Bonk"},
            {"symbol": "WIF", "name": "dogwifhat"},
        ]

    def test_valid_numbers_pass_grounding(self) -> None:
        payload = {"total_usd": 1560.50, "weighted_24h": 3.05, "holdings": self.holdings}
        ok, badge = verify_bullet_grounding(
            "Paper portfolio totals $1,560.50 (+3.05% 24h) across 2 holdings [c1].",
            "c1",
            payload,
            {"SOL", "JUP"},
        )
        self.assertTrue(ok)
        self.assertEqual(badge, "✓ grounded to c1")

    def test_hallucinated_number_fails_grounding(self) -> None:
        payload = {"total_usd": 1560.50, "weighted_24h": 3.05, "holdings": self.holdings}
        ok, reason = verify_bullet_grounding(
            "Paper portfolio totals $9,999.00 (+3.05% 24h) [c1].",
            "c1",
            payload,
            {"SOL", "JUP"},
        )
        self.assertFalse(ok)
        self.assertIn("ungrounded number", reason)

    def test_not_held_rejects_held_symbol(self) -> None:
        ok, reason = verify_bullet_grounding(
            "Trending coins not held: SOL, BONK [c3].",
            "c3",
            self.trending_coins,
            {"SOL", "JUP"},
        )
        self.assertFalse(ok)
        self.assertIn("SOL", reason)

    def test_thin_liquidity_flag_added_under_50k(self) -> None:
        bullets = build_grounded_bullets(
            "Which of the new pools I scanned passed all checks?",
            self.holdings,
            self.pools,
            self.trending_coins,
            1560.50,
            3.05,
        )
        joined = " ".join(b["text"] for b in bullets)
        self.assertIn("thin liquidity", joined)
        self.assertIn("+18.40%", joined)
        for b in bullets:
            self.assertTrue(b["badge"].startswith("✓ grounded to c"))


if __name__ == "__main__":
    unittest.main()
