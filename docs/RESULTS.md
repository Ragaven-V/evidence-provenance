# Results so far (2026-11-03). Every number is from a script in experiments/; all are preregistered unless noted.

## Step 1: reproducibility spike (experiments/repro_spike.py)
Declared resize (4 resamplers), crop and JPEG (q 50/75/90/95) re-applied in different environments.
- Linux, Pillow 12.3.0 vs 11.0.0 (libjpeg 6.2), 6 synthetic scenes: 150/150 pixel-identical.
- Windows 11 (Pillow 12.1.1, libjpeg 8.0) vs Linux (Pillow 12.3.0, libjpeg 6.2): synthetic 500/500 and 20 real phone photos 500/500 pixel-identical (max difference 0).
- Not covered: other encoders or editors, other operating systems (Kali run pending), other Pillow major versions.
- Side finding (nearby): JPEG quality off by 1-2 changes at most 0.004% of pixels at the shipped threshold, so the shipped rule cannot see a false encoder declaration.

## Step 2: calibrated per-block test D3 vs baselines (docs/PREREGISTRATION_STEP2.md, Amendment 1)
TPR at 1% FPR, test set, 5 seeds, synthetic scenes: D0 shipped threshold 0.10; D1 exact reproduction 0.00; D2 blind noise 0.05; D3 0.78.
D3 - D0 = +0.68, 95% CI [+0.67, +0.70]. Verdict GO (margin 0.05 fixed in advance).
- Strong on noise patch 1.00, copy-move 0.99, brightness 0.97; weak on blur 0.15.
- By area: 0.72 (0.1%) to 0.88 (5%).
- The gap depends on the honest-copy mix. If every honest copy comes from the declared pipeline, D1 and D3 both reach 1.00. D3 wins when honest copies may come from other pipelines or settings.
- Dev tuning looked too good (0.99) because the ensemble overlaps the dev honest variants; test numbers are the ones to use.

## Step 3: white-box attacker (docs/PREREGISTRATION_STEP3.md)
Attacker knows detector, constants and the 1%-FPR threshold; binary-searches the strongest edit that stays undetected.
Median undetected amplitude (grey levels, cap 60): D0 and D1 60 everywhere (no limit); D3 about 6-9 for brightness and 14-23 for texture at 0.5-2% area; 11-58 at 0.1%.
Preregistered rule (D3 <= half of D0 at 0.5% and 2%) met, but D0 saturates, so the informative result is D3's own bound: small, subtle edits can still be hidden.

## Step 4: 20 real phone photos (docs/PREREGISTRATION_STEP4.md)
Same procedure, constants frozen, all photos test. D0 0.18, D1 0.00, D2 0.01, D3 0.76; D3 - D0 = +0.58, CI [+0.52, +0.62]. GO.
Foreign-tool (OpenCV) honest copies above threshold: D3 2.8% (0.7% on synthetic).

## Step 5: idea 1, encoder-conditioned ensemble D3b (docs/PREREGISTRATION_STEP5.md) — REJECTED
Synthetic TPR 0.749 vs D3 0.778 (difference -0.028, CI [-0.042, -0.008]): failed the rule. White-box attacker hides 2-3x more under D3b in all 12 cells. Real photos: 0.770 vs 0.743 (not decisive by the rule). D3 kept.

## Step 6: idea 2, blur-aware statistic, fused D5 (docs/PREREGISTRATION_STEP6.md) — ADOPTED
D5 = max(D3/t3, D4/t4), D4 = loss of block high-frequency energy against the ensemble; constants fixed in advance, t3 and t4 from dev honest copies.
Synthetic: pooled TPR D3 0.778 -> D5 0.808; blur 0.15 -> 0.28 (D5 - D3 = +0.130, CI [+0.100, +0.153]).
20 real photos: pooled 0.761 -> 0.792; blur 0.13 -> 0.26 (+0.131, CI [+0.100, +0.162]). All three preregistered conditions met.
Caveats: blur is still mostly missed; D4 alone catches 0.47 of blurs on photos but only 0.21 pooled (fusion dilutes it); D4 raises false alarms on honest quality-shifted copies (3.3% on photos) that fusion mostly absorbs; the white-box attacker has not yet been run against D5.

## Step 7: white-box attacker against D5 (docs/PREREGISTRATION_STEP7.md)
Both preregistered rules met. Brightness and texture: D5 lets the attacker hide about 10 to 15% more than D3 in all 12 cells (for example brightness 0.5% random: 6.8 -> 8.0 grey levels), so the cost of the fusion is small but real.
Blur (sigma = amplitude/20, cap 60 = sigma 3): at 0.1% and 0.5% areas, and in the least-detailed region at 2%, the attacker hides the full range under BOTH D3 and D5. Only one cell improved (2% random: 55.8 -> 34.5). Rule (2) is met mostly through ties at the cap, so blur retouching is still essentially undetectable by a white-box attacker.

## Idea 1 side result
Quality read from the JPEG's own tables matched the declared quality in 100% of the cases where it should (synthetic and photos). Added to the verifier as ENCODER_DECLARATION_MISMATCH (6 tests; 45 pass in total).

## Limits (say them first at review)
Edits are synthetic; no hand-made edits yet. Photos are one phone, resized to 640x480 (camera JPEG artefacts mostly gone). Only Pillow-family reproduction
was tested across systems. Blur retouching is largely missed. Attacker is a one-parameter search, not a full optimiser. The prior-art check is thin
(docs/PRIOR_ART_STEP2.md): do not write "novel" or "first".

## Review summary (5 lines)
1. Signed log + declared transform checks lineage claims; reproduction of declared pipelines held across Windows and Linux.
2. A calibrated per-block test against an ensemble of plausible pipelines beat the threshold rule 0.78 vs 0.10 TPR at 1% FPR (synthetic) and 0.76 vs 0.18 (real photos).
3. A white-box attacker can still hide small edits (about 6-23 grey levels); blur retouching is mostly missed.
4. Not yet done: hand-made edits, other editors, sync/fork proofs/time windows, full benchmark and ablation.
5. To our knowledge no prior work normalises the residual by a pipeline ensemble; closest are blind JPEG-compatibility detectors and cryptographic edit proofs.

## Step 8: balancing D3 and D4 on new photos (2026-11-11)
Rule and grid: docs/PREREGISTRATION_STEP8.md (+ Amendment 1). Data: 40 new photos, one phone, 20 DEV / 20 TEST, seeds 200 to 205.
Output: experiments/step8_photos_report.txt. Thresholds from DEV honest copies only.

