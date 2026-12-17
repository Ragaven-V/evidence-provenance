# Preregistration, step 13: feasibility of a log-seeded calibration probe

Written 2026-11-15, before any image was generated or scored for this step.
Prior art: docs/PRIOR_ART_STEP13.md (addendum). Measuring a resizer with test images exists (ResampleScope); JPEG library
fingerprinting exists. What is tested here is whether a probe recorded with each derivation lets the verifier check that
derivation more tightly than the calibrated test D3. No novelty claim.

## Technique (DP)
1. A probe image (640x480, pseudo-random multi-scale pattern) is generated from a seed. In the system the seed is the hash of the
   previous log entry; here it is an integer per source.
2. The station passes the probe through the same tool and settings as the evidence and logs the probe output.
3. The verifier fits, from probe input and output: a separable linear resampling map (free weights per output row and column),
   per-channel gains and an offset for luma, and the quantiser's rounding behaviour. The fit respects JPEG quantisation bins.
4. The verifier applies the fitted map to the parent, takes the block DCT of the predicted luma and compares it with the child's
   quantised luma coefficients: a coefficient is consistent if the prediction falls inside the child's quantisation bin.
   Score = largest per-block excess outside the bins.

## Scope of this step
Resize 640x480 -> 320x240 with JPEG output only. Luma only. Crop, colour-only edits and whole-image edits are not tested.

## Tools (honest pipelines)
Pillow (lanczos / bicubic / bilinear), OpenCV (linear / cubic / area), ImageMagick, ffmpeg, libvips, scikit-image (+ Pillow encoder).
JPEG quality 50, 75, 90 or 95 (ffmpeg: nearest -q:v, as in step 12). Two ways of running a tool:
"two-step" (tool resizes to PNG, the same tool encodes the PNG) for all six; "one-shot" (resize and encode in one call) for
ImageMagick, ffmpeg and libvips. Nine honest copies per source; probe and evidence always go through the same pipeline.

## False claims
Two-step pipeline; the edit is made on the tool's PNG before the tool's own encoder; the probe is processed honestly.
- Main set: noise patch, brightness +/-25, blur sigma 2, copy-move; area drawn from 0.1% to 5% (step 2 definitions).
- Ladder (reported, no bar): brightness +/-2, 4, 8, 16 on 1% of the image; blur sigma 1, 2, 3 on 2% of the image.

## Comparator
D3 as packaged (evidence_provenance/calibrated.py), declared resampler bicubic, declared quality read from the child file
(the convention of steps 10 and 12). Its constants are not changed.

## Data and split
Synthetic scenes, seed 400: sources 0..29 DEV, 30..89 TEST. Photos: the 60 own photos sorted by name, first 24 DEV, last 36 TEST
(one phone; reused from earlier steps). One configuration per source and tool.
Thresholds: 99th percentile of each detector's score on DEV honest copies of the same domain, all tools pooled.

## What may be adjusted, and when
DP's internals (probe pattern, tap count, iterations, block statistic) may be adjusted using DEV sources only. They are then
written to experiments/step13_frozen.json. TEST images are generated and scored once, after freezing. Nothing is changed after that.

## Statements fixed now (per domain, on TEST)
"DP is promising" if both hold:
1. DP flags honest copies at a rate whose Clopper-Pearson 95% upper bound is at most 3% (all tools pooled). Per-tool counts are reported.
2. Pooled detection rate on the main set: DP minus D3 is at least 0.05, and the 95% cluster-bootstrap interval (over sources, 500 resamples) excludes zero.
"Promising overall" needs both domains. Blur detection and the ladders are reported without a bar.
If the statement fails, the idea is reported as not supported and is not added to the project.

## Limits stated in advance
No adaptive attacker in this step. An insider produces the probe output, so the probe only commits the record to one global linear
pipeline; a whole-image change (overall blur, gain, offset) can be absorbed by the fit and must be handled by reporting the measured
kernel, gain and offset. Tools that are not linear and shift-structured (content-aware sharpening, trellis quantisation) are out of scope.
The probe adds one extra file per derivation. Requires the jpeglib package to read JPEG coefficients.

## Amendment 1: what was adjusted on DEV, then frozen (2026-11-15, before any TEST image was generated)
Work used six DEV sources only (synthetic 0, 1, 2, 5 and photos 1, 7, 13) and nine tool settings. Changes to DP's internals:
- Weights are shared by all interior outputs with the same resampling phase (a resizer is shift invariant); only outputs near the
  border get their own weights. Free weights per column fitted the probe but mispredicted the evidence.
- The excess outside a quantisation bin is counted in quantisation steps, not in absolute units.
- The probe is much stronger and covers the whole brightness range (amplitudes 60, 50, 40, 40, 60 at scales 1, 2, 4, 8, 16, clipped
  to 16..240). A weak probe left the gain and the kernel under-determined inside the quantisation bins.
- libvips images are passed in memory; loading by file name returned a cached earlier image.
Tried and not adopted: more fitting rounds, 6 or 10 taps per side, pooling by the largest coefficient, normalising by the probe's own fit error.
Frozen values: experiments/step13_frozen.json. The pass rule, the tools, the edits and the split are unchanged.
The DEV selection criterion was: lowest largest honest score and most small edits (brightness 4 and 8, blur sigma 1) above it.
