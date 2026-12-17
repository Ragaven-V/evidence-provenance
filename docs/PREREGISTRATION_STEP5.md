# Pre-registration: step 5, idea 1 (encoder-conditioned ensemble, D3b) — written 2026-11-03 BEFORE any D3b number was produced

## Idea
A JPEG file carries its own quantisation tables and chroma subsampling. D3 guesses the encoder (declared quality +-2/+-3, both subsamplings).
D3b reads quality (nearest standard libjpeg table) and subsampling from the file and builds the ensemble from those only; only the resampling
filters still vary. Expected effects: smaller ensemble disagreement (less room to hide), fewer false alarms from honest copies with a different
quality (class L2). Declared-vs-file quality mismatch is reported as a separate flag and is NOT counted in edit-detection FPR.

## Fixed design
- Paired comparison on identical children: D3 (frozen constants: block 8, floor 1.0) vs D3b (block 8; floor tuned on dev only from {0.25, 0.5, 1, 2, 4}).
- Data, honest classes L0-L4, edit types, areas, splits, seeds: as in step 2 (synthetic, 5 seeds) and step 4 (20 real photos, 5 seeds).
- Tuning: seed 100 dev split, honest L0-L3, edits noise and brightness only. Then frozen.
- Attacker: step 3 protocol (white-box, 8-step search, random and hide placement, brightness and texture, areas 0.1/0.5/2%, seeds 0-2, 40 sources), run against both D3 and D3b with each detector's own 1%-FPR threshold.

## Decision rule (fixed now)
Adopt D3b as the main method if, on synthetic test, either
(a) TPR_D3b - TPR_D3 >= 0.02 with the 95% cluster-bootstrap interval excluding 0, or
(b) D3b's median undetected amplitude is <= 0.75 x D3's in at least 8 of the 12 attacker cells,
AND in both cases TPR_D3b >= TPR_D3 - 0.02 on synthetic test and on real photos.
Otherwise keep D3 and report D3b as a negative result. No retuning after seeing test numbers. Blur (idea 2) is a separate step.
