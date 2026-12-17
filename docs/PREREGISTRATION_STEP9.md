# Preregistration, step 9: first test on hand-made edits

Written 2026-11-13, after checking that the files are well formed (pairs, sizes, where pixels changed at full
resolution) and BEFORE any detector was run on them.

## Data
`hand_edits`: 16 originals from the 40-photo set (one phone). 11 `_edit` files, each changed by hand in the phone
gallery editor (erase x5, paint x3, blur x2, background replacement x1), and 5 `_saved` files opened and saved with
no change. The editor re-encodes every file it saves (smaller files, whole-image mean difference about 2 grey levels).
Edit sizes at full resolution range from about 0.1% to 12% of the image; three are large (4%, 7%, 12%).
Note: photos 093141, 093146, 093153, 093155 and others were part of step 8 DEV or TEST halves; the threshold used
here was frozen in step 8 and is not changed.

## Scenario
Parent = the original, resized to 480x640 (portrait kept, no centre crop, so that no edit is cut away; earlier steps
used a 640x480 centre crop). An insider edits the photo, applies the declared transform and declares
"resize of the parent". Child(edit) = declared transform applied to the `_edit` file. Honest children:
(a) exact declared transform of the original, (b) the same transform applied to the `_saved` file.
Declared transforms: resize to 240x320 with resampler in {lanczos, bicubic, bilinear} and JPEG quality in
{50, 75, 90, 95}: 12 per photo, all used, no random choice.

## Detectors and frozen thresholds
- D0: shipped rule, fraction of pixels differing by more than 40 from the exact prediction; flag above 0.002.
- D3: calibrated per-block test, flag above t3 = 4.7417 (frozen in step 8 from 20 DEV photos).
- D4 advisory only: "possible smoothing" if above 5.7876 (step 8, 99.8th percentile). It does not count as a detection.

## What is reported
- Per copy: flag rates. Per photo: "detected" if flagged in at least 7 of the 12 transforms.
- Localisation for D3: the highest-scoring block lies on, or within one block of, the area that really changed.
- False alarms: the same rule on exact copies (16 photos) and on `_saved` copies (5 photos).

## Statement fixed in advance
D3 is "supported on these hand-made edits" if it detects at least 8 of the 11 edited photos and flags at most 1 of the
5 saved photos (per-photo rule). Otherwise the result is reported as not supported. With 11 and 5 photos this is a
small descriptive check, not an estimate of a detection rate; no interval is claimed and nothing is tuned afterwards.
