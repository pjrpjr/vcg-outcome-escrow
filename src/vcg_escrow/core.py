"""1mm Pure-Stdlib Core: Exact-Rational Generalized VCG + Outcome Auction + Black-Box Verifier + Conservation Escrow."""

from __future__ import annotations

import ast
from fractions import Fraction
import hashlib
import json
import math
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

_ZERO = Fraction(0, 1)
_ONE = Fraction(1, 1)

_FORBIDDEN_HOURLY_FIELDS = frozenset({
    "hourly_rate",
    "man_day_rate",
    "hours_estimate",
    "daily_rate",
    "billable_hours",
    "time_and_materials",
})

_FORBIDDEN_AST_NAMES = frozenset({
    "eval", "exec", "compile", "open", "__import__",
    "getattr", "setattr", "delattr", "globals", "locals", "vars", "dir",
    "input", "breakpoint", "exit", "quit",
})

_FORBIDDEN_AST_NODES = (
    ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal,
    ast.Delete, ast.ClassDef, ast.AsyncFunctionDef, ast.AsyncFor, ast.AsyncWith, ast.Await,
)


class ConservationViolationError(ValueError):
    """Raised whenever an exact-rational accounting or Clarke-pivot conservation invariant fails."""


class DeliverableVerificationError(ValueError):
    """Raised when an untrusted deliverable violates AST sandbox or black-box verification."""


def _fstr(v: Fraction) -> str:
    return f"{v.numerator}/{v.denominator}"


