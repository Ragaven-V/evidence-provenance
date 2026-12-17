# Preregistration, step 10: honest copies made by real tools

Written 2026-11-13, after checking only file names, image sizes, formats and notes.txt, and BEFORE any detector was run.

## Data
`tool_copies`: 10 originals (2464x3280, from the 40-photo set, byte-identical to it) and 10 honest copies, each resized to
616x820 (25%) with nothing else changed: 4 by Windows Paint, 3 by the Windows Photos app (quality 80 stated),
3 by Photopea (bicubic, quality 90 stated). The plan was 3 tools per photo (30 copies); 1 tool per photo was delivered.
The notes repeat the example wording, so stated settings are treated as unverified; the JPEG quality is read from each file.

## Scenario
Parent = the full-size original. An honest officer declares "resize to 616x820". The tools do not reveal their
resampling filter, so one declaration is fixed for all copies: resampler bicubic, JPEG quality = the value read from the
file's own quantisation tables (`estimate_jpeg_quality`), which is what the encoder check already enforces.

## Detectors and frozen thresholds
- D0: shipped rule against the exact declared prediction, flag above 0.002. Also reported: D0 with the best of the three
  resamplers, as a favourable case for D0.
- D3: flag above t3 = 4.7417 (frozen in step 8; set on 640x480 -> 320x240 Pillow copies, a different scale from this test).
- D4: advisory only, above 5.7876.

## Secondary check, so that tolerance is not mistaken for blindness
Each tool copy gets one synthetic edit: a square of 1% of the area, brightness +25 or -25, position and sign from a fixed
seed, then re-encoded at the file's quality. A plain re-encode with no edit is scored too, as a second honest case.

## Statements fixed in advance (10 copies: descriptive, no rate is claimed)
- "D3 tolerates real-tool honest copies" if it flags at most 1 of 10.
- "D3 is better than the shipped rule on real-tool copies" only if, in addition, D0 flags at least 2 more copies than D3.
- "D3's tolerance is not blindness" if D3 flags at least 8 of the 10 edited copies.
If D3 flags 2 or more honest copies, the result is reported as: D3's ensemble does not cover real tools. Nothing is tuned afterwards.
