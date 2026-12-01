#!/usr/bin/env python3
"""
AO3 manifest and detached-signature tool (av3-ao3-codec v0.1.1).

SHA-256 manifest
  generate     Write SHA256MANIFEST.txt for every git-tracked file except the
               manifest and its signature, hashing the committed (index) bytes so
               the result matches a fresh checkout on any OS. Warns if a local
               file differs from its committed bytes. Format: "<sha256>  <path>"
               per line, lowercase hex, sorted by path, UTF-8 without BOM, LF.
  verify       Check every listed file against its digest. --strict also fails
               if a tracked file is missing from the manifest (needs git).

Detached signatures (OpenSSH SSHSIG, Ed25519 key, via `ssh-keygen -Y`)
  sign         Sign a file with a private key. Writes <file>.sig.
  verify-sig   Verify <file>.sig against signing/allowed_signers.
  sign-envelope / verify-envelope
               Sign or verify the canonical bytes of an AO3 envelope
               (the same bytes its H digest covers), namespace "ao3-envelope".

Standard library only. Signing and signature checks need OpenSSH 8.1 or later
(`ssh-keygen` on PATH, or set AO3_SSH_KEYGEN).
"""
import argparse, hashlib, json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = "SHA256MANIFEST.txt"
SIGNATURE = MANIFEST + ".sig"
ALLOWED_SIGNERS = "signing/allowed_signers"
IDENTITY = "AJDev1701"
NS_MANIFEST = "ao3-manifest"
NS_ENVELOPE = "ao3-envelope"
EXCLUDED = {MANIFEST, SIGNATURE}


# ---------------------------------------------------------------- manifest
def tracked_files(root: Path) -> list:
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def index_blob(root: Path, path: str) -> bytes:
    """Bytes of `path` as staged in git (what a fresh checkout writes with eol=lf)."""
    return subprocess.run(["git", "-C", str(root), "cat-file", "blob", f":{path}"],
                          capture_output=True, check=True).stdout


def build_manifest(root: Path, files, source: str = "worktree") -> str:
    """source="worktree" hashes local files; source="index" hashes the staged git blobs."""
    paths = sorted({p for p in files if p not in EXCLUDED}, key=lambda p: p.encode("utf-8"))
    if source == "index":
        digest = lambda p: hashlib.sha256(index_blob(root, p)).hexdigest()
    else:
        digest = lambda p: sha256_file(root / p)
    return "".join(f"{digest(p)}  {p}\n" for p in paths)


def worktree_drift(root: Path, files) -> list:
    """Tracked files whose local bytes differ from their staged blob (e.g. CRLF leftovers)."""
    return [p for p in sorted(files) if p not in EXCLUDED and (root / p).is_file()
            and sha256_file(root / p) != hashlib.sha256(index_blob(root, p)).hexdigest()]


def parse_manifest(text: str) -> dict:
    entries = {}
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        digest, sep, path = line.partition("  ")
        if not sep or len(digest) != 64 or digest != digest.lower() or not all(c in "0123456789abcdef" for c in digest):
            raise ValueError(f"manifest line {n} is malformed: {line!r}")
        if path in entries:
            raise ValueError(f"manifest line {n} repeats {path!r}")
        entries[path] = digest
    return entries


def verify_manifest(root: Path, manifest_path: Path, strict: bool = False) -> list:
    problems = []
    raw = manifest_path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        problems.append("manifest has a UTF-8 BOM")
    if b"\r" in raw:
        problems.append("manifest has CR line endings")
    entries = parse_manifest(raw.decode("utf-8"))
    for path, digest in entries.items():
        f = root / path
        if not f.is_file():
            problems.append(f"MISSING  {path}")
        elif sha256_file(f) != digest:
            problems.append(f"MISMATCH {path}")
    if strict:
        unlisted = sorted(set(tracked_files(root)) - EXCLUDED - set(entries))
        problems += [f"UNLISTED {p}" for p in unlisted]
    return problems


# ---------------------------------------------------------------- signatures
def ssh_keygen() -> str:
    exe = os.environ.get("AO3_SSH_KEYGEN") or shutil.which("ssh-keygen")
    if not exe and os.name == "nt":
        sysroot = os.environ.get("SystemRoot")
        cand = Path(sysroot) / "System32" / "OpenSSH" / "ssh-keygen.exe" if sysroot else None
        exe = str(cand) if cand and cand.is_file() else None
    if not exe:
        raise RuntimeError("ssh-keygen not found (install OpenSSH 8.1+ or set AO3_SSH_KEYGEN)")
    return exe