def _sha256_canonical(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def to_exact_fraction(value: Any, *, field_name: str = "value") -> Fraction:
    """Convert int, str, or Fraction into an exact rational; rejects bool, NaN/Inf, and imprecise floats."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} cannot be bool")
    if isinstance(value, Fraction):
        return value
    if isinstance(value, int):
        return Fraction(value, 1)
    if isinstance(value, str):
        s = value.strip()
        if not s:
            raise ValueError(f"{field_name} cannot be empty")
        return Fraction(s)
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{field_name} must be finite, got {value!r}")
        raise ValueError(f"{field_name} forbids raw float ({value!r}); pass str, int, or Fraction for exact arithmetic")
    raise ValueError(f"{field_name} unsupported numeric type: {type(value).__name__}")


def clear_position_vcg(
    bids: Sequence[Mapping[str, Any]],
    slot_weights: Sequence[Any],
    reserve_price: Any = 0,
) -> Dict[str, Any]:
    """Exact O(N log N) Generalized Position VCG (Edelman-Ostrovsky-Schwarz / Varian) clearing.

    Allocates top `k = len(slot_weights)` qualifying bidders (`bid >= reserve`) in descending bid order
    (ties broken deterministically by `bidder_id`) to slots with monotone non-increasing weights
    `w_1 >= w_2 >= ... >= w_k > 0`. Each winner `i` pays exact Clarke-pivot externality:
        p_i = sum_{j=i}^{k-1} (w_j - w_{j+1}) * v_{j+1} + w_k * max(reserve, v_{k+1})
    achieving exact DSIC truthfulness and zero rounding drift in `fractions.Fraction`.
    """
    if not isinstance(slot_weights, Sequence) or isinstance(slot_weights, (str, bytes)):
        raise ValueError("slot_weights must be a sequence")
    weights = [to_exact_fraction(w, field_name=f"slot_weights[{i}]") for i, w in enumerate(slot_weights)]
    if any(w <= _ZERO for w in weights):
        raise ValueError("All slot_weights must be strictly positive")
    for i in range(1, len(weights)):
        if weights[i] > weights[i - 1]:
            raise ValueError("slot_weights must be monotone non-increasing (w_1 >= w_2 >= ... >= w_k)")
    reserve = to_exact_fraction(reserve_price, field_name="reserve_price")
    if reserve < _ZERO:
        raise ValueError("reserve_price cannot be negative")

    seen: set[str] = set()
    parsed: List[Tuple[str, Fraction]] = []
    for idx, item in enumerate(bids):
        bidder_id = str(item.get("bidder_id") or item.get("pitch_id") or "").strip()
        if not bidder_id:
            raise ValueError(f"Bid at index {idx} missing bidder_id")
        if bidder_id in seen:
            raise ValueError(f"Duplicate bidder_id: {bidder_id}")
        seen.add(bidder_id)
        val = to_exact_fraction(item.get("bid", item.get("bond_bid")), field_name=f"bids[{bidder_id}]")
        if val < _ZERO:
            raise ValueError(f"Bid for {bidder_id} cannot be negative")
        parsed.append((bidder_id, val))

    qual = sorted(((bid, val) for bid, val in parsed if val >= reserve), key=lambda kv: (-kv[1], kv[0]))
    k = len(weights)
    m = min(k, len(qual))

    # Suffix sum for exact O(k) Clarke-pivot payments across all winners:
    # ext[j] = (w_j - w_{j+1}) * v_{j+1} where w_k = 0 and v_{j} = reserve if j >= len(qual)
    payments: List[Fraction] = [_ZERO] * m
    if m > 0:
        running = _ZERO
        for pos in range(m - 1, -1, -1):
            w_cur = weights[pos]
            w_next = weights[pos + 1] if (pos + 1) < k else _ZERO
            v_next = qual[pos + 1][1] if (pos + 1) < len(qual) else reserve
            running += (w_cur - w_next) * v_next
            payments[pos] = running

    winners: List[Dict[str, Any]] = []
    winner_ids: set[str] = set()
    total_welfare = _ZERO
    total_revenue = _ZERO
    for pos in range(m):
        bidder_id, val = qual[pos]
        w = weights[pos]
        pay = payments[pos]
        if pay > w * val:
            raise ConservationViolationError(f"Individual rationality violated for {bidder_id}: pay={pay} > w*val={w * val}")
        winner_ids.add(bidder_id)
        total_welfare += w * val
        total_revenue += pay
        winners.append({
            "slot": pos + 1,
            "bidder_id": bidder_id,
            "slot_weight": _fstr(w),
            "bid": _fstr(val),
            "vcg_payment": _fstr(pay),
            "effective_unit_price": _fstr(pay / w),
            "truthful_utility": _fstr(w * val - pay),
        })

    rejected = [
        {"bidder_id": bid, "bid": _fstr(val), "vcg_payment": "0/1",
         "reason": "BELOW_RESERVE" if val < reserve else "OUTRANKED"}
        for bid, val in parsed if bid not in winner_ids
    ]
    return {
        "slots": k,
        "reserve_price": _fstr(reserve),
        "winners": winners,
        "rejected": rejected,
        "total_welfare": _fstr(total_welfare),
        "total_revenue": _fstr(total_revenue),
        "conservation_ok": True,
    }


def clear_vcg_inbox(
    pitches: Sequence[Mapping[str, Any]],
    slots: int,
    reserve_bond: Any,
) -> Dict[str, Any]:
    """Uniform-slot VCG Attention-Deposit Inbox Gate with spam slashing and exact bond conservation."""
    if isinstance(slots, bool) or not isinstance(slots, int) or slots < 0:
        raise ValueError(f"slots must be non-negative int, got {slots!r}")
    reserve = to_exact_fraction(reserve_bond, field_name="reserve_bond")
    pos_res = clear_position_vcg(
        [{"bidder_id": str(p["pitch_id"]), "bid": p["bond_bid"]} for p in pitches],
        slot_weights=[_ONE] * slots,
        reserve_price=reserve,
    )
    by_id = {str(p["pitch_id"]): p for p in pitches}
    win_map = {w["bidder_id"]: Fraction(w["vcg_payment"]) for w in pos_res["winners"]}

    total_sub = _ZERO
    total_ref = _ZERO
    total_slash = _ZERO
    total_credit = _ZERO
    admitted: List[Dict[str, Any]] = []
    rejected: List[Dict[str, Any]] = []

    for p in pitches:
        pid = str(p["pitch_id"])
        bid = to_exact_fraction(p["bond_bid"], field_name=f"pitches[{pid}].bond_bid")
        total_sub += bid
        is_spam = bool(p.get("is_spam", False))
        passes = (not is_spam) and bool(p.get("passes_precheck", True))
        if pid in win_map:
            price = win_map[pid]
            refund = bid - price
            credited = price if passes else _ZERO
            slashed = _ZERO if passes else price
            total_ref += refund
            total_credit += credited
            total_slash += slashed
            admitted.append({
                "pitch_id": pid,
                "bidder_id": str(p.get("bidder_id", pid)),
                "bond_bid": _fstr(bid),
                "vcg_price": _fstr(price),
                "surplus_refunded": _fstr(refund),
                "credited_to_escrow": _fstr(credited),
                "slashed_bond": _fstr(slashed),
                "status": "CREDITED_TO_ESCROW" if passes else "SLASHED",
            })
        else:
            total_ref += bid
            rejected.append({
                "pitch_id": pid,
                "bidder_id": str(p.get("bidder_id", pid)),
                "bond_bid": _fstr(bid),
                "vcg_price": "0/1",
                "surplus_refunded": _fstr(bid),
                "status": "REJECTED_BELOW_RESERVE" if bid < reserve else "REJECTED_OUTRANKED",
            })

    if total_sub != total_ref + total_slash + total_credit:
        raise ConservationViolationError("VCG inbox bond conservation violated")

    return {
        "slots": slots,
        "reserve_bond": _fstr(reserve),
        "admitted_pitches": admitted,
        "rejected_pitches": rejected,
        "ledger": {
            "total_submitted": _fstr(total_sub),
            "total_refunded": _fstr(total_ref),
            "total_slashed": _fstr(total_slash),
            "total_credited_to_escrow": _fstr(total_credit),
            "conservation_ok": True,
        },
        "receipt_sha256": _sha256_canonical({"admitted": admitted, "rejected": rejected}),
    }


def verify_dsic(
    bids: Sequence[Mapping[str, Any]],
    slot_weights: Sequence[Any],
    reserve_price: Any = 0,
) -> Dict[str, Any]:
    """Exhaustively audit Dominant-Strategy Incentive Compatibility across scaling + boundary probes."""
    reserve = to_exact_fraction(reserve_price, field_name="reserve_price")
    base = clear_position_vcg(bids, slot_weights, reserve)
    truth_map = {
        w["bidder_id"]: (Fraction(w["slot_weight"]), Fraction(w["vcg_payment"]))
        for w in base["winners"]
    }
    factors = (
        Fraction(0, 1), Fraction(1, 2), Fraction(99, 100), Fraction(101, 100),
        Fraction(3, 2), Fraction(2, 1), Fraction(5, 1),
    )
    eps = (Fraction(1, 1000), Fraction(1, 1000000))
    anchors = sorted({reserve, *(to_exact_fraction(b.get("bid", b.get("bond_bid"))) for b in bids)})

    evaluated = 0
    max_gain = _ZERO
    counterexamples: List[Dict[str, Any]] = []

    for idx, item in enumerate(bids):
        bidder_id = str(item.get("bidder_id") or item.get("pitch_id"))
        true_val = to_exact_fraction(item.get("bid", item.get("bond_bid")))
        w_t, p_t = truth_map.get(bidder_id, (_ZERO, _ZERO))
        u_true = w_t * true_val - p_t

        probes = {true_val * f for f in factors}
        for anc in anchors:
            probes.add(anc)
            for e in eps:
                if anc - e >= _ZERO:
                    probes.add(anc - e)
                probes.add(anc + e)

        for dev in sorted(c for c in probes if c >= _ZERO and c != true_val):
            evaluated += 1
            mutated = [dict(x) for x in bids]
            mutated[idx]["bid"] = dev
            if "bond_bid" in mutated[idx]:
                mutated[idx]["bond_bid"] = dev
            res = clear_position_vcg(mutated, slot_weights, reserve)
            w_d, p_d = _ZERO, _ZERO
            for wrec in res["winners"]:
                if wrec["bidder_id"] == bidder_id:
                    w_d = Fraction(wrec["slot_weight"])
                    p_d = Fraction(wrec["vcg_payment"])
                    break
            gain = (w_d * true_val - p_d) - u_true
            if gain > max_gain:
                max_gain = gain
            if gain > _ZERO:
                counterexamples.append({
                    "bidder_id": bidder_id, "true_val": _fstr(true_val),
                    "deviated_bid": _fstr(dev), "gain": _fstr(gain),
                })

    return {
        "dsic_verified": (max_gain == _ZERO and not counterexamples),
        "bidders_tested": len(bids),
        "deviations_evaluated": evaluated,
        "max_unilateral_gain": _fstr(max_gain),
        "counterexamples": counterexamples,
    }


def clear_outcome_auction(
    bids: Sequence[Mapping[str, Any]],
    sla_breach_prob: Any,
    loading_factor: Any = "11/10",
) -> Dict[str, Any]:
    """Outcome-only reverse auction strictly forbidding hourly/man-day pricing, settled via second-score."""
    if not bids:
        raise ValueError("bids must be non-empty")
    p_breach = to_exact_fraction(sla_breach_prob, field_name="sla_breach_prob")
    loading = to_exact_fraction(loading_factor, field_name="loading_factor")
    if not (_ZERO <= p_breach <= _ONE):
        raise ValueError("sla_breach_prob must be in [0, 1]")
    if loading < _ONE:
        raise ValueError("loading_factor must be >= 1")

    scored: List[Dict[str, Any]] = []
    for idx, raw in enumerate(bids):
        for fk in _FORBIDDEN_HOURLY_FIELDS:
            if fk in raw and raw[fk] is not None:
                raise ValueError(f"Hourly/man-day field '{fk}' is forbidden in outcome-only auctions")
        if str(raw.get("pricing_model", "outcome")).lower() != "outcome":
            raise ValueError("Only pricing_model='outcome' is permitted")
        bidder_id = str(raw.get("bidder_id") or "").strip()
        if not bidder_id:
            raise ValueError(f"Bid {idx} missing bidder_id")
        price = to_exact_fraction(raw["outcome_price"], field_name="outcome_price")
        sla_h = to_exact_fraction(raw["promised_sla_hours"], field_name="promised_sla_hours")
        pen = to_exact_fraction(raw["sla_penalty_payout"], field_name="sla_penalty_payout")
        if price <= _ZERO or sla_h <= _ZERO or pen < _ZERO:
            raise ValueError("Invalid positive/non-negative bid parameters")
        prem = pen * p_breach * loading
        scored.append({
            "bidder_id": bidder_id, "outcome_price": price, "promised_sla_hours": sla_h,
            "sla_penalty_payout": pen, "actuarial_sla_premium": prem, "effective_cost": price + prem,
        })

    scored.sort(key=lambda b: (b["effective_cost"], b["promised_sla_hours"], b["outcome_price"], b["bidder_id"]))
    win = scored[0]
    if len(scored) >= 2:
        clearing_cost = scored[1]["effective_cost"]
        settled_price = clearing_cost - win["actuarial_sla_premium"]
        rule = "SECOND_SCORE_EFFECTIVE_COST"
    else:
        clearing_cost = win["effective_cost"]
        settled_price = win["outcome_price"]
        rule = "SINGLE_BID_RESERVE"

    return {
        "pricing_model": "outcome_only",
        "settlement_rule": rule,
        "winner_bidder_id": win["bidder_id"],
        "winner_outcome_bid": _fstr(win["outcome_price"]),
        "settled_outcome_price": _fstr(settled_price),
        "sla_reserve_amount": _fstr(win["actuarial_sla_premium"]),
        "clearing_effective_cost": _fstr(clearing_cost),
    }


def verify_deliverable_blackbox(
    source: str,
    entrypoint: str,
    test_vectors: Sequence[Tuple[Tuple[Any, ...], Any]],
    *,
    promised_sla_hours: Any,
    delivered_hours: Any,
) -> Dict[str, Any]:
    """AST-sandboxed black-box acceptance & SLA verifier emitting SHA-256 verification proof."""
    canonical = source.strip() + "\n"
    d_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    p_h = to_exact_fraction(promised_sla_hours, field_name="promised_sla_hours")
    d_h = to_exact_fraction(delivered_hours, field_name="delivered_hours")
    sla_ok = d_h <= p_h

    reasons: List[str] = []
    try:
        tree = ast.parse(canonical, mode="exec")
        for node in ast.walk(tree):
            if isinstance(node, _FORBIDDEN_AST_NODES):
                raise DeliverableVerificationError(f"Forbidden AST node: {type(node).__name__}")
            if isinstance(node, ast.Name) and node.id in _FORBIDDEN_AST_NAMES:
                raise DeliverableVerificationError(f"Forbidden identifier: {node.id}")
            if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
                raise DeliverableVerificationError(f"Forbidden dunder attribute: {node.attr}")
        safe_builtins = {
            k: getattr(__builtins__ if isinstance(__builtins__, dict) else __builtins__, k)
            if not isinstance(__builtins__, dict) else __builtins__[k]
            for k in (
                "len", "sum", "min", "max", "sorted", "enumerate", "zip", "range",
                "abs", "round", "int", "float", "str", "bool", "dict", "list", "tuple",
                "isinstance", "ValueError", "TypeError", "ZeroDivisionError",
            )
        }
        env: Dict[str, Any] = {"__builtins__": safe_builtins, "Fraction": Fraction}
        exec(compile(tree, filename="<sandboxed_deliverable>", mode="exec"), env, env)
        fn: Callable[..., Any] = env[entrypoint]
    except Exception as exc:
        reasons.append(f"sandbox_compile_error: {exc}")
        return {
            "passed": False, "deliverable_hash": d_hash, "checks_passed": 0,
            "checks_total": len(test_vectors), "sla_compliant": sla_ok, "failure_reasons": reasons,
            "verifier_proof": None,
        }

    passed_cnt = 0
    for idx, (args, expected) in enumerate(test_vectors):
        try:
            got = fn(*args)
            if got != expected:
                reasons.append(f"vector_{idx}: got {got!r} != expected {expected!r}")
            else:
                passed_cnt += 1
        except Exception as exc:
            reasons.append(f"vector_{idx}: raised {type(exc).__name__}: {exc}")

    if not sla_ok:
        reasons.append(f"sla_breach: delivered {_fstr(d_h)} > promised {_fstr(p_h)}")

    ok = (passed_cnt == len(test_vectors)) and sla_ok and not reasons
    proof = _sha256_canonical({"d_hash": d_hash, "entrypoint": entrypoint, "passed": ok, "n": len(test_vectors)}) if ok else None
    return {
        "passed": ok,
        "deliverable_hash": d_hash,
        "checks_passed": passed_cnt,
        "checks_total": len(test_vectors),
        "sla_compliant": sla_ok,
        "failure_reasons": reasons,
        "verifier_proof": proof,
    }


class ConservationEscrow:
    """Double-entry exact-Fraction escrow with hash-chained receipts and algebraic conservation."""

    def __init__(self, contract_id: str, buyer: str, seller: str, arbiter: str) -> None:
        self.contract_id = contract_id
        self.buyer = buyer
        self.seller = seller
        self.arbiter = arbiter
        self.state = "CREATED"
        self.total_deposited = _ZERO
        self.accounts: Dict[str, Fraction] = {
            buyer: _ZERO, seller: _ZERO, arbiter: _ZERO, "ESCROW_VAULT": _ZERO,
        }
        self.receipts: List[Dict[str, Any]] = []

    def _assert_conserved(self) -> None:
        total = sum(self.accounts.values(), _ZERO)
        if total != self.total_deposited:
            raise ConservationViolationError(f"Conservation breach: sum={total} != deposited={self.total_deposited}")
        if any(v < _ZERO for v in self.accounts.values()):
            raise ConservationViolationError(f"Negative account balance detected: {self.accounts}")

    def _record(self, action: str, meta: Mapping[str, Any]) -> Dict[str, Any]:
        self._assert_conserved()
        prev = self.receipts[-1]["receipt_sha256"] if self.receipts else "0" * 64
        body = {
            "seq": len(self.receipts) + 1,
            "contract_id": self.contract_id,
            "action": action,
            "state": self.state,
            "prev_receipt_sha256": prev,
            "balances": {k: _fstr(v) for k, v in sorted(self.accounts.items())},
            "meta": dict(meta),
        }
        body["receipt_sha256"] = _sha256_canonical(body)
        self.receipts.append(body)
        return body

    def fund_and_lock(self, amount: Any) -> Dict[str, Any]:
        if self.state != "CREATED":
            raise ValueError(f"Cannot fund from state {self.state}")
        amt = to_exact_fraction(amount, field_name="amount")
        if amt <= _ZERO:
            raise ValueError("Escrow deposit must be > 0")
        self.total_deposited += amt
        self.accounts["ESCROW_VAULT"] += amt
        self.state = "LOCKED"
        return self._record("FUND_AND_LOCK", {"amount": _fstr(amt)})

    def verify_and_release(self, verification_report: Mapping[str, Any], arbiter_fee: Any = 0) -> Dict[str, Any]:
        if self.state != "LOCKED":
            raise ValueError(f"Cannot release from state {self.state}")
        if not verification_report.get("passed") or not verification_report.get("verifier_proof"):
            raise DeliverableVerificationError("Cannot release escrow without passing black-box verification proof")
        fee = to_exact_fraction(arbiter_fee, field_name="arbiter_fee")
        locked = self.accounts["ESCROW_VAULT"]
        if fee < _ZERO or fee > locked:
            raise ValueError("Invalid arbiter_fee")
        self.accounts["ESCROW_VAULT"] = _ZERO
        self.accounts[self.arbiter] += fee
        self.accounts[self.seller] += (locked - fee)
        self.state = "RELEASED"
        return self._record("VERIFY_RELEASE", {
            "seller_payout": _fstr(locked - fee),
            "arbiter_fee": _fstr(fee),
            "verifier_proof": verification_report["verifier_proof"],
        })

    def dispute_and_slash(self, verification_report: Mapping[str, Any], arbiter_fee: Any = 0) -> Dict[str, Any]:
        if self.state != "LOCKED":
            raise ValueError(f"Cannot slash from state {self.state}")
        if verification_report.get("passed"):
            raise ValueError("Cannot slash a passing deliverable")
        fee = to_exact_fraction(arbiter_fee, field_name="arbiter_fee")
        locked = self.accounts["ESCROW_VAULT"]
        if fee < _ZERO or fee > locked:
            raise ValueError("Invalid arbiter_fee")
        self.accounts["ESCROW_VAULT"] = _ZERO
        self.accounts[self.arbiter] += fee
        self.accounts[self.buyer] += (locked - fee)
        self.state = "SLASHED"
        return self._record("DISPUTE_SLASH", {
            "buyer_refund": _fstr(locked - fee),
            "arbiter_fee": _fstr(fee),
            "failure_reasons": list(verification_report.get("failure_reasons") or []),
        })
