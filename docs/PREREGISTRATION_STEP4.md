# Pre-registration: step 4 (real-photo confirmation) — written 2026-11-03 BEFORE the run

Data: 20 phone photographs taken by the student (org_photos), no people. Each is centre-cropped and resized to 640x480
(so the sensor's original JPEG artefacts are mostly removed; this is a limitation).
Procedure: identical to step 2 (same detectors, constants FROZEN: block 8, floor 1.0, same honest classes L0-L4, same four edit types,
same areas, 5 seeds = 5 draws of pipeline configs, edit positions and edit parameters). All 20 photos are TEST sources; nothing is tuned on them.
Metric and Go rule: exactly as in docs/PREREGISTRATION_STEP2.md (TPR at 1% FPR on test negatives; D3 - D0 >= 0.05 with the cluster-bootstrap
95% interval excluding 0, and D3 >= D1 - 0.02). Clusters are the 20 photos, so intervals will be wider than in step 2; that is expected.
Not claimed: real manipulations. Edits are still synthetic. A small set of hand-made edits (Photoshop, GIMP, phone editors) is the next confirmation.
If this run disagrees with step 2, report the disagreement and treat the real-photo result as the more credible one.
