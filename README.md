# Evidence provenance: vertical slice

A runnable first slice of the project plan (Revision 2.5): one station, a signed
hash-chained Merkle log, a declared-transform check for images, near-duplicate
detection, and a stand-alone verifier. 45 tests pass on Python 3.12
(`pip install -r requirements.txt`, then `python -m pytest -q`).

## Run it

```bash
python examples/demo.py          # collect, derive, flag three problems, tamper, verify again; witnesses, time windows
python examples/case_demo.py     # file metadata (EXIF) and cases: collections of records
python examples/probe_challenge_demo.py   # the calibration probe as a challenge issued by a witness
python examples/network_demo.py  # three separate processes exchange evidence over local sockets; a rewrite is caught
python -m evidence_provenance --help
```

CLI flow: `init` a station, `collect` an original, `derive` (declare a file as a
transform of a recorded item), `export` a bundle (never contains the private key),
`verify` the bundle (exit code 0 clean, 1 lineage, content or record flags, 2 log integrity failure).
Network: `serve` (a station's public bundle and/or a witness), `fetch` (copy a bundle over HTTP), `push-head` (send a signed head to a witness), `audit-remote` (check a bundle against a remote witness).
Cases: `case-open C7 --item HASH`, `case-add C7 --item HASH` (repeat `--item` for more), `case-close`. `collect --gps` also copies GPS coordinates into the log (off by default).

## What is in the slice

| Plan item | State |
|---|---|
| Records, canonical JSON, Ed25519 signatures | Done (`canonical.py`, `crypto.py`, `log.py`) |
| Per-station hash-chained log, signed tree head | Done; JSONL files, not SQLite yet |
| Merkle tree, inclusion and consistency proofs | Done (`merkle.py`); matches the Certificate Transparency reference roots and passes exhaustive tests for every tree size up to 40 |
| Signed-only verifier | Done (`log.py`, `verifier.py`) |
| Declared-transform verifier | Two transforms (resize, crop), optional JPEG encoder settings |
| Near-duplicate detection | 64-bit DCT perceptual hash |
| Verdict table | EXACT_DUPLICATE, DUPLICATE_SUBMISSION, LEGIT_DERIVATIVE, SUSPECTED_MANIPULATION, FALSE_LINEAGE_CLAIM, plus ENCODER_DECLARATION_MISMATCH (the declared JPEG quality differs from the file's own tables), MISSING_PARENT, FILE_MISSING, FILE_HASH_MISMATCH and others |
| Witnessed heads, fork proofs, time windows | Done (`sync.py`, `timewin.py`) |
| Network exchange | Basic (`net.py`): HTTP server and client on the standard library. Bundles are fetched and every evidence file is checked against its name; witnesses record posted heads, pin the author's key on first use, refuse a second history of the same size and return signed time receipts. Tested over local sockets and as separate processes only. No encryption and no client login: run on a trusted network or behind a TLS proxy |
| Custody transfer, key revocation | Done as library code (`custody.py`); no command-line commands |
| File metadata | Basic (`metadata.py`): format, size, EXIF camera, software and capture time, GPS presence, hash of the EXIF block; three record checks. EXIF only (no XMP or IPTC), images only |
| Cases (collections of records) | Basic (`cases.py`): open, add, close; members with role and parent link; manifest hash. One station's log only |
| Calibration probe | Seed bound to the log, response logged, binding checks (`probe.py`). The content test and the sensitivity limit are research code in `experiments/` (steps 13 to 17) for 640x480 to 320x240 only |
| Not yet | Encrypted and authenticated transport, tests on separate machines, key rotation, SQLite storage, video, audio and documents, cases and duplicate checks across stations |

## Findings from building it

1. **Tolerance alone cannot separate recompression from a small edit.** On five synthetic
   scenes, JPEG recompression by itself pushed 0.2% to 1.5% of pixels past the difference
   threshold at quality 95 and up to about 2% at quality 70. A pasted patch covering 0.5%
   of the image produced 0.54%, and one covering 1.6% produced 1.5%. The ranges overlap.
   The fix in the slice is to declare the encoder settings (`output_format`, `jpeg_quality`)
   and re-apply the encoder as well. A declared pipeline reproduces the file exactly (residual
   0.00%), and a 0.8% edit is caught (demo entry 8; SSIM is still 0.988, so SSIM alone would
   miss it). Whether the encoder reproduces across Pillow and libjpeg versions is the open
   question for the M1b spike.
2. **One station cannot prove it has not rewritten everything.** An insider holding the key
   can re-sign a rewritten log and a fresh head; a test documents this. It is caught against
   an old head or a peer's copy of one, which is milestone M2.
3. **`claimed_time` is a claim, not evidence.** There are no time windows yet.

## Known limits

- Thresholds (`detect.py`, class `Thresholds`) are placeholders, not tuned. The demo images
  are synthetic, not natural photographs.
- Edits smaller than the residual allowance pass, and an attacker who guesses the declared
  pipeline can reproduce it. Detection power against edit size is an experiment, not a claim.
- Only one parent per derivation, one author per log, still images only.
- Private keys are stored unencrypted in the station directory.
- This is a prototype for study, not legal or forensic certification.

## Layout

```text
evidence_provenance/   canonical, crypto, merkle, log, station, transforms,
                       similarity, detect, verifier, cli, demo_scenario
tests/                 merkle (CT vectors, exhaustive proofs), log (tamper cases),
                       detect, end-to-end and CLI
examples/demo.py       five-minute demo
```