def sign_file(path: Path, key: Path, namespace: str) -> Path:
    sig = Path(str(path) + ".sig")
    if sig.exists():
        sig.unlink()
    r = subprocess.run([ssh_keygen(), "-Y", "sign", "-f", str(key), "-n", namespace, str(path)],
                       capture_output=True, text=True)
    if r.returncode != 0 or not sig.is_file():
        raise RuntimeError(f"ssh-keygen sign failed: {r.stderr.strip()}")
    return sig


def verify_bytes(data: bytes, sig: Path, allowed: Path, identity: str, namespace: str) -> tuple:
    r = subprocess.run([ssh_keygen(), "-Y", "verify", "-f", str(allowed), "-I", identity, "-n", namespace,
                        "-s", str(sig)], input=data, capture_output=True)
    msg = (r.stdout + r.stderr).decode("utf-8", "replace").strip()
    return r.returncode == 0, msg


def verify_file_sig(path: Path, sig: Path, allowed: Path, identity: str, namespace: str) -> tuple:
    return verify_bytes(path.read_bytes(), sig, allowed, identity, namespace)


# ---------------------------------------------------------------- AO3 envelopes
def envelope_canonical_bytes(envelope_path: Path) -> bytes:
    sys.path.insert(0, str(ROOT))
    import ao3_codec
    env = json.loads(envelope_path.read_text(encoding="utf-8"))
    if not ao3_codec.verify_envelope(env):
        raise ValueError("envelope fails AO3 verification (H, L or carrier)")
    return ao3_codec.decode_carrier(env["carrier"])


def sign_envelope(envelope_path: Path, key: Path) -> Path:
    data = envelope_canonical_bytes(envelope_path)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / "canonical.bin"
        tmp.write_bytes(data)
        produced = sign_file(tmp, key, NS_ENVELOPE)
        target = Path(str(envelope_path) + ".sig")
        target.write_bytes(produced.read_bytes())
    return target


def verify_envelope_sig(envelope_path: Path, sig: Path, allowed: Path, identity: str) -> tuple:
    return verify_bytes(envelope_canonical_bytes(envelope_path), sig, allowed, identity, NS_ENVELOPE)


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT), help="repository root (default: this repo)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("generate")
    v = sub.add_parser("verify"); v.add_argument("--strict", action="store_true")
    s = sub.add_parser("sign"); s.add_argument("--key", required=True); s.add_argument("--file", default=MANIFEST)
    s.add_argument("--namespace", default=NS_MANIFEST)
    vs = sub.add_parser("verify-sig"); vs.add_argument("--file", default=MANIFEST)
    vs.add_argument("--allowed-signers", default=ALLOWED_SIGNERS); vs.add_argument("--identity", default=IDENTITY)
    vs.add_argument("--namespace", default=NS_MANIFEST)
    se = sub.add_parser("sign-envelope"); se.add_argument("envelope"); se.add_argument("--key", required=True)
    ve = sub.add_parser("verify-envelope"); ve.add_argument("envelope")
    ve.add_argument("--allowed-signers", default=ALLOWED_SIGNERS); ve.add_argument("--identity", default=IDENTITY)
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()

    if a.cmd == "generate":
        files = tracked_files(root)
        text = build_manifest(root, files, source="index")
        (root / MANIFEST).write_bytes(text.encode("utf-8"))
        for p in worktree_drift(root, files):
            print(f"WARNING: local {p} differs from its committed bytes; the manifest uses the committed bytes")
        print(f"{MANIFEST}: {len(text.splitlines())} entries, sha256 {hashlib.sha256(text.encode()).hexdigest()}")
        return 0
    if a.cmd == "verify":
        problems = verify_manifest(root, root / MANIFEST, a.strict)
        n = len(parse_manifest((root / MANIFEST).read_text(encoding="utf-8")))
        for p in problems:
            print(p)
        print(f"{MANIFEST}: {n} entries, {'OK' if not problems else f'{len(problems)} problem(s)'}")
        return 0 if not problems else 1
    if a.cmd == "sign":
        sig = sign_file(root / a.file, Path(a.key), a.namespace)
        print(f"signed {a.file} -> {sig.name} (namespace {a.namespace})")
        return 0
    if a.cmd == "verify-sig":
        ok, msg = verify_file_sig(root / a.file, root / (a.file + ".sig"), root / a.allowed_signers,
                                  a.identity, a.namespace)
        print(msg)
        print(f"{a.file}.sig: {'VALID' if ok else 'INVALID'}")
        return 0 if ok else 1
    if a.cmd == "sign-envelope":
        print(f"signed canonical bytes -> {sign_envelope(Path(a.envelope), Path(a.key))}")
        return 0
    if a.cmd == "verify-envelope":
        ok, msg = verify_envelope_sig(Path(a.envelope), Path(a.envelope + ".sig"), root / a.allowed_signers,
                                      a.identity)
        print(msg)
        print(f"{a.envelope}.sig: {'VALID' if ok else 'INVALID'}")
        return 0 if ok else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
