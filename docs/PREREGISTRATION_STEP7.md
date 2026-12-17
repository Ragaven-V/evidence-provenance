# Pre-registration: step 7 (white-box attacker against D5) — written 2026-11-04 BEFORE the run

Same attacker and protocol as docs/PREREGISTRATION_STEP3.md (knows the detector and its exact 1%-FPR threshold, 8-step binary search, cap 60,
random and hide placements, areas 0.1/0.5/2%, seeds 0-2, 40 test sources, 2 configs each), now against D3 and D5.
Thresholds: 99th percentile of that seed's test honest scores in experiments/step6_synth_scores.csv (columns D3 and D5).

Added edit kind BLUR: Gaussian blur of the region with sigma = amplitude / 20 (amplitude 0-60, so sigma 0-3). For blur, the HIDE placement picks, among
12 random candidates, the region with the least fine detail (lowest mean high-frequency energy), which is where blur costs the attacker least.

Rules (fixed now):
(1) No new hole in the old attacks: in the 12 brightness and texture cells, D5's median undetected amplitude is at most 1.25 x D3's in at least 10 cells.
(2) Blur is better covered: in the 6 blur cells, D5's median undetected amplitude is at most D3's in at least 4 cells.
Both must hold for D5 to stay the main method. Otherwise D5 is reported with the hole it opened. No tuning, no changes after the run.
