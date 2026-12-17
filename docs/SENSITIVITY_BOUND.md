# A limit on what can pass the probe test (step 17)

This note states, with a proof, how large a change must be before the probe detector DP2 is certain to flag it, and gives a
second, tighter formula that predicts where detection typically starts. It is a statement about DP2 as frozen in step 15; it is
not a statement about attackers in general. Credit: the argument is the triangle inequality applied to quantisation bins. That
JPEG quantisation bins constrain what an unaltered block can be is the basis of JPEG compatibility forensics (see
Levecque, Butora and Bas, "Dual JPEG Compatibility", 2024). No novelty is claimed for the mathematics.

## Setting
For one 8x8 luma block and one frequency k:
- `D_k`  the coefficient the verifier predicts from the parent with the tool model fitted on the probe.
- `y_k`  the coefficient the honest tool really had before quantising. `r_k = y_k - D_k` is the model's error (unknown).
- `delta_k` the change an edit makes to that coefficient before quantising. The stored level is the quantised `y_k + delta_k`.
- `q_k` the quantisation step, `b` the fitted rounding point. DP2 measures distance to the MODELLED bin of the stored level, which is
  at most `max(1, 2(1-b)) * q_k` wide. The tool's real bin need not be the modelled one. Assumption Q: the tool rounds at some point
  between the fitted `b` and 0.5 (round to nearest). Both bins contain the stored value itself, so together they span at most
  `W_k = (max(1, 2(1-b)) + 2|b - 0.5|) * q_k`.
- `s_k = sigma_k + 0.005 * a`, with `sigma_k` the model error measured on the probe and `a` the block's RMS predicted coefficient.
- DP2 computes `d_k` = distance from `D_k` to the stored bin, the block score `S = sqrt(sum_k (d_k / s_k)^2)`, and flags the image when
  the largest block score exceeds `tau` (18.954).

## Theorem (what cannot pass)
Let `h` be the score the block would have without the edit, and define the edit's size as seen by the detector

    E(delta) = sqrt( sum_k ( max(0, |delta_k| - 2 W_k) / s_k )^2 ).

Then the edited block scores at least `E(delta) - h`. So if the honest copy would not be flagged (`h <= tau`), every edit with
`E(delta) > 2 tau` in some block is flagged.

Proof. The true edited value `y_k + delta_k` lies in the tool's real bin of the stored level. That bin and the modelled bin together
span at most `W_k`, and `d_k` is the distance from `D_k` to the modelled bin, so
`d_k >= |y_k + delta_k - D_k| - W_k = |delta_k + r_k| - W_k >= (|delta_k| - 2 W_k) - (|r_k| - W_k)`. Taking positive parts,
`d_k >= max(0, |delta_k| - 2 W_k) - max(0, |r_k| - W_k)`. Without the edit the same argument gives `d_k(honest) >= max(0, |r_k| - W_k)`,
so the weighted norm of the second term is at most `h`. The triangle inequality for the weighted norm gives `S >= E(delta) - h`. QED.

What the theorem assumes: assumption Q; the edit is made before the tool's encoder quantises; the stored file is a real JPEG whose table equals
the probe's (otherwise DP2 flags it anyway); the honest copy would pass, which held for 807 of 810 honest copies in step 15.
What it does not cover: an edit that also changes the probe response, a different tool on the evidence than on the probe
(the model error is then not `r`), chroma-only edits, and edits below the limit.

## Corollary (uniform brightness change on a whole block)
A change of `A` grey levels on all three channels of one aligned 8x8 block changes only the DC coefficient, by `8 c A`, where `c` is the
fitted luma gain (about 1). It is certain to be flagged when

    A > A_G = (W_0 + tau * s_0) / (4 c).

`A_G` can be computed for every block of every derivative from its own file and its own probe. The largest `A_G` over the blocks
of an image is a certificate for that image: "no uniform change above this on any whole block would have passed".

## Typical formula (a prediction, not a guarantee)
If the prediction sits at a random place inside its bin and the model error is small against `tau * s_0`, detection of the same edit
typically starts near

    A_T = (w_0 / 2 + tau * s_0) / (8 c),      w_0 = max(1, 2(1-b)) * q_0 (the modelled bin width, without the correction term)

about half the guaranteed value. On 72 development blocks (step 15 development scenes) the first detected whole number of grey
levels lay between `A_T - 1.6` and `A_T + 1.7` and never above `A_G`.

## Reading the formula
`W_0` is about the JPEG step and `s_0` shrinks as the tool model gets more exact. Measured on the 60 test scenes of step 17 (medians):
| JPEG quality | Detection typically starts at | Guaranteed above (block) | Certificate of the image (worst block) |
|---|---|---|---|
| 50 | 6 grey levels | 14.9 | 16.4 (largest 21.7) |
| 75 | 3 | 7.4 | 7.8 (largest 13.4) |
| 90 | 2 to 3 | 4.8 | 5.2 (largest 10.2) |
| 95 | 2 | 4.7 | 5.0 (largest 9.5) |
This is why DP2 is weak at low quality (steps 14 and 15), and it says what a station must do to get a given sensitivity: export at
a higher quality. The guarantee is about twice the measured starting point for brightness and about three times for texture: it is
safe, not tight.

## Correction (17 November 2026, after the first test run)
The first version of this note used `W_k = max(1, 2(1-b)) * q_k` and said "the true value lies in the stored bin". That is only true
when the fitted rounding point is the tool's real one. The fitted `b` was 0.44 to 0.58 across tools, and for the libjpeg tools the real
value is 0.5, so the first proof had a gap. A counterexample to the first statement exists (`tests/test_bound.py`, one coefficient:
edit size 15.8 against a score of 13.4). The note above is the corrected version; it adds `2|b - 0.5| q_k` to the width.
Effect on the numbers: the guaranteed limit grows by 0.04 grey levels in the median and 0.76 at most. The step 17 test was run with the
first formula as preregistered (no miss in 880 edits). Re-run with both formulas: every edit above the corrected limit was flagged
(674 of 674 brightness, 623 of 623 texture), and the first run's numbers were reproduced exactly.
The first formula was never violated in the test, but it is not proven; only the corrected one is quoted.
