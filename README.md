# vcg-outcome-escrow

Zero-dependency, exact-rational (`fractions.Fraction`) **Generalized Position VCG clearing**, **DSIC truthfulness auditor**, **outcome-only reverse auction**, **AST-sandboxed black-box deliverable verifier**, and **hash-chained double-entry conservation escrow** for autonomous agent markets and verifiable task bounties.

## Why

1. **Exact Rational Arithmetic (`0/1` Conservation Error & Zero Float64 DSIC Drift)**: Floating-point auction and escrow ledgers suffer silent penny-leakage (`3 * round(100/3, 2) == 99.99 != 100.00`) and precision collapse on large bids (`float(10**16 + 1) == float(10**16 + 2)`), breaking tie-breaking and Dominant-Strategy Incentive Compatibility (DSIC). `vcg-outcome-escrow` rejects raw floats at the boundary and executes every Clarke-pivot payment and double-entry escrow transfer in exact `fractions.Fraction`.
2. **`O(N log N)` Exact Position VCG vs General MILP Solvers**: Computes exact multi-slot & position-weighted Clarke-pivot externalities (`p_i = sum_{j=i}^{k-1}(w_j - w_{j+1})v_{j+1} + w_k max(r, v_{k+1})`) **orders of magnitude faster than formulating leave-one-out MILPs in `scipy.optimize.milp` (HiGHS)** with **0 winner divergence** asserted on public GitHub Actions CI.
3. **Outcome-Only + Executable Verification + Algebraic Conservation**: Rejects hourly/man-day billing fields (`hourly_rate`, `man_day_rate`, `billable_hours`), evaluates untrusted pure-Python deliverables inside a strict AST allow-list sandbox (blocking `import`, dunder escapes, `eval`/`exec`/`open`), and settles via `ConservationEscrow` (`VERIFY_RELEASE` / `DISPUTE_SLASH`) with SHA-256 hash-chained receipts.

## Installation

```bash
pip install git+https://github.com/pjrpjr/vcg-outcome-escrow.git@v1.0.0
```

## Quick Start

```python
from fractions import Fraction
import vcg_escrow as ve

# 1. Exact Position VCG clearing & exhaustive DSIC verification
bids = [
    {"bidder_id": "solver_a", "bid": "100/3"},
    {"bidder_id": "solver_b", "bid": "91/3"},
    {"bidder_id": "solver_c", "bid": "70/3"},
    {"bidder_id": "solver_d", "bid": "55/3"},
]
res = ve.clear_position_vcg(bids, slot_weights=["1", "7/10"], reserve_price="12")
audit = ve.verify_dsic(bids, slot_weights=["1", "7/10"], reserve_price="12")
assert res["conservation_ok"] and audit["dsic_verified"]

# 2. Outcome-only reverse auction (forbids hourly/man-day pricing)
auction = ve.clear_outcome_auction(
    [
        {"bidder_id": "solver_a", "outcome_price": "1500", "promised_sla_hours": "24", "sla_penalty_payout": "300"},
        {"bidder_id": "solver_b", "outcome_price": "1650", "promised_sla_hours": "36", "sla_penalty_payout": "250"},
    ],
    sla_breach_prob="1/20",
    loading_factor="6/5",
)

# 3. Hash-chained double-entry conservation escrow
escrow = ve.ConservationEscrow("ctr_01", buyer="buyer", seller="solver_a", arbiter="arbiter")
escrow.fund_and_lock(auction["settled_outcome_price"])
```

Or run the built-in CLI end-to-end verification demo:

```bash
vcg-escrow demo
```

## Reproduce Head-to-Head Benchmark vs `scipy.optimize.milp`

```bash
pip install numpy scipy
python3 benchmarks/bench_vs_scipy.py
```
