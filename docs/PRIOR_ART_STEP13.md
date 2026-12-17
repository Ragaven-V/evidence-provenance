# Prior-art search, 13 November 2026

Pages opened and read (abstract or page level unless noted). This is still not a full literature review.

## Closest work found
- **jatien/image_version_control, pull request 7, "Declared edit operations, pixel checks and signed commits"** (GitHub, merged 15 Oct 2026)
  https://github.com/jatien/image_version_control/pull/7
  Declared edit operations with SHA-256 ids; replay of rotate, flip, crop, resize, brightness, grayscale; exact hash match, then SSIM
  tolerance; verdicts VERIFIED / CONSISTENT / DECLARED / MISMATCH / UNDECLARED; Ed25519-signed commits. The page mentions no Merkle log,
  no witnesses and no evaluation. **This is the same core idea as our declared-transform check and it is earlier than our experiments.**
- **VerITAS: Verifying Image Transformations at Scale**, Datta, Chen, Boneh. https://eprint.iacr.org/2024/1066.pdf
  zk-SNARK proof that a published photo is an exact permitted edit (crop, grayscale, bilinear resize, box blur) of a camera-signed
  original. Exact fixed-point arithmetic on raw pixels; no JPEG re-encoding tolerance.
- **ZK-IMG**, Kang, Hashimoto, Stoica, Sun, 2022. https://arxiv.org/pdf/2211.04775  Attested cameras + ZK proofs of transformation chains.
- **VIMz**, Dziembowski, Ebrahimi, Hassanizadeh, PoPETs 2025(2). https://petsymposium.org/popets/2025/popets-2025-0065.php
- **Dual JPEG Compatibility**, Levecque, Butora, Bas, arXiv 2408.17106 (Aug 2024). https://arxiv.org/abs/2408.17106v1
  Per-8x8-block compatibility with a known JPEG pipeline; zero false alarms with perfect pipeline knowledge; "a proof of concept".
- **Image Provenance Analysis at Scale**, Moreira et al., 2018. https://arxiv.org/abs/1801.06510
- **Beyond Pixels: Image Provenance Analysis Leveraging Metadata**, Bharati et al., 2018. https://arxiv.org/abs/1807.03376v2
- **Verifying Provenance of Digital Media: Why the C2PA Specifications Fall Short**, Golaszewski et al., arXiv 2604.24890 (Apr 2026).
  https://arxiv.org/abs/2604.24890  Abstract only: C2PA fails its claimed security goals; not yet for legal evidence.

## Seen by title only, not read
- "Trust Nobody: Privacy-Preserving Proofs for Edited Photos with Your Laptop" https://eprint.iacr.org/2024/1074.pdf
- "AIPA: Anonymous Image Provenance Authentication in Online ..." https://eprint.iacr.org/2026/1914.pdf
- Lin and Chang, "A robust image authentication method distinguishing JPEG compression from malicious manipulation" (semi-fragile authentication)
- Dias, Rocha, Goldenstein, image phylogeny (JVCI 2013)

## Consequence for claims
Do NOT claim the idea of re-applying a declared transform under a signature. What remains, to our knowledge and unverified:
(1) the calibrated per-block test against an ensemble of plausible honest pipelines; (2) the preregistered evaluation with an
ablation ladder and a white-box attacker; (3) the combination with witnessed heads, fork proofs and time windows for evidence handling.
Still to do: read the closest works in full, search forensics journals (TIFS, DFRWS, Forensic Science International: Digital
Investigation) and NIST reports, and get an outside review.

