# Preregistration, step 14: attacking the calibration probe (DP)

Written 2026-11-15, before any attack was run. DP, its frozen settings (experiments/step13_frozen.json) and both thresholds
(99th percentile of DEV honest scores in experiments/step13_dev.csv, per domain) are those of step 13 and are not changed.

## Part A: white-box attacker, DP against D3
The attacker knows the detector, its threshold and the fitted pipeline (the attacker made the probe output).
Pipeline as in step 13: the tool resizes to PNG, the edit is made, the same tool encodes. The probe is processed honestly.
- Edits: brightness (+/- amplitude, sign chosen away from clipping), texture (uniform noise of that amplitude), blur (sigma = amplitude / 20).
- Areas: 0.1%, 0.5%, 2% of the image.
- Placement: three candidates per case (random, the flattest region, the busiest region by local standard deviation);
  the attacker keeps, separately for each detector, the placement that hides the most.
- Search: largest undetected amplitude by bisection (7 steps, cap 120). If the honest copy itself is flagged the value is 0.
- Cases: TEST sources only: synthetic scenes 30..59 (30 cases) and photos 24..59 (36 cases). One tool per case, rotating through
  Pillow, OpenCV, ImageMagick, ffmpeg, libvips, scikit-image; JPEG quality drawn from 50, 75, 90, 95.
Reported: median largest undetected amplitude per cell (3 edits x 3 areas) and detector; lower is better for the defender.
Brightness medians are also reported per JPEG quality.
Statement fixed now, per domain: "DP leaves the attacker less room than D3" if DP's median is lower than or equal to D3's in at
least 7 of the 9 cells. "Supported" needs both domains. This is one attack family and 30 to 36 cases per cell; it is stated as
"against this attacker". An attacker who edits quantised coefficients directly is not run; its room is discussed in the results.

## Part B: whole-image edits absorbed by the probe
The insider applies the same whole-image operation to the evidence and to the probe output, so that the fit absorbs it:
Gaussian blur sigma 0.7 and 1.5, brightness +8, contrast x1.08 about mid-grey, and gamma 0.9 (not linear, as a control).
The verifier reports three measured pipeline parameters from every fit: overall gain, offset at mid-grey, and the kernel's response
at 0.125 cycles per input pixel (geometric mean of horizontal and vertical). A fit is "implausible" if any parameter lies outside
the range seen on honest DEV fits (step 13 DEV sources, six tools, two-step).
- Cases: TEST synthetic 30..49 and photos 24..43, six tools each (240 cases per operation), quality drawn as above.
Reported per operation: share flagged by DP alone; share with an implausible fit; share caught by either.
Also reported: share of honest TEST fits that are implausible (false alarms of the plausibility check).
Statement fixed now: "absorbed whole-image edits are exposed" if, for each of the four linear operations, at least 90% of cases are
caught by either check, and the Clopper-Pearson 95% upper bound of honest implausible fits is at most 5%.
If this fails, the result is reported as a limit of DP: a probe made by the insider cannot rule out those whole-image changes.

## Ratings (asked by the student)
Before this step: novelty 4, strength of results 5.5. A failure of Part A lowers strength; a failure of Part B is a stated limit of
the technique and lowers strength less. Nothing is tuned after the results are seen.
