"""Paired solver-policy experiments; no changes to production semantics."""
from __future__ import annotations

import argparse
import cProfile
import json
import pstats
import random
import resource
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import shenzhen.solver as solver
from shenzhen.cards import DRAGON_BASE, FLOWER
from shenzhen.game import apply_move, deal, legal_moves
from shenzhen.textio import parse_board

HARD = Path("tests/solver_cases/hard_dragon_deadlock.txt")
POLICIES = {
    "baseline": (300_000, 1.0, 8),
    "no-proof": (0, 0.0, 8),
    "short-proof": (10_000, 0.1, 8),
    "medium-proof": (50_000, 0.25, 8),
    "weight4": (300_000, 1.0, 4),
    "weight16": (300_000, 1.0, 16),
}


def positions(seeds, pressure_count):
    seen = set()
    for seed in range(seeds):
        state = deal(seed)
        seen.add(state.key())
        yield f"fresh-{seed}", state, "fresh"
    # Reachable mid-game positions sampled by a deterministic walk. Bias
    # toward moving exposed dragons into storage to exercise the proof gate.
    rng = random.Random(20261207)
    count = 0
    for seed in range(1000):
        state = deal(10000+seed)
        for _ in range(60):
            moves = legal_moves(state)
            if not moves or state.is_won:
                break
            dragons = [m for m in moves if m.kind == "tf"
                       and DRAGON_BASE <= state.columns[m.a][-1] < FLOWER]
            move = rng.choice(dragons if dragons and rng.random() < 0.65 else moves)
            state, _ = apply_move(state, move)
            if solver._has_storage_pressure_for_dragon_proof(state) and state.key() not in seen:
                seen.add(state.key())
                yield f"pressure-{seed}-{count}", state, "pressure"
                count += 1
                break
        if count >= pressure_count:
            break
    if count != pressure_count:
        raise RuntimeError(f"generated only {count} pressure states")
    yield "hard-production", parse_board(HARD.read_text()), "hard"


def verify(state, result):
    if result.status is not solver.Status.SOLVED:
        return
    for step in result.steps:
        assert step.state_before == state
        state, collected = apply_move(state, step.move)
        assert state == step.state_after and collected == step.collected
    assert state.is_won


def run_case(name, state, group, policy, budget, nodes):
    cap, fraction, weight = POLICIES[policy]
    proof = solver._dragon_collapse_reachable
    proof_info = {}

    def limited(s, *, max_nodes, deadline):
        started = time.monotonic()
        result = proof(s, max_nodes=min(max_nodes, cap),
                       deadline=min(deadline, started+budget*fraction))
        proof_info.update(nodes=result[1], verdict=result[0],
                          elapsed=time.monotonic()-started)
        return result

    start = time.perf_counter()
    with patch.object(solver, "HEURISTIC_WEIGHT", weight), patch.object(
        solver, "_dragon_collapse_reachable", limited
    ):
        result = solver.solve(state, max_nodes=nodes, time_limit=budget)
    elapsed = time.perf_counter()-start
    verify(state, result)
    return {"case": name, "group": group, "policy": policy, "status": result.status.value,
            "nodes": result.nodes, "elapsed": elapsed, "moves": len(result.steps),
            "proof": proof_info}


def percentile(values, p):
    s = sorted(values)
    return s[max(0, min(len(s)-1, int((len(s)-1)*p+0.5)))]


def compact_key(key):
    # Lossless encoding: eight length-prefixed columns and seven tail
    # values; offset the signed locked-cell markers.
    return b"".join(bytes((len(col),)) + bytes(col) for col in key[:8]) + bytes(
        int(v)+3 for v in key[8:]
    )


def unpack_key(value):
    columns = []
    i = 0
    for _ in range(8):
        n = value[i]
        columns.append(tuple(value[i+1:i+1+n]))
        i += n+1
    tail = [v-3 for v in value[i:]]
    return (*columns, *tail[:-1], bool(tail[-1]))


def key_experiment(state, limit=12000):
    from shenzhen._solver_successors import proof_successor_keys_from_key

    start = solver._search_key(state)
    seen = {start}
    stack = [start]
    while stack and len(seen) < limit:
        for child in proof_successor_keys_from_key(stack.pop()):
            if child is None or child in seen:
                continue
            seen.add(child)
            stack.append(child)
    keys = list(seen)
    started = time.perf_counter()
    packed = [compact_key(key) for key in keys]
    encoding = time.perf_counter()-started
    assert len(set(packed)) == len(keys)
    assert all(unpack_key(b) == k for b, k in zip(packed, keys))
    def probe(items):
        started = time.perf_counter()
        for _ in range(10):
            table = set(items)
            assert all(item in table for item in items)
        return time.perf_counter()-started
    print("KEYS", json.dumps({
        "count": len(keys), "encode_s": encoding,
        "tuple_probe_s": probe(keys), "bytes_probe_s": probe(packed),
        "tuple_shallow_bytes": sum(sys.getsizeof(k) for k in keys),
        "packed_shallow_bytes": sum(sys.getsizeof(k) for k in packed),
    }), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", type=int, default=20)
    parser.add_argument("--pressure", type=int, default=8)
    parser.add_argument("--budget", type=float, default=20)
    parser.add_argument("--nodes", type=int, default=400_000)
    parser.add_argument("--policies", nargs="+", choices=POLICIES, default=list(POLICIES))
    parser.add_argument("--profile", action="store_true")
    args = parser.parse_args()
    cases = list(positions(args.seeds, args.pressure))
    results = []
    for name, state, group in cases:
        order = list(args.policies)
        random.Random(name).shuffle(order)
        case_results = []
        for policy in order:
            row = run_case(name, state, group, policy, args.budget, args.nodes)
            print("CASE", json.dumps(row), flush=True)
            results.append(row)
            case_results.append(row)
        definitive = {row["status"] for row in case_results if row["status"] != "unknown"}
        assert len(definitive) <= 1, (name, case_results)
    for policy in args.policies:
        for group in ("fresh", "pressure", "hard", "all"):
            rows = [r for r in results if r["policy"] == policy
                    and (group == "all" or r["group"] == group)]
            if not rows:
                continue
            elapsed = [r["elapsed"] for r in rows]
            print("SUMMARY", json.dumps({
                "policy": policy, "group": group, "n": len(rows),
                "statuses": dict(Counter(r["status"] for r in rows)),
                "p50": statistics.median(elapsed), "p95": percentile(elapsed, .95),
                "p99": percentile(elapsed, .99), "nodes": sum(r["nodes"] for r in rows),
                "proof_nodes": sum(r["proof"].get("nodes", 0) for r in rows),
                "moves": sum(r["moves"] for r in rows),
            }), flush=True)
    key_experiment(cases[-1][1])
    print("PROCESS_MAX_RSS", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, flush=True)
    if args.profile:
        profiler = cProfile.Profile()
        profiler.runcall(solver.solve, cases[-1][1], max_nodes=args.nodes, time_limit=args.budget)
        pstats.Stats(profiler).strip_dirs().sort_stats("tottime").print_stats(30)


if __name__ == "__main__":
    main()
