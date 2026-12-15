"""Unit tests for deterministic grounding check, all-checks logic, and base-asset matching (Python 3.9)."""

import unittest
from grounding import build_grounded_bullets, pool_base_symbol, pool_passed_all_checks, verify_bullet_grounding


def _all_pass_checks():
    return [
        {"id": "M1", "status": "pass"},
        {"id": "T1_mint_authority", "status": "pass"},
        {"id": "T2_freeze_authority", "status": "pass"},
        {"id": "T3_gt_score", "status": "pass"},
        {"id": "T4_top10", "status": "pass"},
    ]


class TestGroundingVerifier(unittest.TestCase):
    def setUp(self) -> None:
        self.holdings = [
            {"symbol": "SOL", "value_usd": 1250.50, "change_24h_pct": 4.25},
            {"symbol": "JUP", "value_usd": 310.00, "change_24h_pct": -1.80},
        ]
        self.pools = [
            {"name": "ALPHA / SOL", "liquidity_usd": 22000.0, "change_24h_pct": 18.4, "safety_score": 100, "checks": _all_pass_checks()},
            {"name": "BETA / USDC", "liquidity_usd": 180000.0, "change_24h_pct": -3.2, "safety_score": 100, "checks": [{"id": "M1", "status": "pass"}, {"id": "T1_mint_authority", "status": "unknown"}]},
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

    def test_unknown_risk_check_fails_all_checks(self) -> None:
        self.assertTrue(pool_passed_all_checks(self.pools[0]))
        self.assertFalse(pool_passed_all_checks(self.pools[1]))

    def test_sol_quote_pool_does_not_match_sol_holding(self) -> None:
        self.assertEqual(pool_base_symbol({"name": "ALPHA / SOL"}), "ALPHA")
        bullets = build_grounded_bullets(
            "Which holdings in this wallet are in trending pools?",
            self.holdings,
            self.pools,
            self.trending_coins,
            1560.50,
            3.05,
        )
        self.assertIn("0 of 2 trending Solana pools match your holdings by base asset", bullets[0]["text"])

    def test_count_equals_listed_names_and_q1_drops_portfolio(self) -> None:
        six_passing = [
            {"name": f"P{i} / SOL", "liquidity_usd": 100000.0, "change_24h_pct": 5.0, "safety_score": 100, "checks": _all_pass_checks()}
            for i in range(1, 7)
        ]
        bullets = build_grounded_bullets(
            "Which of the new pools I scanned passed all checks?",
            self.holdings,
            six_passing,
            self.trending_coins,
            1560.50,
            3.05,
        )
        self.assertIn("6 of 6 scanned pools passed all market-structure and token-risk checks: P1 / SOL, P2 / SOL, P3 / SOL, P4 / SOL, P5 / SOL and 1 more", bullets[0]["text"])
        for b in bullets:
            self.assertNotIn("Paper portfolio totals", b["text"])


if __name__ == "__main__":
    unittest.main()