| detector | honest FPR on TEST (CP 95% upper) | pooled TPR | blur TPR | non-blur types |
|---|---|---|---|---|
| D3 | 1.66% (2.30%) | 0.703 | 0.173 | within 0.1 pt of the others |
| D5-photo (D3 or D4 at 99th) | 2.87% (3.66%) | 0.835 | 0.691 | same |
| Candidate Q=99.8 | 1.94% (2.62%) | 0.815 | 0.617 | same |
| Candidate Q=99.5 / 99.9 | 2.64% / 1.94% | 0.827 / 0.814 | 0.662 / 0.610 | same |

Verdict by the preregistered rule: **NO AMENDMENT.**
- Rule 1 failed as written: non-blur TPR is within 0.1 point of D3, but pooled TPR moves by 11 or more points because blur is gained. The rule's wording ("within 2 points", two-sided) did not anticipate a gain; this is a drafting flaw, reported and not repaired afterwards.
- Rule 4 failed for every detector, D3 alone included (upper bound 2.30% against 1.2%): thresholds set on 20 DEV photos did not transfer to 20 TEST photos. Exploratory split by class: nearly all false alarms are L1 (other resampling filter), 13.2% of L1 copies on TEST; L0, L3 are 0%, L4 0.8%.
- Rule 3 passed (blur gain kept: 0.44 of D5-photo's 0.52 for Q=99.8, about 85%), far better than the 34% seen on the first photos.
- Rule 2 (white-box attacker) and the joint attack were not run: the decision was already "no amendment" from rules 1 and 4. `experiments/step8_attack.py` is written and ready.
Lessons: (1) with 20 photos per half, a 1% threshold is not stable; the photo-to-photo spread is larger than the 0.2% versus 1% differences we are trying to resolve; (2) D3 itself has a false-alarm problem on other-resampler copies in real photos; (3) one device only.
Fallback per the preregistration: keep D5 with its disclosed 10 to 17% hiding cost, or report D4 as a separate advisory "possible smoothing" verdict.

### Decision after step 8 (2026-11-11, agreed with the student)
D3 remains the deciding pixel test. D4 is kept as an advisory "possible smoothing" note that never changes a verdict.
D5 as a deciding rule is retired; its numbers stay in this file as reported results. Pixel-detector tuning is stopped.

## Sync step 1: witnessed heads and fork proofs (2026-11-11)
`evidence_provenance/sync.py`, 9 tests in `tests/test_sync.py` (54 tests in total pass).
- A station stores signed heads it has seen from another station (`WitnessStore`).
- Same size, different root: EQUIVOCATION, proven by the two signed heads alone.
- Larger log whose first entries differ from the witnessed head: REWRITE, proven by old head + new head + the entries.
- `verify_fork_proof` lets a third party check a proof with only the author's public key; tests show a proof cannot be
  forged against an honest station (honest growth, same head twice, head signed by another key, altered entries).
What this covers: the insider who re-signs a changed history with a valid key, which signatures alone cannot catch (H1).
Limits: a head nobody witnessed can still be rewritten; a colluding witness defeats it; rollback to a smaller head is
reported but not provable from heads alone; no time windows, no network transport (files are exchanged by hand), no CLI yet.
These are functional tests, not an evaluation; no detection-rate claim is made. The ideas are known
(Certificate Transparency gossip, fork consistency, timeline entanglement) and are credited in the module.

### Sync step 2: command line and demo (2026-11-11)
Commands `witness`, `audit-peer` (exit 0 consistent, 2 problem, 3 fork proven) and `check-proof`; demo part 3.
In the demo an insider changes entry 0 and re-signs the whole log with the real key: the verifier alone reports
LOG INTEGRITY OK, and the second station's audit reports FORK_EQUIVOCATION with a proof that checks with the public key alone.
55 tests pass. Still a functional demonstration, not a measured result.

## Step 9: first test on hand-made edits (2026-11-13)
Rule: docs/PREREGISTRATION_STEP9.md (written before any detector was run). Data: 11 photos edited by hand in a phone
gallery editor, 5 photos saved with no change, 16 originals; 12 declared resize transforms per photo.
Output: experiments/step9_report.txt, step9_scores.csv. Thresholds frozen from earlier steps.

| | D0 (shipped rule) | D3 | D4 (advisory only) |
|---|---|---|---|
| Edited photos detected (flagged in >= 7 of 12 transforms) | 7 of 11 | 7 of 11 | 6 of 11 |
| Edited copies flagged | 61% | 65% | 61% |
| Saved-without-change photos flagged | 0 of 5 (0 of 60 copies) | 0 of 5 (0 of 60) | 0 of 5 |
| Exact copies flagged | 0 of 192 | 0 of 192 | 0 of 192 |

Preregistered statement: D3 needed 8 of 11 edited photos and at most 1 of 5 saved photos. It got 7 and 0: **NOT SUPPORTED.**
- Caught by both: three paint edits, the background replacement, the bike erase, one pipe erase (6 photos).
- D3 only: the tap erase (about 0.1% of the image), 10 of 12 transforms. D0 only: the large background blur, 8 of 12.
- Missed by both: the thin steel-pipe erase (0 of 12) and the small white-object erase (D3 4 of 12, D0 0 of 12).
- Both blur edits were missed by D3 (0 of 12 each) and flagged by the advisory D4 in 12 of 12. D4 does not count as a detection under the rule.
- When D3 flagged, its highest-scoring block was on the edited area in every case (86 of 86 flagged copies).
- No false alarm on any honest copy, including real re-saves by the gallery editor (small set: 5 photos).
Reading: on these hand-made edits D3 is not better than the shipped rule (7 against 7). The large D3 advantage in steps 2 and 4
came from honest copies made by varied tools, which this test does not contain. Clean erases of thin or small objects
are missed by both pixel tests after a 2x downscale. Limits: 11 edits, one editor, one phone, one person; overlap with
step 8 photos; a different parent size (480x640, no centre crop) from the one the threshold was set on.

## Step 10: honest copies made by real tools (2026-11-13)
Rule: docs/PREREGISTRATION_STEP10.md (written before any detector was run). Data: 10 originals, 10 honest 25% resizes
(4 Paint, 3 Windows Photos, 3 Photopea), one tool per photo. Output: experiments/step10_report.txt, step10_scores.csv.
JPEG quality read from the files: Paint 94, Photos 80, Photopea 90 (the last two match the notes).

| Copies (10 each) | D0 shipped rule | D3 | exact reproduction (D1) |
|---|---|---|---|
| Honest tool copy flagged | 0 | 0 | would flag all: 44% to 86% of pixels differ |
| Tool copy re-encoded, no edit, flagged | 0 | 0 | same |
| Tool copy with a 1% brightness patch (+/-25) flagged | 0 | 10 | not meaningful |

Preregistered statements:
- D3 tolerates real-tool honest copies (at most 1 of 10 flagged): 0 flagged, **YES**. Highest honest score 2.50 against the bar 4.74.
- D3 better than the shipped rule on honest copies (D0 flags at least 2 more): 0 against 0, **NO**. The shipped rule also accepts all of them.
- D3's tolerance is not blindness (at least 8 of 10 edited copies flagged): 10 of 10, **YES**. Lowest edited score 11.67.
Reading: (1) Real tools do not reproduce the Pillow prediction pixel for pixel, so the exact-match check cannot be used on
copies from Paint, Photos or Photopea; the step 1 reproducibility result holds for Pillow-family tools only. (2) The false-alarm
weakness of D3 seen in step 8 (other-resampler copies) did not appear with these three tools. (3) The shipped rule misses the
edit by construction: it only counts pixels that differ by more than 40, and the patch is 25. That edit size was fixed in
advance (it is the step 2 brightness edit), but it is a synthetic edit, and step 9 showed D0 and D3 tie on hand-made edits.
Limits: 10 copies, 3 tools, one resize ratio, one phone; the edit is synthetic; the threshold was set at a different image scale;
the planned 30 copies (3 tools per photo) were not delivered, so the tools are not compared on the same photos.

## Time windows (2026-11-13)
`evidence_provenance/timewin.py`, new entry type ANCHOR, `Station.anchor`, 6 tests in `tests/test_timewin.py` (61 tests in total pass).
- Not before: an ANCHOR entry embeds another station's signed head; every entry from the anchor onwards was made after that head's time.
- Not after: a witness signs a receipt "I saw this head at time t"; every entry that head covers existed by t.
- Findings: CLAIMED_TIME_TOO_EARLY (backdating), CLAIMED_TIME_TOO_LATE, CLAIMED_TIME_NOT_MONOTONIC, WINDOW_INCONSISTENT,
  and ignored or mismatched receipts and anchors (unknown key, bad signature, different history).
The tests show a backdated entry that passes every signature check and is caught by the anchor.
Limits: bounds depend on the peer's and the witness's clocks and honesty; collusion with them defeats the check; entries before
the first anchor have no lower bound and entries after the last receipt have no upper bound; no command-line command or demo
scene yet; functional tests only, no measured rate. Known ideas (timeline entanglement, linked timestamping, RFC 3161), credited in the module.

## Step 11: benchmark and ablation ladder (2026-11-13)
Rule: docs/PREREGISTRATION_STEP11.md (written before the run). Scripts: experiments/step11_benchmark.py, step11_integrity.py.
Outputs: step11_report.txt, step11_integrity_report.txt, step11_claims.csv, step11_items.csv.
Sources: 150 synthetic scenes x 3 seeds and the 60 own photos x 3 seeds (not the 1,000 public images of the plan).
Thresholds: 99th percentile of each rung's score on DEV honest cases of the same domain; nothing tuned on TEST.

### Derivation claims: detection rate on TEST at the DEV 1% threshold
| Rung | Synthetic: FPR (upper) | pooled | Photos: FPR (upper) | pooled |
|---|---|---|---|---|
| R1 signed-only | 0% | 0.000 | 0% | 0.000 |
| R2 content-only (blind) | 1.36% (1.91%) | 0.035 | 0.92% (1.74%) | 0.005 |
| R3 content + declared parent, no parameters | 1.03% (1.52%) | 0.662 | 2.35% (3.51%) | 0.664 |
| R4a + parameters, shipped rule | 0.70% (1.12%) | 0.254 | 2.66% (3.87%) | 0.192 |
| R4b + parameters, calibrated test D3 | 0.83% (1.27%) | 0.844 | 0.72% (1.47%) | 0.801 |

Per class for R4b (synthetic / photos): noise 1.00 / 0.995, brightness 0.957 / 0.750, blur 0.117 / 0.134, copy-move 0.991 / 0.926, splice 1.00 / 1.00.
TEST sizes: synthetic 2,419 honest and 3,240 attack claims; photos 978 honest and 1,296 attack claims.

**H3: SUPPORTED in both domains by the preregistered rule.** R4b minus the better of R1 and R2: +0.809 (95% CI +0.799 to +0.819)
synthetic, +0.796 (+0.779 to +0.810) photos; R4b false-positive bound 1.27% and 1.47% (limit 3%).
What must be said with it:
- The "content-only" rung is a weak blind test, so this margin is easy to reach. The harder comparison is R3, which uses the
  declared parent but no parameters: R4b is ahead of it by +0.182 (synthetic) and +0.137 (photos). Parameters plus calibration add
  roughly 14 to 18 points, not 80. R3 is a simple stand-in, not the published content-provenance method.
- The shipped rule (R4a) is far below R3 and R4b on this benchmark (0.25 and 0.19), because honest copies here come from varied tools
  and its fixed 40-level criterion must be set high. Step 9 (hand-made edits) showed R4a and R4b tied, so the gap depends on the test.
- Blur stays almost undetected by every rung (0.12 to 0.13 for R4b).
- R3 and R4a exceed the 1% target on photos (upper bounds 3.5% and 3.9%): 24 DEV photos are too few for a stable threshold.

### Submitted items (no declared parent)
| | Synthetic | Photos |
|---|---|---|
| Re-encoded duplicate detected | 1.000 (n=270) | 1.000 (n=108) |
| Derivative submitted as an original (omit parent) | 0.493 | 0.574 (shipped rule 0.519) |
| Honest originals flagged, shipped rule (distance <= 10) | 0 of 270 | 0 of 108 |
| Honest originals flagged, DEV 1% threshold | 0 of 270 | 12 of 108 |
Omitted parents are caught only about half the time: the perceptual hash does not match a crop to its source. On photos the DEV
threshold (distance < 20) is too loose and flags 12 honest originals; the shipped threshold of 10 flags none. The DEV-tuned value is
reported as a failure of tuning on 24 photos, and the shipped value is kept.

### Log-level classes (validation of mechanisms, not measured rates)
| Class | R1 signed-only | R4 | R5 full system |
|---|---|---|---|
| Honest stations (control) | 0/40 | 0/40 | 0/40 |
| Replace a stored file | 40/40 | 40/40 | 40/40 |
| Reorder log entries | 40/40 | 40/40 | 40/40 |
| Fork, head witnessed before | 0/20 | 0/20 | 20/20 |
| Fork, never witnessed | 0/20 | 0/20 | 0/20 |
| Backdate, after an anchor | 0/20 | 0/20 | 20/20 |
| Backdate, no anchor | 0/20 | 0/20 | 0/20 |
Forged EXIF dates: an EXIF-voting baseline picks the right parent in 40/40 honest pairs and 0/40 forged pairs; the system ignores
EXIF and its verdicts are correct in 40/40 both ways. These outcomes follow from the design; the 0/20 rows are the stated limits.

### Limits of step 11
Synthetic scenes and 60 photos from one phone, many of them used in earlier steps; edits and splices are synthetic; honest copies come
from Pillow and OpenCV only; R2 and R3 are simple baselines written for this project; one author per log, one parent per derivation;
no adaptive attacker in this step (see steps 3 and 7); no overhead measurement.

## Step 12: adaptive attacker on the benchmark, more honest tools, overhead (2026-11-13)
Rule: docs/PREREGISTRATION_STEP12.md (written before the runs). Step 11 DEV thresholds, unchanged.
Outputs: experiments/step12_attack_report.txt, step12_tools_report.txt, step12_overhead_report.txt (+ CSVs).

### A. White-box attacker (240 attacks per cell synthetic, 216 photos; cap 120)
Median largest undetected amplitude in grey levels (lower is better for the defender), range over the 6 cells of each kind:
| | R3 (no parameters) | R4a (shipped rule) | R4b (D3) |
|---|---|---|---|
| Synthetic, brightness | 34 to 66 | 52 to 120 (cap) | 6 to 27 |
| Synthetic, texture | 83 to 120 | 120 (cap) | 16 to 61 |
| Photos, brightness | 32 to 50 | 120 (cap) | 13 to 55 |
| Photos, texture | 71 to 118 | 120 (cap) | 31 to 117 |
Statement "R4b leaves the attacker the least room" (lowest in at least 10 of 12 brightness/texture cells): synthetic 12 of 12, **YES**;
photos 10 of 12, **YES** (in the two smallest "hide" cells, 0.1% area, R3 is slightly lower: 46.9 vs 54.8 and 113.9 vs 116.7).
Against this attacker the shipped rule hides almost everything up to the cap. On photos the attacker has two to four times more room
against R4b than on synthetic scenes (photo threshold 5.0 against 3.0). A 0.1% patch placed where tools disagree can be changed by
about 55 grey levels (brightness) or up to the cap (texture) without detection on photos.
Blur: every rung leaves the attacker at the cap in 5 of 6 cells; only R4b at 2% random placement bounds it (sigma 3.2 synthetic, 4.2 photos).

### B. Honest copies from four more tools (step 11 TEST sources, seed 300)
Flagged honest copies, with Clopper-Pearson 95% upper bounds:
| Tool | Synthetic R4b | Synthetic R3 | Synthetic R4a | Photos, all rungs |
|---|---|---|---|---|
| ImageMagick 6.9 | 0/180 (2.0%) | 2/180 | 2/180 | 0/72 (5.0%) |
| ffmpeg 6.1 | 4/180 (5.6%) | 0/180 | 4/180 | 0/72 (5.0%) |
| libvips 8.18 | 0/180 (2.0%) | 2/180 | 2/180 | 0/72 (5.0%) |
| scikit-image | 0/180 (2.0%) | 4/180 | 0/180 | 0/72 (5.0%) |
Statement "R4b tolerates tool X" (upper bound at most 3%): synthetic: ImageMagick YES, libvips YES, scikit-image YES, **ffmpeg NO**
(all 4 false alarms are resizes; ffmpeg uses its own scaler and JPEG encoder and its quality 82/91 is not one the ensemble was built for).
Photos: no copy from any tool was flagged, but with 72 copies per tool the bound cannot go below 5.0%, so the statement is **not shown**
for any tool on photos. That is a sample-size flaw in the rule as written; it is reported and not repaired.
Exact reproduction fails for these tools too: typically 50% to 95% of pixels differ from the Pillow prediction.

### C. Overhead (this container: 2 cores, Python 3.13, Pillow 12.3; medians)
| Operation | 1,000 entries | 10,000 entries |
|---|---|---|
| Verify all signatures and the hash chain | 138 ms | 1.36 s |
| Verify the signed head (rebuild Merkle root) | 9 ms | 88 ms |
| Build / verify an inclusion proof | 0.7 ms / 0.005 ms (10 hashes) | 7.1 ms / 0.007 ms (14 hashes) |
| Build / verify a consistency proof | 0.7 ms / 0.010 ms | 7.1 ms / 0.008 ms |
| Audit against a witnessed head (full log) | 15 ms | 139 ms |
| Time windows with one receipt | 10 ms | 86 ms |
Sign and append one entry: 0.05 ms in memory (the Station also rewrites the head, which costs one root rebuild per append).
Verify an equivocation fork proof: 0.23 ms. Per derivation claim at 640x480: R4a 5 ms, R3 18 ms, R4b 132 ms (78 ms to build the
ensemble, 53 ms to score). The calibrated test is about 25 times slower than the shipped rule; verification scales linearly with log size.
Unoptimised Python on a shared machine; no comparison with other systems was made.

### Time-window command line and demo (2026-11-13)
Commands `anchor`, `receipt` and `time-check` (exit 0 consistent, 4 a claimed time is outside its window); demo part 4 shows an
entry that claims a time before an anchored peer head: the verifier alone reports LOG INTEGRITY OK, the time check reports
CLAIMED_TIME_TOO_EARLY. 62 tests pass. A functional demonstration, not a measured result.

## Calibrated test in the verifier; custody transfer and revocation (2026-11-13)
- `evidence_provenance/calibrated.py`: the D3 test and the advisory D4 statistic, ported from the experiment scripts. A test checks
  that the packaged score equals the experiment score. Opt-in: `verify BUNDLE --calibrated [--t3 X]`. Default threshold 5.0 is the
  step 11 photo development value; it depends on the image domain. The simple rule remains the default, because the calibrated test did
  not beat it on hand-made edits (step 9) and flags some honest ffmpeg copies (step 12).
- `evidence_provenance/custody.py`: TRANSFER and RECEIVE entries with a cross-log check (unacknowledged, invented or mismatched
  hand-overs, use after transfer), a KEY_REVOKE entry, and registry-signed revocations. A test shows entries signed after a revocation
  pass every signature check and are flagged by the revocation check.
- 74 tests pass. Functional tests only; no measured rates. Limits: no key rotation, no CLI for custody, revocation protects only
  entries that a witness can pin down as older than the cut.

## Step 13: feasibility of a log-seeded calibration probe (2026-11-15)
Rule: docs/PREREGISTRATION_STEP13.md with Amendment 1 (rule written before any data; internals adjusted on six DEV sources and frozen
before any TEST image was generated). Script: experiments/step13_probe.py. Output: step13_report.txt, step13_dev.csv, step13_test.csv.
Prior art: docs/PRIOR_ART_STEP13.md addendum (measuring a resizer with test images exists; a probe inside a signed record was not found).

Technique (DP): with each derivation the station passes a seeded probe image through the same tool and settings and logs the output.
The verifier fits the tool's resampling weights, luma gains and quantiser rounding from the probe, predicts the child's luma DCT
coefficients from the parent and checks that each prediction falls inside the child's quantisation bin.

Scope: resize 640x480 -> 320x240, JPEG output, luma only. Tools: Pillow, OpenCV, ImageMagick, ffmpeg, libvips, scikit-image.
TEST: 60 synthetic scenes and 36 photos; thresholds from DEV honest copies (30 scenes, 24 photos).

| | Synthetic DP | Synthetic D3 | Photos DP | Photos D3 |
|---|---|---|---|---|
| Honest copies flagged (CP 95% upper) | 6/540 = 1.11% (2.40%) | 2/540 = 0.37% (1.33%) | 3/324 = 0.93% (2.68%) | 6/324 = 1.85% (3.99%) |
| Pooled detection, main set | 0.852 | 0.795 | 0.931 | 0.729 |
| Noise / brightness 25 / copy-move | 1.00 / 0.99 / 0.98 | 1.00 / 0.98 / 1.00 | 1.00 / 1.00 / 0.99 | 1.00 / 0.83 / 0.97 |
| Blur sigma 2 (main set) | 0.44 | 0.20 | 0.74 | 0.12 |
| Ladder, brightness 2 / 4 / 8 / 16 on 1% | 0.23 / 0.39 / 0.78 / 0.99 | 0.01 / 0.12 / 0.92 / 1.00 | 0.22 / 0.40 / 0.75 / 1.00 | 0.03 / 0.05 / 0.30 / 0.71 |
| Ladder, blur sigma 1 / 2 / 3 on 2% | 0.41 / 0.62 / 0.66 | 0.00 / 0.24 / 0.57 | 0.66 / 0.88 / 0.86 | 0.03 / 0.25 / 0.50 |

Preregistered statement: **DP is PROMISING in both domains.**
- Rule 1 (honest upper bound at most 3%): 2.40% synthetic, 2.68% photos: ok.
- Rule 2 (DP minus D3 at least 0.05, interval excludes zero): +0.057 [+0.044, +0.071] synthetic; +0.201 [+0.170, +0.231] photos: ok.
What must be said with it:
- On synthetic scenes the margin is only just above the bar (0.057 against 0.05), and D3 is better than DP for a brightness change of 8 (0.92 against 0.78).
- All of DP's false alarms are on OpenCV and ImageMagick two-step copies (synthetic: 3 and 3; photos: 2 and 1). DP flags more honest synthetic copies than D3 (6 against 2).
- The largest gains are on blur (photos 0.74 against 0.12) and on small brightness changes on photos.
- This is a feasibility test, not a result about real forgeries: one resize ratio (2:1, a single resampling phase), luma only, synthetic edits,
  no adaptive attacker, one phone, photos reused from earlier steps, 24 DEV photos for the threshold.
- The insider produces the probe output. The probe commits the record to one global linear pipeline, so a local edit cannot be
  explained by it, but a whole-image change (overall blur, gain, offset) can be absorbed by the fit. That case was not tested.
- DP is not in the verifier. It needs the jpeglib package and one extra file per derivation.
- Side finding: libvips returns a cached image when a file name is reused. Step 12 is not affected (a path never changed content there).
Not yet done for DP: other ratios and crops, chroma, an adaptive attacker, hand-made edits, real GUI tools, a fuller prior-art search.

## Step 14: attacking the calibration probe (2026-11-15)
Rule: docs/PREREGISTRATION_STEP14.md (written before any attack). DP settings and both thresholds are those of step 13.
Outputs: experiments/step14_attack_report.txt, step14_global_report.txt, step14_evaded.csv, step14_global.csv.

### Part A: white-box attacker (30 synthetic and 36 photo TEST cases per cell; cap 120)
Median largest undetected amplitude in grey levels (lower is better for the defender).
| Edit, area | Synthetic DP | Synthetic D3 | Photos DP | Photos D3 |
|---|---|---|---|---|
| Brightness 0.1% / 0.5% / 2% | 8.4 / 5.6 / 5.6 | 27.7 / 8.9 / 4.7 | 8.4 / 4.7 / 3.8 | 41.2 / 19.7 / 13.1 |
| Texture 0.1% / 0.5% / 2% | 45.9 / 30.5 / 26.7 | 71.7 / 20.6 / 12.2 | 40.8 / 29.5 / 25.3 | 89.1 / 45.5 / 27.7 |
| Blur, all areas | at the cap | at the cap | at the cap | at the cap |
Statement "DP leaves the attacker less room than D3" (lower or equal in at least 7 of 9 cells): synthetic 6 of 9, **NO**;
photos 9 of 9, YES. **Overall: NOT SUPPORTED.**
- On synthetic scenes D3 is better for texture on 0.5% and 2% and for brightness on 2%.
- On photos DP is better in every brightness and texture cell, by a factor of about 3 to 5 for brightness.
- Blur is hidden up to the cap by both detectors in every cell: the attacker blurs the flattest region, where a blur changes almost
  nothing and no pixel test can see it. The blur gain of step 13 holds for randomly placed blur only.
- DP's room depends on JPEG quality, because its tolerance is counted in quantisation steps. Brightness, median over areas:
  quality 50: about 12 to 13 grey levels; 75: 5.6; 90: 1.9; 95: 0.9 to 3.3. Texture on 2%: about 61 to 65 at quality 50, 4 to 10 at 90 to 95.
  D3 is less sensitive to quality. At quality 50 DP is no better than D3 on synthetic scenes.
- Why: the threshold 0.74 allows one coefficient of a block to leave its bin by about 6 steps, or every coefficient by about one step.
  With a DC step of 16 that is about 13 grey levels of brightness; with a DC step of 3, about 2. The measured values match.
  An attacker who edits quantised coefficients directly has exactly this room; that attacker was not run.
- The honest copy was already flagged in 2 of 36 photo cases for DP and 1 of 36 for D3.

### Part B: whole-image edits absorbed by the probe (240 cases per operation)
| Operation on evidence and probe | Flagged by DP | Fit outside the honest range | Caught by either |
|---|---|---|---|
| Blur sigma 0.7 | 0.12 | 1.00 (kernel response 0.51; honest 0.69 to 1.03) | 1.00 |
| Blur sigma 1.5 | 0.08 | 1.00 (kernel response 0.02) | 1.00 |
| Brightness +8 | 0.92 | 1.00 (offset +7.75; honest -0.51 to +0.14) | 1.00 |
| Contrast x1.08 | 0.00 | 1.00 (gain 1.083; honest 0.996 to 1.025) | 1.00 |
| Gamma 0.9 (control, not linear) | 0.98 | 1.00 | 1.00 |
Honest TEST fits outside the honest DEV range: 6 of 240 = 2.5%, Clopper-Pearson upper bound 5.4%.
Statement "absorbed whole-image edits are exposed" needed all four linear operations caught in at least 90% of cases (met: 100%) and
the honest bound at most 5% (not met: 5.4%). **By the rule as written: NO.**
- As predicted, DP alone does not see a blur or contrast change that the insider also applies to the probe (0.00 to 0.12).
  The measured kernel response, gain and offset expose all of them.
- The six honest fits called implausible are each just outside the smallest or largest DEV value (for example kernel response 0.6875
  against a lower end of 0.6885). A plain min-max range has no margin; that is a flaw in how the check was specified. Not repaired here.
- If the insider leaves the probe honest, DP flags the whole-image edits in 72% to 100% of cases; the misses are quality 50.

### Reading of steps 13 and 14 together
DP detects more than D3 at a fixed false-alarm rate on copies from real tools (step 13) and leaves a knowing attacker clearly less
room on photos, but not on synthetic scenes and not at low JPEG quality. Its tolerance is one to a few quantisation steps, so its value
grows with JPEG quality. Limits unchanged: 2:1 resize, luma, synthetic edits, one phone, and a prior-art search at snippet level.
Ratings after this step (asked by the student): novelty 4 (unchanged), strength of results 5.5 -> 5.

## Step 15: calibration probe, version 2, on fresh synthetic scenes (2026-11-16)
Rules: `docs/PREREGISTRATION_STEP15.md` (with Amendment 1, written before any TEST scene existed). Code: `experiments/step15_probe_v2.py`,
`experiments/step15_final.py`. Frozen values: `experiments/step15_frozen.json`. Reports: `experiments/step15_report.txt`,
`experiments/step15_attack_report.txt`.

What changed against version 1 (DP): bins that tile the axis with one estimated rounding point, and the distance outside a bin divided by
the model's own error for that frequency (measured on the probe) plus a small term for block activity. Statistic `L2e05`.
Data: new synthetic scenes, seed 500. DEV 0..59 (choices and thresholds), TEST 60..149 (scored once). Six tools. No photos in TEST.

### Part A: detection at thresholds fixed on DEV (TEST: 810 honest copies, 2160 edited copies)
| Detector | Honest flagged (95% upper bound) | Pooled detection | Noise | Brightness | Blur | Copy-move |
|---|---|---|---|---|---|---|
| DP2 (probe v2) | 3/810 = 0.37% (1.08%) | 0.857 | 1.000 | 1.000 | 0.444 | 0.985 |
| DP (probe v1) | 5/810 = 0.62% (1.43%) | 0.832 | 0.996 | 0.989 | 0.376 | 0.967 |
| D3 (no probe) | 4/810 = 0.49% (1.26%) | 0.778 | 1.000 | 0.981 | 0.135 | 0.994 |

Rule 1 (DP2 honest upper bound at most 3%): 1.08%, met. Rule 2 (DP2 minus D3 at least 0.05, interval excludes 0): +0.080,
95% interval +0.070 to +0.090, met. **Part A: supported.**

Small-change ladders (540 copies per level):
| Change | Level | DP2 | DP | D3 |
|---|---|---|---|---|
| Brightness on 1% (grey levels) | 1 / 2 / 4 / 8 | 0.09 / 0.49 / 0.70 / 0.96 | 0.01 / 0.23 / 0.39 / 0.75 | 0.01 / 0.01 / 0.09 / 0.87 |
| Texture noise on 2% (amplitude) | 3 / 6 / 12 / 24 | 0.01 / 0.34 / 0.64 / 0.78 | 0.01 / 0.22 / 0.38 / 0.44 | 0.01 / 0.06 / 0.51 / 0.90 |
| Blur on 2% (sigma) | 1 / 2 | 0.59 / 0.70 | 0.41 / 0.59 | 0.01 / 0.21 |

### Part B: attacker who knows the detector (40 TEST scenes per cell, largest change that stays undetected, median)
| Edit | Area | DP2 | D3 |
|---|---|---|---|
| Brightness | 0.1% / 0.5% / 2% | 3.3 / 1.9 / 1.9 | 30.0 / 8.4 / 4.7 |
| Texture | 0.1% / 0.5% / 2% | 18.8 / 10.3 / 9.8 | 59.1 / 18.8 / 12.2 |
| Blur | 0.1% / 0.5% / 2% | cap / cap / cap | cap / cap / cap |

Rule (DP2 median lower or equal in at least 7 of 9 cells): 9 of 9. **Part B: supported by the rule as written.**
Read it with care: DP2 is strictly better in 6 cells. The 3 blur cells are ties at the cap, which means neither detector stops an
attacker who blurs a flat region of his own choosing. The rule counted ties as "lower or equal"; with ties left out it would be 6 of 6.

### Limits found on TEST
- JPEG quality 50 is still the weak place. Texture amplitude 24 at quality 50: DP2 0.22, D3 0.65. Brightness 2 at quality 50: DP2 0.00.
  Attacker's room for texture at quality 50: DP2 35.6, D3 34.7 (no gain). From quality 75 upward DP2 is ahead everywhere measured.
- Largest texture step over all qualities: D3 0.90, DP2 0.78 (because of quality 50).
- Blur detection is 0.44 on the main set: better than D3 (0.14) but most blurs of small flat regions are still missed.
- All three DP2 false alarms are OpenCV copies.
- Synthetic scenes only. The 60 photos were used for development in steps 13 to 15 and cannot serve as a test again. A photo test
  needs new photos. Still 2:1 resize, luma only, programmatic edits.

### Reading
The step 14 failure on synthetic scenes (6 of 9 cells) is repaired on fresh data by version 2: 9 of 9 by the rule, 6 strict wins and
3 ties. Detection at equal false-alarm rate is 8 points above D3 and 2.5 above version 1.
Ratings after this step (asked by the student): novelty 4 (unchanged: no new prior-art reading, same idea as version 1),
strength of results 5 -> 5.5 (two pre-written statements met on unseen data; held back by synthetic-only data and quality 50).

## Step 16: the probe as a challenge issued by the log (2026-11-17)
Rules: `docs/PREREGISTRATION_STEP16.md`. Package code: `evidence_provenance/probe.py`, `Station.declare_derivative_with_probe`.
Experiment: `experiments/step16_binding.py`, report `experiments/step16_report.txt`. Demo: `examples/probe_challenge_demo.py`.

What was built: the probe seed is SHA-256 over (rule, challenge, parent hash, transform, parameters). The challenge is the log's own
head directly before the DERIVE entry (head mode) or a witness receipt for that head (receipt mode). The DERIVE entry carries the
challenge and the hash of the response. A witness answers once per log position; a second history at the same position is
equivocation. The verifier checks position, history, receipt, response file, whether the response answers the challenge, and (receipt
mode) the time window in which the response was made. Challenges issued but never used stay on the witness's record.
14 new tests (88 in total). The content check needs the research tools and works for 640x480 to 320x240 only.

### Part A: does the response answer the challenge? (240 cases: 40 new seeds x 6 tools)
Accepted when at least 50% of the response's non-zero coefficients are explained by the fitted tool model (fixed in advance).
| Response handed in | Wrong decisions | 95% upper bound | Share explained (min / median / max) |
|---|---|---|---|
| The honest response | 0 of 240 rejected | 1.53% | 0.81 / 0.91 / 0.97 |
| Response to a different seed, same tool and settings | 0 of 240 accepted | 1.53% | 0.004 / 0.008 / 0.021 |
| The tool's output for a scene instead of the probe | 0 of 240 accepted | 1.53% | 0.006 / 0.035 / 0.062 |
**Part A: supported.** The two groups are far apart (lowest honest 0.81, highest wrong 0.06).

### Part B: is a free seed worth anything to an attacker? (40 new scenes, 4 fixed edits each = 160 pairs, 16 probes per scene)
Detector: DP2 exactly as frozen in step 15. An edit counts as detected against a seed-choosing attacker only if all his seeds detect it.
| Seeds the attacker may choose from | Detected with the bound seed | Detected with the chosen seed | Drop (95% interval) |
|---|---|---|---|
| 2 | 0.606 | 0.594 | +0.012 (+0.000 to +0.031) |
| 4 | 0.606 | 0.569 | +0.037 (+0.006 to +0.088) |
| 8 | 0.606 | 0.562 | +0.044 (+0.012 to +0.085) |
| 16 | 0.606 | 0.556 | +0.050 (+0.012 to +0.100) |
Statement B needed a drop of at least 0.05 with an interval excluding 0. The drop is 8 of 160 pairs, which is exactly 0.05.
**By the rule as written: supported, at the exact boundary.** It should not be read as a convincing effect:
- One pair fewer and it fails. Three of the eight pairs come from one scene (169, OpenCV, quality 75) whose HONEST copy is itself
  flagged under the bound seed, so those three "detections" were a false alarm in the first place. Without that scene: 5 of 156 = 3.2%.
- The largest undetected change hardly moves: median ratio best-of-16 to bound seed is 1.00 for brightness and for texture; the best
  seed gives 25% more room in 6% and 8% of scenes.
- The drop sits in the smallest edits (brightness 2: 0.53 to 0.42). Scores near the threshold flip; clear edits do not.
- Honest copies flagged: 1 of 40 with the bound seed, 11 of 640 seed-copy pairs, from two scenes (9 of them from scene 169).
- A slip in the report script is on record: it compared two floating-point rates, so 8/160 printed as "+0.050 NOT SUPPORTED". The
  check now uses whole counts. The first output is kept in `experiments/step16_report_first_run.txt`. The rule was not changed.

### Reading
The mechanism works: a response cannot be reused, swapped or taken from another log, and seed choosing through a witness leaves a
record. What it buys in detection is small: a free choice among 16 seeds costs the detector about 5 points on small edits and next
to nothing in the attacker's room. Binding the seed is cheap insurance and a cleaner design, not a large security gain.
Limits: synthetic scenes; an insider who colludes with the witness, or who runs the honest tool on the probe and another path on the
evidence, is not touched by this step; head mode alone does not prevent seed choosing; a tool that recognises probes and treats them
differently from evidence is not addressed. Prior art: `docs/PRIOR_ART_STEP13.md`, addendum of 17 November (challenge-response for
capture pipelines and time-bracketing by on-line challenges exist; this is a known pattern applied to a post-capture tool).
Ratings after this step (asked by the student): novelty 4 (unchanged), strength of results 5.5 (unchanged).

## Step 17: a limit on what can pass the probe test (2026-11-17)
Statement and proof: `docs/SENSITIVITY_BOUND.md`. Rules: `docs/PREREGISTRATION_STEP17.md`. Code: `experiments/step17_bound.py`,
report `experiments/step17_report.txt`, proof checks without image tools: `tests/test_bound.py` (91 tests in total).

In words: if the honest copy would pass, every edit whose size (as defined in the note, from the JPEG step and the tool-model error
measured on the probe) exceeds twice the detector's threshold is flagged. For a uniform brightness change on one 8x8 block this gives
a number of grey levels, A_G, for every block of every file. The largest A_G of a file is its certificate.
A second formula, A_T, predicts where detection typically starts. It is a prediction, not a guarantee.

Data: 60 new synthetic scenes (190..249), every tool with every JPEG quality, three blocks per scene (random, the attacker's best
block by the formula, the worst). DP2 as frozen in step 15. One scene's honest copy was flagged; its 3 blocks fall outside the
theorem and are excluded (177 blocks counted).

| Statement | Result | Rule | Verdict |
|---|---|---|---|
| G1: brightness above the guaranteed limit is flagged | 526 of 526 (5 skipped: clipping) | no miss | supported |
| G2: texture above the general limit is flagged | 354 of 354 | no miss | supported |
| T: first detected level within A_T - 1 .. A_T + 2 | 172 of 177 = 97.2% (lower bound 93.5%), rank correlation 0.957 | 90%, 85%, 0.90 | supported |

| JPEG quality | Typical start A_T | Measured start | Guaranteed A_G (corrected) | Guarantee / measured | Certificate of the image, median (largest) |
|---|---|---|---|---|---|
| 50 | 6.1 | 6 | 14.9 | 2.3 | 16.4 (21.7) |
| 75 | 3.1 | 3 | 7.4 | 2.2 | 7.8 (13.4) |
| 90 | 2.2 | 3 | 4.8 | 1.8 | 5.2 (10.2) |
| 95 | 2.2 | 2 | 4.7 | 2.0 | 5.0 (9.5) |
Texture on a 24x24 patch: guaranteed amplitude 75 / 36 / 21.5 / 18 against first detected 29 / 12.3 / 6.3 / 5.8 (ratio about 3).
Certificate by tool (median): scikit-image 5.1, ImageMagick 6.2, Pillow 7.3, libvips 7.4, OpenCV 9.2, ffmpeg 11.6.

### A gap in the first proof, found after the test and corrected
The first proof assumed the tool's real quantisation bin is the bin the detector models. It is not when the fitted rounding point
(0.44 to 0.58) differs from the tool's real one (0.5 for the libjpeg tools). A counterexample to the first statement exists
(`tests/test_bound.py`). The corrected theorem widens the bin by 2|b - 0.5| steps, under the assumption that the real rounding point
lies between the fitted one and 0.5. The guaranteed limit grows by 0.04 grey levels in the median, 0.76 at most.
The test was run with the first formula, as preregistered, and passed. Re-run with both: the first run reproduced exactly, and every
edit above the corrected limit was flagged (674 of 674 brightness, 623 of 623 texture). Only the corrected formula is quoted.

### Limits
- The guarantee is safe, not tight: two to three times the level where detection really starts.
- It holds only if the honest copy would pass (807 of 810 in step 15), the tool on the evidence is the tool on the probe, the edit is
  made before the encoder, and assumption Q about the quantiser holds. ffmpeg's real rounding point was not checked.
- It says nothing about edits below the limit, about chroma, or about an insider who edits probe and evidence alike.
- Tested with brightness on one block and texture on a patch, on synthetic scenes, at 2:1 resize. The theorem itself does not
  depend on the scene, but the share of honest copies that pass does, and that has not been measured on new photos.

### Reading
DP2 now comes with a per-file statement of what it cannot miss, proven under stated assumptions and never violated in 1,297 edits,
and a formula that predicts where detection starts. It explains the weakness at low JPEG quality found in steps 14 and 15 and
turns it into a rule for stations: the certificate at quality 50 is about three times the one at quality 95.
Prior art: `docs/PRIOR_ART_STEP13.md` (zero-false-alarm guarantees and certified detection exist; this miss-side, per-file
guarantee for a probe-measured pipeline was not found at snippet level).
Ratings after this step (asked by the student): novelty 4 -> 4.5 (tentative, snippet-level search only), strength of results 5.5 -> 6.

## Metadata and cases (2026-11-17, engineering; no measured rates)
Built to cover the project statement's "relationships between original files, derived media, metadata and collections of records".
- `evidence_provenance/metadata.py`: every COLLECT and DERIVE entry now records what the file says about itself: format, size, EXIF
  camera make and model, software, capture time, orientation, whether GPS data is present, and the SHA-256 of the raw EXIF block.
  GPS coordinates are copied only on request (`collect --gps`). Verifier checks: METADATA_NOT_AS_LOGGED (the record claims something
  the stored file does not contain), CAPTURE_AFTER_COLLECTION (the file's capture time is later than the claimed logging time, beyond
  time-zone uncertainty), METADATA_CONFLICT_WITH_PARENT (a derivative names another camera or capture time than its parent).
  A derivative that lost its EXIF is noted, not flagged.
- `evidence_provenance/cases.py`: a CASE entry opens a case, adds items, or closes it. The verifier rebuilds each case from the log:
  members, role (original, derived, received), parent link, whether the parent is in the same case, and a manifest hash.
  Findings: CASE_NOT_OPEN, CASE_ALREADY_OPEN, CASE_UNKNOWN_ITEM, CASE_MALFORMED. Membership is covered by the log's signatures.
- Verifier report (text, HTML, JSON) shows metadata, cases and record findings; a record finding gives exit code 1.
  Commands: `case-open`, `case-add`, `case-close`, `collect --gps`. Demo: `examples/case_demo.py`. Old logs still verify.
- 12 new tests (103 in total). Functional tests only.
Limits, plainly: EXIF can be edited before a file reaches the station, so this records what the file said, not that it was true.
EXIF only (no XMP, IPTC, or video metadata). Images only. A case lives in one station's log; nothing links cases across stations.
Detection rates of the metadata checks were not measured. These additions do not change the novelty or strength ratings.

## Network exchange between stations (2026-11-17, engineering; no measured rates)
Built for the project statement's "runs in offline and distributed environments". Code: `evidence_provenance/net.py`; commands
`serve`, `fetch`, `push-head`, `audit-remote`; demo `examples/network_demo.py` (three separate processes); tests `tests/test_net.py`.
- A server offers a station's PUBLIC bundle (never the private key) and/or acts as a witness. `fetch` copies a bundle and checks every
  evidence file against its hash name. `push-head` sends a signed head to a witness; the witness checks the signature, pins the author's
  key on first use, refuses a second history of the same size (409, fork), and returns a signed time receipt. `audit-remote` checks a
  bundle against the heads a remote witness holds and can write a fork proof that anyone can verify.
- Shown: a resigned rewrite that passes every local check is caught over the network (exit 3, fork proof valid); a fetched bundle
  verifies offline afterwards; a changed evidence file, a bad head, a head by the wrong key, an oversized post and path tricks are
  refused (10 tests, 113 in total). Demo: 2.0 MB bundle of four photos copied in 0.4 s on localhost.
- Limits, plainly: no encryption and no client login (trusted network or a TLS proxy); a stranger cannot overwrite a station's record
  but can fill a witness's disk; standard-library server, a handful of stations, not load; tested on one machine with separate
  processes, not on separate machines or real networks; a fetch during an append can be momentarily inconsistent and is repeated;
  a man in the middle can stop an exchange or hide newer entries but cannot make a changed log verify. No cases or duplicate checks
  across stations. These additions do not change the novelty or strength ratings.

## File names in the report (2026-11-18, engineering)
COLLECT now records `name` and DERIVE records `child_name`: the file's own name with no folders and no control characters, 120 characters at most.
The verifier shows it next to the short hash in the text and HTML reports (HTML has a "File name" column). The name is informational and not
trusted: items are identified by hash, a file can be renamed freely, and the name never changes a verdict. A log from before this change has no
names and shows hashes only. Names read from a log are stripped of control characters before printing, so a hostile log cannot inject terminal
codes. Tests: 2 new, 115 in total. No change to ratings.

## Improved HTML report (2026-11-19, engineering)
`verify --html` now writes one self-contained page (no scripts, no network; dark mode and print styles): an overall status banner,
counts, and one card per item with a small picture, the verdict in plain words, file name, hash, EXIF summary and a collapsible block of
technical numbers. For a flagged edit the parent is shown next to the file with the unexplained region boxed in red; cases and record
checks have their own sections. `--no-images` leaves the pictures out. Pictures are shrunk copies embedded in the page and shown only if
the stored file still matches its hash; everything from the log is HTML-escaped. Code: `evidence_provenance/report_html.py`. Tests: 1 new,
116 in total. The box marks the detector's region, which can be larger than the edit itself. No change to ratings.
