# Preregistration, step 11: benchmark and ablation ladder

Written 2026-11-13, before the benchmark code was run. This is the scaled-down version of the plan in docs/PLAN.md:
the plan asked for 1,000 public images; public image sets cannot be downloaded in this environment, so the sources are
150 synthetic scenes and the 60 own photos (one phone). This is a stated limit, not a choice made after seeing results.

## Sources and split
- Synthetic: scenes 0..149 for each of 3 seeds (300, 301, 302). Sources 0..59 = DEV (40%), 60..149 = TEST (60%).
- Photos: the 60 own photos (20 + 40) at 640x480 centre crop, sorted by name; first 24 = DEV, last 36 = TEST; the same 3 seeds
  vary the transforms. Many of these photos were used in steps 4, 8, 9 and 10; no threshold from those steps is reused here.
- Every threshold is the 99th percentile of the rung's score on DEV honest cases of the same domain (synthetic or photo).
  No attack case is used for tuning, so every attack class is "held out" from tuning. Photo DEV is small (24 photos), so
  the realised false-positive rate on TEST is reported with a Clopper-Pearson 95% upper bound next to every TPR.

## Cases
Per source and seed, 2 declared transforms (step 2 generator: resize or crop, JPEG quality 50/75/90/95). Per transform:
- Honest derivations: classes L0 to L4 of step 2 (exact, other resampler, quality off by 1 to 5, 4:4:4, OpenCV).
- Class 1 MODIFY: 4 local edits (noise, brightness, blur, copy-move), area drawn from 0.1% to 5%, re-encoded at the declared quality.
- Class 8 SPLICE: 2 cases, a square region (areas 1% and 5%) pasted from a different source image, re-encoded.
Per source and seed, as items submitted with no declared parent:
- Honest: the original itself. Class 3 OMIT PARENT: one honest derivative submitted as an original.
- Class 7 RE-ENCODED DUPLICATE: the original re-encoded as JPEG (quality 50, 70 or 90) submitted as an original.
Log-level classes, 40 stations each, built with the real Station code:
- Class 2 REPLACE (stored file swapped after logging). Class 4 REORDER (two log lines swapped).
- Class 5 FORK (log changed and fully re-signed): 20 with a head witnessed beforehand, 20 never witnessed.
- Class 6 BACKDATE (entry claims an earlier time): 20 made after an anchor, 20 before any anchor.
- Class 9 FORGED EXIF DATES: 40 honest parent/child pairs, EXIF dates swapped so the child looks older.

## Rungs
- R1 signed-only: signatures, hash chain, signed head, and stored-file hash against the signed hash. No content analysis.
- R2 content-only: no log. Derivation claims: blind noise-inconsistency score on the child (D2). Submitted items: nearest pHash distance to the other items.
- R3 content + declared parent, no parameters: the parent is aligned to the child by the better of (a) resize to the child's size,
  (b) crop located by template matching; score = largest 8x8 block mean of the absolute difference. A simple stand-in for a
  content-provenance baseline; not the Moreira et al. method.
- R4a content + parent + parameters, shipped rule (D0). R4b the same with the calibrated test (D3). Submitted items: as R2.
- R5 full system: R4b plus witnessed heads / fork proofs and time windows.
- Side rung: EXIF voting (the older EXIF date is taken to be the parent), evaluated on class 9 only.

## Metrics fixed now
- Derivation claims (honest vs MODIFY and SPLICE) and submitted items (honest vs OMIT PARENT and RE-ENCODED DUPLICATE):
  TPR on TEST at the DEV 1% threshold, per class and pooled, synthetic and photos separately; realised TEST FPR with its bound;
  mean over 3 seeds; cluster bootstrap over sources, 500 resamples, 95% interval for the H3 difference.
- Log-level classes: detected / not detected per rung. These are checks of mechanisms that work by construction when their
  precondition holds (a witness, an anchor); they are reported as validation, not as measured detection rates.

## H3 decision rule
"Combination" = R4b. H3 is supported in a domain if, on derivation claims pooled over MODIFY and SPLICE,
TPR(R4b) - max(TPR(R1), TPR(R2)) >= 0.05 and the 95% bootstrap interval of that difference excludes zero, and the realised
FPR bound of R4b is at most 3%. It is reported per domain; "supported overall" needs both domains. R3 and R4a are reported
beside it; if R3 or R4a is within 5 points of R4b, that is stated as "parameters / calibration add little here".
Nothing is tuned after the TEST numbers are seen.
