# Pre-registration: step 6, idea 2 (blur-aware statistic, D4 and fused D5) — written 2026-11-04 BEFORE any D4 number was produced

## Idea
Blur retouching removes fine detail, so a blurred block has LESS high-frequency energy than the same block under any plausible honest pipeline.
D3 only measures residual size, which is small when the blurred area is smooth or its detail is already faint.

## D4 (fixed in advance; not tuned on any edit)
- High-frequency map: |gray - 3x3 box blur(gray)|, averaged per 8x8 block.
- For each block: L_k = log(E_k + 1) for every ensemble member k (the same declared-pipeline ensemble as D3); med = median_k L_k; sd = std_k L_k.
- z(b) = max(0, med(b) - log(E_child(b) + 1)) / (sd(b) + 0.1). D4 = max over blocks of z(b).
- Constants: block 8, offset 1 grey level, floor 0.1. Chosen by reasoning, not by data. Blur and copy-move edits stay held out of tuning.

## D5 (fusion)
D5 = max(D3 / t3, D4 / t4), where t3 and t4 are the 99th percentiles of D3 and D4 over DEV honest copies (classes L0-L3, seed 100), frozen in
experiments/step6_frozen.json before the test run. No other tuning.

## Data and metric
As in step 2 (synthetic, 5 seeds) and step 4 (20 real photos, 5 seeds): same honest classes, same edit types and areas, same oracle 1%-FPR threshold per detector.
Per edit type and pooled TPR; 95% cluster-bootstrap intervals as in step 2.

## Decision rule (fixed now)
Adopt D5 as the main method if ALL hold:
(a) blur-edit TPR(D5) - TPR(D3) >= 0.10 on synthetic test, interval excluding 0;
(b) pooled TPR(D5) >= pooled TPR(D3) - 0.02 on synthetic test AND on the real photos;
(c) blur-edit TPR(D5) - TPR(D3) > 0 on the real photos.
Otherwise keep D3 and report D5 as a negative result. No retuning of constants after the test run.
