"""CLI entrypoint for vcg-outcome-escrow."""

from __future__ import annotations

import argparse
from fractions import Fraction
import json
from pathlib import Path
from typing import Optional, Sequence

from vcg_escrow.core import (
    ConservationEscrow,
    clear_outcome_auction,
    clear_vcg_inbox,
    verify_deliverable_blackbox,
    verify_dsic,
)

_PASSING_SOURCE = """
def allocate_pro_rata_exact(pool, weights):
    total = sum((Fraction(w) for w in weights), Fraction(0, 1))
    if total <= 0:
        raise ValueError("weights must sum to > 0")
    p = Fraction(pool)
    return [p * Fraction(w) / total for w in weights]
""".strip()

_DRIFT_SOURCE = """
def allocate_pro_rata_exact(pool, weights):
    total = sum(float(Fraction(w)) for w in weights)
    return [Fraction(str(round(float(pool) * (float(Fraction(w)) / total), 2))) for w in weights]
""".strip()


def run_demo() -> dict:
    pitches = [
        {"pitch_id": "p_alpha", "bidder_id": "solver_a", "bond_bid": "120", "passes_precheck": True},
        {"pitch_id": "p_spam", "bidder_id": "spammer", "bond_bid": "95", "is_spam": True, "passes_precheck": False},
        {"pitch_id": "p_beta", "bidder_id": "solver_b", "bond_bid": "80", "passes_precheck": True},
        {"pitch_id": "p_gamma", "bidder_id": "solver_c", "bond_bid": "40", "passes_precheck": True},
    ]
    inbox = clear_vcg_inbox(pitches, slots=2, reserve_bond="25")
    dsic = verify_dsic(
        [{"bidder_id": p["pitch_id"], "bid": p["bond_bid"]} for p in pitches],
        slot_weights=["1", "7/10"],
        reserve_price="25",
    )
    auction = clear_outcome_auction(
        [
            {"bidder_id": "solver_a", "outcome_price": "1500", "promised_sla_hours": "24", "sla_penalty_payout": "300"},
            {"bidder_id": "solver_b", "outcome_price": "1650", "promised_sla_hours": "36", "sla_penalty_payout": "250"},
        ],
        sla_breach_prob="1/20",
        loading_factor="6/5",
    )
    vectors = (
        ((Fraction(100, 1), ["1/3", "1/3", "1/3"]), [Fraction(100, 3), Fraction(100, 3), Fraction(100, 3)]),
        ((Fraction(100, 1), [1, 2, 3]), [Fraction(50, 3), Fraction(100, 3), Fraction(50, 1)]),
    )
    v_pass = verify_deliverable_blackbox(
        _PASSING_SOURCE, "allocate_pro_rata_exact", vectors, promised_sla_hours="24", delivered_hours="12"
    )
    v_fail = verify_deliverable_blackbox(
        _DRIFT_SOURCE, "allocate_pro_rata_exact", vectors, promised_sla_hours="24", delivered_hours="12"
    )

    esc_rel = ConservationEscrow("ctr_release_01", "buyer", "solver_a", "arbiter")
    esc_rel.fund_and_lock(auction["settled_outcome_price"])
    rel_rcpt = esc_rel.verify_and_release(v_pass, arbiter_fee="10")

    esc_sl = ConservationEscrow("ctr_slash_02", "buyer", "solver_b", "arbiter")
    esc_sl.fund_and_lock(auction["settled_outcome_price"])
    sl_rcpt = esc_sl.dispute_and_slash(v_fail, arbiter_fee="10")

    return {
        "ok": True,
        "vcg_inbox": inbox,
        "dsic_audit": dsic,
        "outcome_auction": auction,
        "release_branch": {"verified": v_pass["passed"], "receipt": rel_rcpt},
        "slash_branch": {"verified": v_fail["passed"], "receipt": sl_rcpt},
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(prog="vcg-escrow", description="Exact-rational VCG + Outcome Escrow CLI")
    sub = parser.add_subparsers(dest="cmd")
    demo_p = sub.add_parser("demo", help="Run end-to-end exact VCG + DSIC + AST verify + Conservation Escrow demo")
    demo_p.add_argument("--out-json", default="", help="Optional path to write JSON proof receipt")
    args = parser.parse_args(argv)

    if args.cmd in (None, "demo"):
        res = run_demo()
        text = json.dumps(res, indent=2, ensure_ascii=False)
        out_path = getattr(args, "out_json", "")
        if out_path:
            Path(out_path).parent.mkdir(parents=True, exist_ok=True)
            Path(out_path).write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
