# Preregistration, step 12: adaptive attacker on the benchmark, more honest tools, overhead

Written 2026-11-13 before any of the three parts was run. Thresholds are the step 11 DEV thresholds, unchanged.

## Part A: white-box attacker against the ladder
Protocol of steps 3 and 7: the attacker knows the detector and its exact threshold and binary-searches (8 steps, cap 120) the largest
amplitude that stays undetected. Edits: brightness, texture, blur (sigma = amplitude / 20); areas 0.1%, 0.5%, 2%; placements
"random" and "hide" (region where the D3 ensemble disagrees most; for blur, the flattest region).
Detectors attacked, each with its own step 11 DEV threshold of the same domain: R3, R4a, R4b.
Sources: TEST only. Synthetic scenes 60..99 x seeds 300..302 x 2 transforms = 240 attacks per cell. Photos: the 36 TEST photos
x 3 seeds x 2 transforms = 216 per cell. The attack seed stream differs from the step 11 stream.
Reported: median undetected amplitude per cell and detector (lower is better for the defender).
Statement fixed now, per domain: "R4b leaves the attacker the least room" if its median is no larger than both R3's and R4a's in
at least 10 of the 12 brightness and texture cells. Blur cells are reported without a claim. This is one attack family; results
are stated as "against this attacker".

## Part B: honest copies from more tools
New honest classes, made from the same source and declared transform as in step 11 and scored with the same DEV thresholds:
T1 ImageMagick (`convert`, its default filter), T2 ffmpeg (swscale bicubic + its MJPEG encoder), T3 libvips (pyvips),
T4 scikit-image resize (anti-aliased) + Pillow encoder. JPEG quality: the declared one where the tool takes a quality value;
for ffmpeg the nearest `-q:v` setting, with the quality then read from the file and used as the declared value (as in step 10).
Sources: step 11 TEST sources, seed 300, 2 transforms each (synthetic 90 sources, photos 36).
Reported: false-positive rate of R3, R4a and R4b per tool with Clopper-Pearson upper bounds.
Statement fixed now: "R4b tolerates tool X" if its upper bound is at most 3%. A tool that fails is reported as a tool the
ensemble does not cover; the ensemble is not changed in this step.

## Part C: overhead
Wall-clock time on this machine (2 cores, Python), medians of repeated runs: append and sign an entry; verify a log of 1,000 and
10,000 entries; build and verify inclusion and consistency proofs; fork audit; time windows; and per-claim verification for
R1, R3, R4a, R4b at 640x480. Reported as measured, with the machine named; no pass bar.