## Addendum, 15 November 2026: prior-art check for the "log-seeded calibration probe" idea
Idea: at each derivation the station passes a probe image (generated from the previous log entry's hash) through the same tool and
settings, logs the probe output, and the verifier measures the tool's resize/encode behaviour from it and predicts the child tightly.
Five web searches, results read at snippet level only (no page opened in full):
- EXISTS (the measuring part): ResampleScope by Jason Summers, and its Rust port resamplescope-rs (https://docs.rs/crate/resamplescope-rs/0.1.0):
  test images with known patterns are passed through a resizer and the filter kernel is reconstructed from the output.
- EXISTS (related): JPEG implementation fingerprinting: Lorch and Riess 2019 (chroma subsampling artifact, https://faui1-files.cs.fau.de/public/publications/mmsec/2019-Lorch-IFC.pdf),
  Bonettini et al. WIFS 2018 (eigen-algorithms), Agarwal and Farid WIFS 2017 (JPEG dimples).
- EXISTS (other route to the same goal): ZK-JPEG (https://eprint.iacr.org/2026/2039.pdf), zero-knowledge proof of correct JPEG compression.
- NOT FOUND in these searches: a probe logged inside a signed provenance record, seeded by the log, used to calibrate a derivation check.
Status: components known, combination not found; unverified. Not a novelty claim. Next: preregistered feasibility test.

## Addendum, 17 November 2026: prior-art check for "the probe as a challenge issued by the log" (step 16)
Idea: the probe seed is derived from the log head or from a witness receipt, so the station cannot pick or foresee the probe; the
response is signed into the DERIVE entry; the witness's records bracket the time in which the response was made.
Three web searches, results read at snippet level only (no page or patent opened in full):
- EXISTS (the general idea, long known): unpredictable challenges from a trusted source used to bracket a recording in time:
  US patent 5,764,769, "Digital recording system with time-bracketed authentication by on-line challenges" (1998).
- EXISTS (challenge-response aimed at a CAPTURE pipeline): US 12,413,865 (camera challenge response for camera pipeline integrity),
  US 12,717,943 (secure capture, randomised challenge derived from a seed), US 10,715,796 (image sensor monitoring with a
  challenge that changes a test pattern), Valente and Cardenas, ACSAC 2015 (visual challenges to verify camera feeds).
- EXISTS (standard building blocks): nonces for freshness, randomness beacons, commit-then-challenge protocols.
- NOT FOUND in these searches: a challenge derived from a signed log head or witness receipt, aimed at a POST-capture tool
  (resize, re-encode), whose response calibrates the check of a declared derivation.
Reading: step 16 is a known protocol pattern applied to a new place. It is not a new kind of protocol. No novelty claim.

## Addendum, 17 November 2026 (later the same day): one more find for step 16, and the check for step 17
Step 16, additional find (snippet level): "Decentralized Self-Verifiable Cryptographic Image Provenance in Social Internet of Things"
(Future Internet 18(8):402, 2026, https://www.mdpi.com/1999-5903/18/8/402) adds a freshness mechanism to signed image attestations
"with interactive, beacon, and transparency log variants". Freshness from a beacon or a transparency log for image provenance is
therefore published. Step 16 differs only in what the fresh value is used for (seeding a calibration probe for a post-capture tool).

Step 17 idea: a per-file guarantee "every edit larger than X is flagged", computed from the file's own quantisation table and the tool
model measured on its probe. Three web searches, snippet level only:
- EXISTS (guarantee on the other side): Levecque, Butora and Bas, "Dual JPEG Compatibility" (arXiv 2408.17106): with perfect knowledge of
  the JPEG pipeline, zero false alarms in block localisation. Also Levecque, Bas, Butora 2023 (compatibility attacks in steganalysis).
- EXISTS (certificates elsewhere in provenance): certified robustness of watermark detection within a transformation space
  (arXiv 2011.07355); "Certification of Real Images through Calibrated Content Authentication" (arXiv 2610.05870, a detector that bounds
  wrongly certified content).
- EXISTS (the mathematics): quantisation-bin arguments and the triangle inequality are elementary.
- NOT FOUND in these searches: a miss-side guarantee (largest edit that can pass) for a replay check whose pipeline is not known exactly
  but measured by a probe, issued per file.
Reading: the kind of statement (a certificate) is known; this particular one, for this kind of check, was not found. Unverified;
"to our knowledge" only.
