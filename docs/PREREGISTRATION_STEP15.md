# Preregistration, step 15: calibration probe, version 2 (DP2), on fresh synthetic scenes

Written 2026-11-16, before any fresh scene (seed 500) was generated or scored.
Why: step 14 failed on synthetic scenes. Analysis of step 13 DEV data (not TEST) showed two causes inside version 1: the bin edges
were widened by the probe's worst misfits (to about one full step at JPEG quality 50), and the score was counted in quantisation
steps, so the threshold was set by high-quality files and low-quality files were over-tolerated.

## Version 2
- Bins tile the line; one parameter (the quantiser's rounding point) is estimated from the probe by a median.
- The distance of a prediction outside the child's bin is divided by the model error of that frequency, measured on the probe.
- Candidate block statistics, pooling and an activity term are computed side by side on DEV; one is chosen on DEV and frozen.
Not changed: the probe, the resampling fit, the tools, the edits, D3.

## Data
- Synthetic scenes with a NEW seed (500): scenes 0..59 are DEV, scenes 60..149 are TEST. No scene of steps 13 or 14 is reused.
- Photos: only the 24 photos that have always been development photos, used during development to check version 2 does not get worse
  on photos. No photo test is run in this step: the 36 test photos have been seen. A photo claim needs new photos.
- TEST scenes are generated and scored once, after `experiments/step15_frozen.json` is written.

## Part A: detection (step 13 protocol, six tools, two-step and one-shot honest copies)
Thresholds: 99th percentile of DEV honest scores (synthetic), for DP2 and for D3.
Statement: "DP2 passes detection" if on TEST (1) DP2's honest false-alarm rate has a Clopper-Pearson 95% upper bound of at most 3%,
and (2) pooled detection on the main edit set, DP2 minus D3, is at least 0.05 with the 95% cluster-bootstrap interval excluding zero.

## Part B: white-box attacker (step 14 protocol, unchanged)
Brightness, texture and blur; areas 0.1%, 0.5%, 2%; three placements, best kept per detector; bisection with 7 steps, cap 120.
Cases: TEST scenes 60..99 (40 cases), one tool per case in rotation.
Statement: "DP2 leaves the attacker less room than D3" if DP2's median is lower than or equal to D3's in at least 7 of the 9 cells.

## Overall
"Version 2 is supported on synthetic scenes" needs Part A and Part B. Version 1's numbers on the same TEST are reported beside it.
If it fails, the result is reported and the probe stays a candidate with the narrower claim of step 14.

## Stated in advance
Still one resize ratio (2:1), luma only, synthetic edits, synthetic scenes only for the claim, one attack family.
Choosing among candidate statistics on DEV is a form of fitting; that is why TEST uses fresh scenes and is scored once.
Ratings before this step: novelty 4, strength of results 5. A pass can raise strength; a failure leaves it at 5.

## Amendment 1: choices made on DEV, then frozen (2026-11-16, before any TEST scene was generated)
DEV = synthetic scenes 0..59 (seed 500) and the 24 development photos. What was done:
- The rounding point is not estimated by a median (biased towards zero inside a bin); it is the value that makes the predicted level
  agree most often with the stored level.
- Eleven block statistics were scored side by side. Chosen: `L2e05` = per block, the root sum of squares of
  (distance outside the bin) / (model error of that frequency + 0.005 x the block's RMS coefficient); the image score is the largest block.
  Reason: best DEV detection of small brightness and texture changes together with the highest main-set rate, on scenes and on photos.
- A longer, over-relaxed fitting schedule (12 fixed rounds, relaxation 1.8) was tried on all DEV sources. It caught large texture at
  JPEG quality 50 better (0.75 against 0.25) but small changes worse (brightness 2: 0.20 against 0.49). Not adopted. Its scores are kept in
  `experiments/step15_dev_schedule2.csv`.
- A rule "flag if DP2 or D3 fires" was evaluated on DEV. It lifts large texture at quality 50 to 0.58. Not adopted for the claim: the
  detector under test stays probe-only, so that the result says something about the probe itself.
- Known weak spot going into TEST: texture noise at JPEG quality 50, where DEV shows D3 ahead (0.75 against 0.25 for amplitude 24).
Frozen: statistic, fit schedule and the three thresholds in `experiments/step15_frozen.json`. The pass rules are unchanged.
