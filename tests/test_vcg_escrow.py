"""Unit, adversarial DSIC, conservation, and AST sandbox security tests for vcg-outcome-escrow."""

from __future__ import annotations

from fractions import Fraction
import unittest

import vcg_escrow as ve
from vcg_escrow.cli import run_demo


class TestVCGOutcomeEscrow(unittest.TestCase):
    def test_position_vcg_clarke_pivot_and_dsic(self) -> None:
        bids = [
            {"bidder_id": "b1", "bid": "100/3"},
            {"bidder_id": "b2", "bid": "91/3"},
            {"bidder_id": "b3", "bid": "70/3"},
            {"bidder_id": "b4", "bid": "55/3"},
            {"bidder_id": "b5", "bid": "10/1"},
        ]
        weights = ["1", "7/10", "4/10"]
        res = ve.clear_position_vcg(bids, slot_weights=weights, reserve_price="12")
        self.assertTrue(res["conservation_ok"])
        self.assertEqual([w["bidder_id"] for w in res["winners"]], ["b1", "b2", "b3"])
        # Verify exact Clarke pivot by brute-force leave-one-out welfare recalculation
        for wrec in res["winners"]:
            bid = wrec["bidder_id"]
            others = [b for b in bids if b["bidder_id"] != bid]
            w_minus = Fraction(ve.clear_position_vcg(others, weights, "12")["total_welfare"])
            w_alloc_others = sum(
                (Fraction(x["slot_weight"]) * Fraction(x["bid"]) for x in res["winners"] if x["bidder_id"] != bid),
                Fraction(0, 1),
            )
            self.assertEqual(Fraction(wrec["vcg_payment"]), w_minus - w_alloc_others)

        dsic = ve.verify_dsic(bids, slot_weights=weights, reserve_price="12")
        self.assertTrue(dsic["dsic_verified"])
        self.assertGreater(dsic["deviations_evaluated"], 80)
        self.assertEqual(dsic["max_unilateral_gain"], "0/1")

    def test_vcg_inbox_conservation_and_spam_slashing(self) -> None:
        pitches = [
            {"pitch_id": "p1", "bidder_id": "a", "bond_bid": "100/3", "passes_precheck": True},
            {"pitch_id": "p2", "bidder_id": "spam", "bond_bid": "80/3", "is_spam": True, "passes_precheck": False},
            {"pitch_id": "p3", "bidder_id": "c", "bond_bid": "50/3", "passes_precheck": True},
            {"pitch_id": "p4", "bidder_id": "low", "bond_bid": "5/1", "passes_precheck": True},
        ]
        res = ve.clear_vcg_inbox(pitches, slots=2, reserve_bond="10")
        led = res["ledger"]
        self.assertTrue(led["conservation_ok"])
        self.assertEqual(
            Fraction(led["total_submitted"]),
            Fraction(led["total_refunded"]) + Fraction(led["total_slashed"]) + Fraction(led["total_credited_to_escrow"]),
        )
        self.assertEqual(Fraction(led["total_slashed"]), Fraction(50, 3))
        self.assertEqual(Fraction(led["total_credited_to_escrow"]), Fraction(50, 3))

    def test_outcome_auction_forbids_hourly_and_settles_second_score(self) -> None:
        with self.assertRaises(ValueError):
            ve.clear_outcome_auction(
                [{"bidder_id": "x", "outcome_price": "100", "hourly_rate": "50", "promised_sla_hours": "10", "sla_penalty_payout": "20"}],
                sla_breach_prob="1/10",
            )
        with self.assertRaises(ValueError):
            ve.to_exact_fraction(0.1)  # Raw floats rejected strictly

        res = ve.clear_outcome_auction(
            [
                {"bidder_id": "a", "outcome_price": "1000", "promised_sla_hours": "12", "sla_penalty_payout": "200"},
                {"bidder_id": "b", "outcome_price": "1150", "promised_sla_hours": "24", "sla_penalty_payout": "100"},
            ],
            sla_breach_prob="1/10",
            loading_factor="6/5",
        )
        self.assertEqual(res["winner_bidder_id"], "a")
        self.assertEqual(Fraction(res["settled_outcome_price"]), Fraction(1138, 1))

    def test_ast_sandbox_blocks_escapes_and_escrow_conserves(self) -> None:
        for hostile in (
            "import os\ndef f(x): return os.system('id')",
            "def f(x): return open('/etc/passwd').read()",
            "def f(x): return ().__class__.__mro__",
            "def f(x): return eval('1+1')",
        ):
            rep = ve.verify_deliverable_blackbox(
                hostile, "f", [((1,), 1)], promised_sla_hours="10", delivered_hours="5"
            )
            self.assertFalse(rep["passed"])
            self.assertIsNone(rep["verifier_proof"])

        demo = run_demo()
        self.assertTrue(demo["ok"])
        self.assertTrue(demo["dsic_audit"]["dsic_verified"])
        self.assertTrue(demo["release_branch"]["verified"])
        self.assertFalse(demo["slash_branch"]["verified"])
        self.assertEqual(demo["release_branch"]["receipt"]["state"], "RELEASED")
        self.assertEqual(demo["slash_branch"]["receipt"]["state"], "SLASHED")


if __name__ == "__main__":
    unittest.main()
