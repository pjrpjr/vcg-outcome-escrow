# Changelog

## 1.0.0 - 2026-12-07

- Initial zero-dependency public release of `vcg-outcome-escrow`:
  - `clear_position_vcg()` (`O(N log N)` exact `fractions.Fraction` Generalized Position VCG / Edelman-Ostrovsky-Schwarz Clarke-pivot clearing).
  - `clear_vcg_inbox()` (uniform-slot attention-deposit inbox with spam slashing & algebraic bond conservation).
  - `verify_dsic()` (exhaustive unilateral misreport truthfulness auditor across scaling & `10^-6` boundary probes).
  - `clear_outcome_auction()` (outcome-only reverse auction strictly forbidding hourly/man-day pricing with risk-adjusted second-score settlement).
  - `verify_deliverable_blackbox()` (AST-sandboxed pure-Python acceptance & SLA verifier).
  - `ConservationEscrow` (hash-chained double-entry exact-Fraction escrow enforcing `sum(balances) == deposited` on every transition).
  - `benchmarks/bench_vs_scipy.py` comparing exact-Fraction VCG clearing head-to-head against PyPI `scipy.optimize.milp` (HiGHS) & IEEE-754 float64 drift audit.
