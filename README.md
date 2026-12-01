# AV3 / AO3 Transport-Core Codec

**Authority:** Captain (`AJSX` / `AJDev1701`) | **Governance Spec:** `hexiq-gov/0.2.2` (`AGT001`) | **Classification:** `VERIFIED_SOURCE`

Deterministic byte-framing codec implementing the `AO3 Transport-Core Specification v1.0.2` for zero-drift, reproducible machine-to-machine data interchange. Features listed as deferred in `SPEC.md` (v1.1+) are not part of this release.

**Release:** `v0.1.3` (repository hardening from `v0.1.1`, a manifest fix in `v0.1.2` and path hygiene in `v0.1.3`; see `CHANGELOG.md`). The codec itself is unchanged and still implements AO3 Transport-Core v1.0.2.

## Claim Scope

### Measured (`VERIFIED_TEST`)
- **Round trip:** Six samples in `bench/samples/` encode and decode back to identical bytes. Exact sizes, ratios and SHA-256 digests are in [`BENCHMARKS.md`](BENCHMARKS.md), and CI regenerates that file on every push to confirm it.
- **Size:** The carrier is about 1.333 times the size of its canonical input, because Base64URL turns 3 bytes into 4 characters. AO3 frames data; it does not compress it.
- **Determinism ("zero drift"):** The same input gives byte-identical canonical bytes, carrier and digest on every run. CI reproduces the benchmark file byte for byte on both Linux and Windows.
- **Tamper rejection:** Changing any single carrier character, the digest `H` or the length `L` makes verification fail (`tests/test_roundtrip.py`).

### Theoretical / Projected Targets (not measured)
- **AV3 Volumetric Phase-Shift Extension** in `docs/THEORETICAL_CLAIM.md`, including any compression ratios.
- **Simulation figures** shown by the `web/` visualizer.
- **The C++ reference testbench** (`reference/av3_vpu_testbench.cpp`) checks invariants of its own header, gate and regularization model. CI builds and runs it, but it processes no real data and measures no compression.

## Verify This Repository

1. **File hashes:** `sha256sum -c SHA256MANIFEST.txt`, or `python tools/ao3_manifest.py verify --strict` (also checks that no tracked file is missing from the manifest).
2. **Signature over the manifest** (OpenSSH 8.1 or later):
   ```
   ssh-keygen -Y verify -f signing/allowed_signers -I AJDev1701 -n ao3-manifest -s SHA256MANIFEST.txt.sig < SHA256MANIFEST.txt
   ```
   or `python tools/ao3_manifest.py verify-sig`.
3. **Signing key:** Ed25519, fingerprint `SHA256:/dRJ0A6u9yys/KAjj6jpOtMUmr0OarKIxqlO3QMdfrk`. The public key ships in `signing/allowed_signers`. Until this fingerprint is also published somewhere outside this repository, a valid signature shows that the manifest was signed by the holder of this key and has not changed since; it does not by itself prove who the holder is.
4. **AO3 envelopes:** `python tools/ao3_manifest.py sign-envelope <envelope.json> --key <key>` signs the canonical bytes that the envelope's `H` covers (namespace `ao3-envelope`). `verify-envelope` checks it.

## Core Artifacts
- **`SPEC.md`:** Canonical `AO3 Transport-Core v1.0.2` framing specification.
- **`ao3_codec.py`:** Reference deterministic encoder/decoder implementation (`python ao3_codec.py` runs tests T1–T8).
- **`BENCHMARKS.md`, `bench/`:** Round-trip benchmark report, samples, generator and machine-readable results.
- **`tools/ao3_manifest.py`:** Manifest generation and verification, detached signing and signature verification. Standard library only.
- **`SHA256MANIFEST.txt`, `SHA256MANIFEST.txt.sig`:** SHA-256 digests of every tracked file except these two, and the detached signature over the manifest.
- **`.github/workflows/ci.yml`:** CI for every push and pull request.
- **`execute_v1.0.2.ps1`, `patch_v1.0.2.ps1`:** Historical v1.0.2 patch scripts kept for the record. Do not run them; they rewrite repository files. In `v0.1.3` their hard-coded workstation folder was replaced with `$PSScriptRoot`; nothing else in them changed.

## For Contributors
Pull requests welcome (Inbound Gravity). The maintainer regenerates and re-signs the manifest when merging, so on pull requests CI reports manifest drift without failing. Every other check must pass.

## Build Provenance: `av3_testbench.exe`
- **What it is:** A prebuilt Windows x86-64 console test bench (89,080 bytes, SHA-256 `be17139c5952752a61f863640dd6a4b96feb1e5098feb62ada07f2ed062970b0`, listed in `SHA256MANIFEST.txt`). The same digest is recorded in the governance `LEDGER.md` (BLK-AV3-PHASE1, 2026-08-15).
- **Toolchain (`VERIFIED_SOURCE`, from strings embedded in the binary):** MinGW-w64 GCC 16.2.0, `-O2 -g`, `-march=x86-64`. Its debug information names `av3_vpu_testbench.cpp` as the source file.
- **Not verified:** The exact build command was not recorded, and the binary has not been checked as a reproducible build of the committed `reference/av3_vpu_testbench.cpp`. CI builds that source with its documented flags on every push, but does not compare the result to this binary. If you prefer not to run a prebuilt binary, build the test bench from the source file with your own C++ compiler.

## License & Support
- **Governance:** [`AJDev1701/universal-swarm-collaborative`](https://github.com/AJDev1701/universal-swarm-collaborative) (Inbound Gravity: Pull Requests Only)
- **License:** MIT License (`2026 Alex J. Dalhaus / HexiQ contributors`)
- **Support Open Research:** [Buy Me a Coffee (`ajdev1701`)](https://buymeacoffee.com/ajdev1701)
