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

## First run results (2026-12-07)

[GitHub Actions 47767557218](https://github.com/kaaburgh/shenzhen-solitaire-solver-bot/actions/runs/47767557218). No production algorithm change justified by the first colour experiments.

| Normal Telegram | raw slots | exact board | zero-touch | confident-wrong | median ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| baseline | 419/420 | 12/12 | 11/12 | 0 | 91 |
| Lab shape | 419/420 | 10/12 | 9/12 | 0 | 112 |
| soft colour | 399/420 | 8/12 | 3/12 | 6 | 120 |
| Lab + soft | 376/420 | 6/12 | 1/12 | 14 | 121 |
| Lab + shift | 419/420 | 11/12 | 10/12 | 0 | 651 |

R5 correct 11/11 for all methods at normal compression; baseline has no R5 questions and minimum margin 0.059; Lab shape drops that to 0.0229. The baseline does request one G1 confirmation after a B1 misread corrected by the deck. No actual R5 failure screenshot yet.

Solver: 12 fresh, five reachable storage-pressure states, one production deadlock; all six policies gave the same definitive status on each case and each winning line replayed. Hard case: current proof 4.985s, no proof 11.509s, short 11.952s, medium 11.981s. Proof overhead is only milliseconds in these five solvable pressure states. Weight 8 visited fewer nodes than weights 4 and 16 across solved cases. A 12,001-key sample showed packed shallow sizes 0.925 MB vs 1.920 MB and repeated set build+lookup 7.95ms vs 65.98ms, but conversion itself cost 45.9ms. cProfile hard proof: 5.196s successor generation, 1.699s DFS loop, 0.603s sorting, 9.482s total (profiled). Do not extrapolate the set microbenchmark to whole solve.

## Second experiments

- `python experiments/colour_templates_benchmark.py`: build grayscale and true colour templates on the same crops, leaving out an entire source directory per fold. Compare mean gray, mean Lab, fused mean and multiple exemplar versions. Exclude incomplete training folds symmetrically; report each fold and aggregate, with identical existing thresholds and hard hue gate. This is source-group holdout, not proof of independence across games or devices.
- `python experiments/packed_proof_benchmark.py`: exact successor-order comparison on deterministic reachable positions, then six isolated subprocess runs on the hard production case (three per representation). Bytes columns are produced directly, not encoded from tuple children on every edge; normal production proof still uses its existing tuple path. Compare wall time and process high-water RSS. The optional helper argument is for the experiment only until measured and reviewed.
