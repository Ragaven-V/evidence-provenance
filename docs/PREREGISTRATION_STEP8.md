# Preregistration, step 8: balancing D3 and D4 inside D5

Written 2026-11-04, before any new photo has been scored. Source: `reports/Balancing D5 blur coverage tradeoff.md`
(post-hoc analysis; its candidate was chosen after looking at synthetic data, so this step is the confirmation).

## Question
Can D4's bar be raised so that the white-box hiding room and TPR of D3 are barely affected, while a useful part of
D5's blur gain is kept on real photos?

## Candidate and grid (nothing else may be tried)
D3 stays at its own 1% honest-score threshold. D4's threshold is the Q-th percentile of honest D4 scores on the
photo DEV half, with Q in {99.5, 99.8, 99.9}. The detector is "flag if D3 fires or D4 fires".
D5 (current) and D3 alone are the reference points.

## Data
- A NEW photo set, disjoint from the existing 20, at least 40 photos, ideally from two devices, resized exactly as before (640x480).
- Split by photo (not by copy): half DEV, half TEST, fixed by sorted file name (odd/even) before scoring.
- Honest copies: the same L0 to L4 classes as step 2. Thresholds come from DEV honest copies only.
- Estimability: a 0.2% bar needs about 5,000 honest D4 scores. If DEV has fewer than 1,000, Q = 99.8 and 99.9 are
  declared not estimable and the result is "no amendment" for them.

## Pass rule for an amendment (all must hold, on the TEST half)
1. Pooled TPR and each edit-type TPR within 2 points of D3.
2. White-box attacker (step 7 protocol) on brightness and texture: at least 10 of 12 cells with hidden amplitude
   at most 1.05 times D3's, using at least 240 attacks per cell; amplitude cap raised so blur cells are not saturated.
3. Photo blur TPR gain at least half of D5's gain over D3.
4. Realised FPR on an independent honest photo set: Clopper-Pearson 95% upper bound at or below the declared budget
   (1.2% for the nominal 1% + 0.2% variant).
5. One joint attack that lowers both D3 and D4 is run and reported as "against this attack" only.

## Decision
The grid point with the highest photo blur gain among those that pass wins. If none passes, record "no amendment":
keep D5 and disclose the 10 to 17% extra hiding room, or report D4 as a separate advisory "possible smoothing" verdict.
The rule is not relaxed afterwards.

## Stated limits
Edits are still synthetic; two devices at most; Pillow-family honest copies; the joint attack is one attack, not a proof.

## Amendment 1 (written 2026-11-11, before any new photo was scored)
Data received: 40 unedited JPEGs, one device (Xiaomi 21091116AI, 2464x3280), none identical to the earlier 20.
The "two devices" wish was not met; this is a stated limit.
Operational details fixed now:
- Split: photos sorted by file name; 0-based even index = DEV (20), odd index = TEST (20).
- Scoring: `experiments/step8_balance.py scores` uses the step 6 `process` (same honest classes L0-L4, same edits), seeds 200 to 205.
- Thresholds come from DEV honest copies of classes L0 to L3 only (the step 6 convention): t3 = 99th percentile of D3;
  t4(Q) = Q-th percentile of D4. Estimability: if DEV honest D4 scores number fewer than 1,000, Q = 99.8 and 99.9 are not estimable.
- Detectors on TEST, with dev-frozen thresholds (no test-oracle thresholds in the pass rule):
  D3 = flag if D3 > t3.  D5-photo = flag if D3 > t3 or D4 > t4(99).  Candidate(Q) = flag if D3 > t3 or D4 > t4(Q).
  Test-oracle numbers are also printed, only for continuity with earlier steps.
- Rule 1 compares TPR with these frozen thresholds. Rule 3: candidate blur TPR - D3 blur TPR >= half of (D5-photo - D3).
- Rule 4: honest FPR of the candidate on TEST honest copies (all L0 to L4), Clopper-Pearson 95% upper bound <= 1.2%.
  Note that DEV and TEST are different photos, so TEST honest copies are the independent honest set.
- Rule 2 and the joint attack: step 7 protocol on the 20 TEST photos (seeds 200 to 205, 2 configs per photo = 240 attacks per cell),
  detectors D3, D5-photo, Candidate(Q) all attacked with their own dev-frozen thresholds; cap raised to 120.
  The attacker optimises against the "either fires" rule, so it is a joint attack on D3 and D4 by construction; reported as "against this attack".
