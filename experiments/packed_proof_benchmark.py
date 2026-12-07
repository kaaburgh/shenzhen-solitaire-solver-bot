"""End-to-end proof benchmark with bytes columns, exact differential checks."""
from __future__ import annotations

import argparse
import json
import random
import resource
import subprocess
import sys
import time
from pathlib import Path
from unittest.mock import patch

import shenzhen.solver as solver
from shenzhen._solver_successors import proof_successor_keys_from_key
from shenzhen.game import apply_move, deal, legal_moves
from shenzhen.textio import parse_board

HARD = Path("tests/solver_cases/hard_dragon_deadlock.txt")


def pack(key):
    return (*map(bytes, key[:8]), *key[8:])


def unpack(key):
    return (*map(tuple, key[:8]), *key[8:])


def compact_proof(state, *, max_nodes, deadline):
    start = pack(solver._search_key(state))
    seen = {start}
    stack = [start]
    cache = {}
    nodes = 0
    while stack:
        if nodes >= max_nodes or time.monotonic() >= deadline:
            return None, nodes
        key = stack.pop()
        nodes += 1
        for child in proof_successor_keys_from_key(key, cache, _packed_columns=True):
            if child is None:
                return True, nodes
            if child not in seen:
                seen.add(child)
                stack.append(child)
    return False, nodes


def differential():
    rng = random.Random(20261207)
    count = 0
    for seed in range(50):
        state = deal(seed)
        for _ in range(35):
            key = solver._search_key(state)
            a = list(proof_successor_keys_from_key(key, {}))
            b = [None if child is None else unpack(child)
                 for child in proof_successor_keys_from_key(pack(key), {}, _packed_columns=True)]
            # Exact order too, so DFS behavior must be unchanged, not merely
            # reachability. This covers the real fallback for auto-resolve.
            assert a == b, (seed, state)
            count += 1
            moves = legal_moves(state)
            if not moves or state.is_won:
                break
            state, _ = apply_move(state, rng.choice(moves))
    print("DIFFERENTIAL", count, flush=True)


def worker(mode):
    state = parse_board(HARD.read_text())
    fn = solver._dragon_collapse_reachable if mode == "tuple" else compact_proof
    started = time.perf_counter()
    with patch.object(solver, "_dragon_collapse_reachable", fn):
        result = solver.solve(state, max_nodes=400_000, time_limit=60)
    print(json.dumps({"mode": mode, "status": result.status.value, "nodes": result.nodes,
                      "elapsed": time.perf_counter()-started,
                      "max_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=("tuple", "bytes"))
    args = parser.parse_args()
    if args.worker:
        worker(args.worker)
        return
    differential()
    results = []
    for mode in ("tuple", "bytes", "bytes", "tuple", "tuple", "bytes"):
        output = subprocess.check_output([sys.executable, __file__, "--worker", mode], text=True)
        row = json.loads(output)
        assert row["status"] == "unsolvable" and row["nodes"] == 287972, row
        results.append(row)
        print("PACKED", json.dumps(row), flush=True)


if __name__ == "__main__":
    main()
