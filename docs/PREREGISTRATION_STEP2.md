# Pre-registration: step 2 (calibrated local test)  — written 2026-11-03, BEFORE any detector was run

## Question
Does a per-block test calibrated against an ensemble of plausible pipelines (D3) detect local edits to
a declared derivative better than the shipped threshold check (D0), at the same false-positive rate?

## Detectors (scores: higher = more suspicious)
- D0 shipped rule: fraction of pixels differing by > 40 after re-applying the declared pipeline (parent known).
- D1 exact reproduction: fraction of pixels differing at all from the declared pipeline's output.
- D2 blind noise inconsistency: no parent; robust z of block noise level (max over 16x16 blocks).
- D3 calibrated per-block test: per block, residual to the best-fitting ensemble member divided by the ensemble's
  own disagreement in that block (plus a floor); score = max over blocks.

## Data (synthetic scenes only; no real photographs yet — stated limitation)
- Honest derivatives (negatives): L0 exact declared pipeline; L1 declared resample mislabelled (another filter);
  L2 JPEG quality off by 1-5; L3 other Pillow JPEG options (4:4:4, optimize); L4 OpenCV resize + encoder (foreign tool).
- Edits (positives): edit applied to the declared output, then re-encoded at the DECLARED quality (adaptive attacker).
  Types: noise patch, brightness shift, blur retouch, copy-move. Edited area: 0.1, 0.25, 0.5, 1, 2, 5 % of pixels.
- Split by source image, 40% dev / 60% test. Dev: types noise patch and brightness only, honest L0-L3.
  Test: all four types, honest L0-L4 (L4 and copy-move and blur are held out of every tuning step).
- 5 seeds (5 independent dataset draws).

## Metrics and decision rule (fixed now)
- PRIMARY: TPR at 1% FPR on the test negatives (threshold = 99th percentile of test negatives' scores), pooled over all
  edit types and areas, per seed, then averaged over seeds.
- Go: mean(TPR_D3) - mean(TPR_D0) >= 0.05 AND the 95% cluster-bootstrap interval (resampling source images,
  pooled across seeds) of the difference excludes 0. Also D3 must be at least as good as D1 minus 0.02, else D1 is the real baseline to beat
  and I report D3 vs D1 as the headline.
- SECONDARY: thresholds chosen on dev negatives at 1% FPR, report realised test FPR and TPR; per-area and per-type tables;
  FPR on L4 alone.
- If Go fails, report it as a negative result. No re-tuning the margin, split, or edit types after seeing test numbers.
- Tuning of D3's constants (block size, floor, ensemble) uses dev data only, and is frozen before the test run.

## Amendment 1 (2026-11-03, after the first test run; v1 results kept in experiments/step2_*_v1.*)
Bug: the edit-area index never reached 5% in the test split (4 edit types made `e // 4` and `c` only span indices 0-4), so
the 5% area was missing from test. Fix: index `(e // len(edits) + 2*c) % 6`, which covers all six areas in both splits.
Nothing else changed: same frozen D3 constants (block 8, floor 1.0), same metrics, same Go rule, same seeds. The v1 verdict (GO) is
reported alongside v2; if v2 disagrees, v2 is the one that counts and the disagreement is reported.
