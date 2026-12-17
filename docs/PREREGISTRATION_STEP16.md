# Step 16: the probe as a challenge issued by the log (rules written 2026-11-17, before any step 16 test data existed)

## What is added
Until now the probe seed was a number chosen by whoever ran the tool. In step 16 the seed is a function of things the station
cannot choose freely:

    seed = SHA-256( "evprov-probe-challenge-v1" , challenge , parent hash , transform , parameters )

- `challenge` (head mode) = size and Merkle root of the station's own log directly before the DERIVE entry.
- `challenge` (receipt mode) = a witness receipt for that same head. The witness signature enters the seed, so the station cannot
  know the probe before it asks, and the witness answers once per log position (a second, different head at the same position is
  equivocation and yields a fork proof).
- The DERIVE entry carries the challenge and the SHA-256 of the probe response (the probe after the same tool and settings).
  The response file is stored like evidence.

What the verifier checks: (1) the challenge is the state of THIS log directly before the entry, (2) the receipt is valid and from an
accepted witness, (3) the response file is present, (4) the response really answers this challenge (content check below),
(5) in receipt mode, the window [challenge issued, entry witnessed] in which the response was made.

## What this can and cannot give (stated before testing)
- It does not stop an insider who runs the honest tool on the probe and a dishonest path on the evidence. That is the job of DP2.
- It does not stop an insider who applies the same whole-image change to probe and evidence. That needs the plausibility check of step 14.
- Head mode alone does not stop seed choosing: the tail of a log that no witness has seen can be rewritten at no cost.
- Receipt mode makes every extra try cost one witnessed log position. It makes seed choosing visible; it does not make it impossible.
- Whether seed choosing is worth anything to an attacker is not known. Part B measures it.

## Data
- Part A needs no evidence images: 240 cases = 40 new seeds x 6 tools, variant and JPEG quality drawn at random as in step 15.
- Part B: synthetic scenes 150..189 of seed 500 (never generated before), one tool per scene in rotation, quality and variant at random.
  Detector: DP2 exactly as frozen in `experiments/step15_frozen.json` (statistic L2e05, threshold 18.954). Nothing is refitted.
- No photos: every photo held so far was used for development.

## Part A: does the response answer the challenge?
Statistic (fixed now, after looking at 12 development cases with seeds 9000.. and 19000..: honest 0.82 to 0.93, wrong at most 0.02):
the share of the response's non-zero luma coefficients whose predicted value lies inside its quantisation bin, after fitting the
tool model to (regenerated probe, response). The response is accepted when the share is at least 0.50.
- A1: honest responses rejected. Supported if the 95% Clopper-Pearson upper bound is at most 3%.
- A2: wrong responses accepted, for (i) the response to a different seed made with the same tool and settings, and
  (ii) the tool's output for a synthetic scene handed in instead of a probe response. Supported if the upper bound is at most 3% for each.

## Part B: is a free seed worth anything to an attacker?
For each of the 40 scenes: 16 probes. Probe 0 uses the seed derived by the package from a simulated witness receipt (the bound seed).
Probes 1..15 use other seeds (what an attacker with a free seed could try). The tool model is fitted once per probe.
- Fixed edits, same place and same noise for all 16 probes: brightness 2 and 4 grey levels on 1% of the image, texture amplitude 6 and 12
  on 2%. (These are the step 15 ladder levels where DP2 caught between 0.34 and 0.70.)
- Room: largest brightness and texture change on 0.5% of the image that stays undetected (bisection, 7 steps, cap 120), one random place.
- Primary measure: detection rate with the bound seed minus detection rate when the attacker may pick any of the 16 seeds
  (an edit counts as detected only if all 16 detect it), over the 160 scene-edit pairs.
- **Statement B: a free seed helps the attacker.** Supported if the drop is at least 0.05 and its 95% interval (bootstrap over scenes,
  500 resamples) excludes 0.
- Reported as well, without a pass rule: the same drop for 2, 4 and 8 seeds; room with the best of 16 seeds against the bound seed
  (median ratio); how often an honest copy is flagged under the bound seed and under any of the 16.

## How the outcome will be read
- A supported, B supported: binding the seed removes an advantage that was measured. The mechanism has a shown purpose.
- A supported, B not supported: binding works as a mechanism but takes nothing measurable away from this attacker. It stays an
  integrity property (freshness, no reuse of responses), and the report must say so.
- A not supported: the content check is not usable as specified.
Ratings before this step (asked by the student): novelty 4, strength of results 5.5. No outcome of this step lowers either, because
nothing about seed binding has been claimed so far. Novelty can rise only if A and B are both supported and a prior-art search for
this specific combination finds no earlier description of it.
