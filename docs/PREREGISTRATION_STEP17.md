# Step 17: testing the sensitivity limit (rules written 2026-11-17, before any step 17 test scene was generated)

The statements under test are in `docs/SENSITIVITY_BOUND.md`. They were worked out on step 15 DEVELOPMENT scenes (indices 0..23 of
seed 500): 72 blocks, no violation of the guarantee, typical formula within -1.6 / +1.7 grey levels.

## Data
Synthetic scenes 190..249 of seed 500 (60 scenes, never generated before). Case k uses tool k mod 6 and JPEG quality
(50, 75, 90, 95)[(k div 6 + k mod 6) mod 4], so every tool meets every quality. Probe seed 17,000,000 + scene index (not log-bound:
this step tests arithmetic, not the protocol). Detector: DP2 as frozen in step 15. Nothing is refitted. No photos.
Per scene three blocks: one at random, the block with the largest A_G (the attacker's best block by the formula), the smallest A_G.

## Statement G (the guarantee). A theorem, so the pass rule is zero misses.
Only cases whose honest copy is not flagged are counted (the theorem's assumption); the number excluded is reported.
- G1: a uniform brightness change on the single block, at floor(A_G)+1, floor(A_G)+2 and round(1.5 A_G) grey levels (towards the middle
  of the range; an amplitude that would clip a pixel is skipped and counted), is flagged every time.
- G2 (general form): random texture on a 24x24 patch around the block, with the amplitude raised in steps of 0.5 until the edit's size
  E(delta), computed from the actual pixel change and the fitted gains, exceeds 2 tau by 2% in some block, and again at 1.5 times that
  amplitude. Flagged every time. Cases where no amplitude up to 255 reaches the size are skipped and counted.
- **G is supported if there is no miss in G1 and G2.** Any miss is a failure and is examined and reported.

## Statement T (the typical formula)
A_m = the first whole number of grey levels at which the single-block brightness change is flagged (scan from 1).
- **T is supported if** A_T - 1 <= A_m <= A_T + 2 in at least 90% of the block cases, with a 95% Clopper-Pearson lower bound of at least 85%,
  and the rank correlation between A_T and A_m is at least 0.90.
- Reported without a rule: the ratio A_G / A_m (how loose the guarantee is), by quality; the certificate (largest A_G per image) by quality
  and tool; the same for texture (guaranteed amplitude against first detected amplitude).

## How the outcome will be read
- G and T supported: DP2 comes with a per-image certificate that held on unseen data and a formula that predicts where detection starts.
- G supported, T not: the certificate holds; the typical formula is not reliable and must not be quoted.
- G not supported: there is an error in the proof or the code. Nothing is claimed until it is found.
Ratings before this step (asked by the student): novelty 4, strength of results 5.5. No outcome lowers either, because no formula has
been claimed. Whether either rises is judged after the result and a prior-art search for per-item detection guarantees.
