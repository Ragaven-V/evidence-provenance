# Pre-registration: step 3 (white-box adaptive attacker) — written 2026-11-03 BEFORE any attacker was run

## Question
How much edit can an attacker hide from each detector if the attacker knows the detector, its constants, the ensemble
and the exact 1%-FPR threshold? The defender's goal is to shrink what can be hidden.

## Attacker model (strongest we test)
- Knows D0, D1, D3 exactly, their thresholds (the 99th percentile of that seed's test honest-copy scores, i.e. the best
  threshold the defender could have chosen), and the declared pipeline. Has oracle access to the detector scores.
- Edits the declared output, then re-encodes at the declared quality (as in step 2).
- Searches for the LARGEST amplitude that keeps the score at or below the threshold (binary search, 8 steps, over 0-60 grey levels).
- Two placements: RANDOM, and HIDE (the attacker picks the block position with the largest ensemble disagreement
  among 12 random candidates, using knowledge of D3's own tolerance map; for D0/D1 the same position is used).
- Two edit kinds: BRIGHTNESS (add +amplitude to a region) and TEXTURE (uniform noise of +-amplitude in a region).
- Areas: 0.1%, 0.5%, 2%.

## Metric
EVADED AMPLITUDE: the largest amplitude (grey levels) that stays undetected, median over test configs, per detector, kind,
placement and area. Lower is better for the defender. Amplitude 60 means no limit found (cap).

## Hypothesis and decision rule (fixed now)
D3's median evaded amplitude is at most HALF of D0's, for every kind and placement, at areas 0.5% and 2%. If it is not, report
it as negative and treat the attacker's hiding place (high-disagreement blocks) as the weakness to fix.
Not claimed: that D3 stops a determined attacker. We report how much it hides, not whether it is secure.

## Setup
Test sources of seeds 0-2, 2 configs per source, 40 sources per seed. Constants frozen (block 8, floor 1.0). No tuning on these data.
