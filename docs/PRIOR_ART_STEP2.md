# Prior-art check for the calibrated per-block test (2026-11-03, thin: 4 web searches, 3 abstracts read)

Idea checked: verify a signed "B derived from A by declared transform + JPEG settings" claim by comparing B with
an ENSEMBLE of plausible pipeline outputs, normalising each block's residual by the ensemble's own disagreement there.

## Closest work found
| Work | What it does | Difference from our idea |
|---|---|---|
| Levecque, Butora, Bas (2024), "Dual JPEG Compatibility: a Reliable and Explainable Tool for Image Forensics" (arXiv 2408.17106) | Per 8x8 block, tests whether the block has an "antecedent" under a given JPEG pipeline; flags inpainting, copy-move, splicing after JPEG | Blind (no declared parent or transform); JPEG compatibility, not resize/crop re-application; no ensemble-normalised residual |
| Block-level double-JPEG detection and localisation (e.g. arXiv 2003.09393 and others in the search results) | Locates blocks with double-compression traces | Blind detectors; they exploit compression history, not a declared derivation claim |
| PhotoProof (Naveh and Tromer, 2016), VerITAS, ZK-IMG (arXiv 2211.04775) | Prove an image came from a signed original by allowed edits | Cryptographic route; avoids tolerance by proving the exact edit |
| ZK-JPEG (ePrint 2026/2039) and SPEG (ePrint 2026/1717) | Extend proofs to lossy JPEG compression | Need a trusted/attested source and heavy proving (SPEG reports about 2 s to 47 s for 1080p); cannot check an ordinary signed log entry |

## What I could not find
No paper using a null built from an ensemble of plausible Pillow/OpenCV/quality/resampling variants to verify a declared derivation.
That is an absence in 4 searches, NOT a proof of novelty. Not searched: image-forensics journals (TIFS, JIS), reverse-engineering of
processing pipelines, PRNU mismatched-pipeline literature (arXiv 2004.01929 appeared; only the title was seen), NIST MFC reports.

## Safe wording for the report
"To our knowledge, we did not find prior work that normalises a declared-derivation residual by an ensemble of plausible pipelines.
The closest methods are blind JPEG-compatibility detectors (Levecque et al. 2024) and cryptographic edit proofs (PhotoProof, ZK-JPEG, SPEG)."
Do NOT write "novel" or "first".

## To do before claiming anything
Read Levecque et al. in full; search TIFS/JIS/ICASSP for "pipeline reverse engineering" and "forensic verification of processing claims"; ask an outside reviewer.
