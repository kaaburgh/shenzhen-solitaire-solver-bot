# Colour and solver experiments (not production changes)

Baseline: `aae78d814449f3780ed94c7863f2e2ef5f6629ee`.

## Vision

Run `python experiments/colour_benchmark.py`. Same committed templates and geometry for all methods; the existing gray templates are matched against signed Lab a* foreground contrast as an additional shape signal. Compare baseline, Lab shape, soft colour evidence, their combination and a one-pixel registration variant. Thresholds remain unchanged, so scores are not calibrated and no method is production-ready merely because it reduces questions.

Measure native PNG, simulated 1280px JPEG quality 80/50; existing JPEG is not recompressed. The committed bank may overlap with fixtures: this is a paired regression experiment, not an independent test. Real R5 failure images are not yet available. Track exact board, zero-touch wrong, zero-touch, raw reads, R5 diagnostics, open slots and spot checks. The benchmark scores tableau and visible free-cell labels, not raw foundation slots (their spatial order is not encoded by the truth). Zero-touch includes spot checks and layout warnings; counts of open slots are not counts of interview turns. No production thresholds should be loosened without held-out tests.

## Solver performance top five

1. Reproducible corpus: fresh deals, deterministic reachable mid-game states with two matching free dragons, and the production deadlock; each solved line replayed with checked moves. Report per-case and group metrics, compare definitive statuses. Larger runs: `python experiments/solver_benchmark.py --seeds 500 --pressure 100 --profile`.
2. Preliminary proof budget: compare existing policy, disabled, 10k/10% and 50k/25% caps, keeping global time and node budgets.
3. Heuristic search ordering: compare weights 4, 8 and 16, preserving all legal edges and checking wins.
4. Compact keys: sample real canonical proof keys; compare lossless byte encoding, shallow memory, set insert/lookup and conversion cost. Not an end-to-end integration benchmark; shared tuple storage and state objects are excluded.
5. Profile the actual hard proof path; compare hot functions before attempting interning/native acceleration. Overall RSS is process high-water mark, not per-policy RSS.

Run `python experiments/solver_benchmark.py --profile`. Quick CI uses a smaller corpus; timings depend on runner, with policy order shuffled deterministically per case. UNKNOWN is not evidence of unsolvability. Synthetic pressure states may be dead; no known win label is inferred from reachability alone. The 120s production timeout was not reproduced in this environment.
