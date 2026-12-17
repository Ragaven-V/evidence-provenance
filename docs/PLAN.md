# Plan: decisions, evaluation and milestones (Revision 2.5)

## Threat model
Adversaries: A1 insider with a valid key who signs a false derivation claim; A2 outsider who
resubmits re-encoded copies; A3 equivocating station (fork); A4 time attacker (backdating,
reordering); A5 detector evader (flips, rotations, crops, or crafted collisions).
Trusted: device keys are not extracted; one registry authority key is distributed out of band;
at least one honest station eventually mirrors each log; SHA-256 is collision-resistant and
Ed25519 is unforgeable. Out of scope: fakes made at capture, deepfakes, key theft before
revocation, side channels, legal certification.
Goals: G1 tamper-evidence; G2 complete lineage; G3 bounded time without trusted clocks;
G4 consistent verdicts across verifiers; G5 whole-file hashing, no excluded byte ranges;
G6 independent verifiability; G7 long-term verifiability (use the signing-time window, not today).

## Decisions
| Area | Choice |
|---|---|
| Media | Still images; transforms resize, crop, re-encode, region redaction, brightness or contrast (resize and crop built) |
| Crypto | SHA-256, Ed25519, canonical JSON, RFC 6962-style Merkle tree with leaf and node prefixes |
| Log | One single-writer log per station; graph derived from verified logs; no consensus |
| Fork detection | Peer heads embedded in new entries; two conflicting signed heads or a failed consistency proof is the evidence (adopted from 2P-BFT-Log and CT gossip) |
| Time | Embedded peer heads give "no earlier than" (timeline entanglement); a timestamp authority gives "no later than"; mock authority in experiments |
| Keys | One Ed25519 key per station, registry authority key out of band, validity windows, revocation as log entries |
| Detection | Re-apply the declared transform including encoder settings; SSIM plus residual region; pHash near-duplicates; verdict table below |
| Thresholds | tau, theta, rho tuned on the development split at 1% FPR; two attack classes held out |
| Statistics | TPR at 1% FPR, AUC, per-attack breakdown, 5 seeds, bootstrap 95% intervals, metrics fixed before running |
| Deferred | Video, documents, dashboard, limited disclosure, ZK proofs, public anchoring, usability study |

Verdict table: identical hash -> EXACT_DUPLICATE; near-duplicate with no edge ->
DUPLICATE_SUBMISSION; edge explained by the transform -> LEGIT_DERIVATIVE; edge present, content
related, not explained -> SUSPECTED_MANIPULATION; edge present, content unrelated to the
prediction -> FALSE_LINEAGE_CLAIM. A missing parent is UNRESOLVED until the author's log has been
mirrored past that entry.

## Evaluation
- Benchmark: 1,000 public images, 5,000 legitimate derivations, 9 attack classes of 500 cases
  (modify, replace, omit parent, reorder, fork, backdate, re-encoded duplicate, spliced
  derivative, forged EXIF dates), 40/60 split, splicing and region edits held out.
- Ablation ladder: signed-only; content-only; content plus declared parent; content plus parent
  and parameters; side rung: content plus untrusted EXIF voting (Bharati et al.).
- Fairness: run with exact, perturbed and missing parameters; add an adaptive attacker who fits
  the declared parameters; report real and synthetic edits separately.
- Experiments: A ablation; B held-out generalisation; C fork detection (validation of an adopted
  design); D overhead.
- Fallback: if H3 fails, report it; the benchmark and failure analysis stand.

## Milestones (working days)
Tier 1: M0 scope (done), M1 core slice (done), M1b reproducibility spike 2, M3 detectors and
Moreira-style baseline 7, M4 synthetic benchmark 3, M5 ablation 3, M6 report and demo 4.
Tier 2: M2 sync, fork proofs, time windows 3; real edit chains and evasion attacks 2; held-out
classes, adaptive attacker and overhead 2. About 27 days remain plus a 20% buffer.
Cut order: overhead, real edit chains, held-out classes, fork simulation.

## Credit and open risks
Prior art to credit: signed custody DAGs (2014 thesis), Merkle and history-tree logs (Crosby and
Wallach), signed-head gossip (Chuat et al.), fork proofs (2P-BFT-Log), timeline entanglement
(Maniatis and Baker), content-based provenance analysis (Moreira et al.), EXIF-assisted direction
(Bharati et al.), C2PA analysis (Golaszewski et al.), VerITAS for ZK edit proofs.
Open: the novelty claim rests on a short prior-art check; H1 is true by construction; the 5-point
bar is unpiloted; "legitimate edit" needs a written ground-truth definition; duplicate and
history detection have no hypotheses; the adaptive attacker's knowledge (black-box or white-box)
is unstated; the transform library was not chosen with practitioners.

## Status update (2026-11-03)
Done: M0, M1, reproducibility spike (passed, Windows vs Linux, synthetic and real photos), step 2 (GO), step 3 (rule met, weakness stated), step 4 (GO on 20 real photos).
See docs/RESULTS.md. Remaining about 20 working days: hand-made edits, D3 improvement, benchmark, ablation, sync and fork proofs, report. Overall about 35-40% complete by effort.
