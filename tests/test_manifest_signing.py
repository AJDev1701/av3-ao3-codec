"""Manifest generation/verification and detached-signature tests.

Signing tests use a throwaway Ed25519 key created in a temp folder, so they run
on any machine or pull request without access to the release key. They need
OpenSSH 8.1+; outside CI they are skipped if ssh-keygen is missing.
"""
import hashlib, json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
import ao3_codec  # noqa: E402
import ao3_manifest as m  # noqa: E402

try:
    KEYGEN = m.ssh_keygen()
except RuntimeError:
    KEYGEN = None
if KEYGEN is None and os.environ.get("CI"):
    raise RuntimeError("ssh-keygen is required in CI")


class Manifest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        (self.root / "a.txt").write_bytes(b"alpha\n")
        (self.root / "sub").mkdir()
        (self.root / "sub" / "b.bin").write_bytes(bytes(range(256)))
        self.files = ["sub/b.bin", "a.txt", m.MANIFEST]

    def tearDown(self):
        self.td.cleanup()

    def write(self):
        text = m.build_manifest(self.root, self.files)
        (self.root / m.MANIFEST).write_bytes(text.encode())
        return text

    def test_format_sorted_and_self_excluded(self):
        text = self.write()
        self.assertEqual([l.split("  ")[1] for l in text.splitlines()], ["a.txt", "sub/b.bin"])
        self.assertTrue(text.endswith("\n") and "\r" not in text)

    def test_clean_tree_verifies(self):
        self.write()
        self.assertEqual(m.verify_manifest(self.root, self.root / m.MANIFEST), [])

    def test_modified_file_is_reported(self):
        self.write()
        (self.root / "a.txt").write_bytes(b"alpha!\n")
        self.assertEqual(m.verify_manifest(self.root, self.root / m.MANIFEST), ["MISMATCH a.txt"])

    def test_missing_file_is_reported(self):
        self.write()
        (self.root / "a.txt").unlink()
        self.assertEqual(m.verify_manifest(self.root, self.root / m.MANIFEST), ["MISSING  a.txt"])

    def test_malformed_line_is_rejected(self):
        with self.assertRaises(ValueError):
            m.parse_manifest("ABC  a.txt\n")


@unittest.skipIf(shutil.which("git") is None, "git not available")
class IndexSource(unittest.TestCase):
    """generate must hash committed bytes, so a CRLF leftover in a local checkout cannot leak in."""

    def test_index_bytes_win_over_local_crlf(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            git = lambda *a: subprocess.run(["git", "-C", td, *a], check=True, capture_output=True)
            git("init", "-q")
            (root / ".gitattributes").write_bytes(b"* text=auto eol=lf\n")
            (root / "stub.cpp").write_bytes(b"// line one\n")
            git("add", "-A")
            (root / "stub.cpp").write_bytes(b"// line one\r\n")
            text = m.build_manifest(root, m.tracked_files(root), source="index")
            want = hashlib.sha256(b"// line one\n").hexdigest()
            self.assertIn(f"{want}  stub.cpp", text)
            self.assertEqual(m.worktree_drift(root, m.tracked_files(root)), ["stub.cpp"])


@unittest.skipIf(KEYGEN is None, "ssh-keygen (OpenSSH 8.1+) not available")
class Signatures(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        d = Path(self.td.name)
        self.key = d / "id_test"
        subprocess.run([KEYGEN, "-q", "-t", "ed25519", "-N", "", "-C", "throwaway", "-f", str(self.key)], check=True)
        pub = (d / "id_test.pub").read_text().split()
        self.allowed = d / "allowed_signers"
        self.allowed.write_text(f'tester namespaces="{m.NS_MANIFEST},{m.NS_ENVELOPE}" {pub[0]} {pub[1]}\n')
        self.doc = d / "SHA256MANIFEST.txt"
        self.doc.write_bytes(b"0" * 64 + b"  a.txt\n")
        self.sig = m.sign_file(self.doc, self.key, m.NS_MANIFEST)

    def tearDown(self):
        self.td.cleanup()

    def test_valid_signature(self):
        ok, msg = m.verify_file_sig(self.doc, self.sig, self.allowed, "tester", m.NS_MANIFEST)
        self.assertTrue(ok, msg)

    def test_tampered_document_fails(self):
        self.doc.write_bytes(b"1" * 64 + b"  a.txt\n")
        self.assertFalse(m.verify_file_sig(self.doc, self.sig, self.allowed, "tester", m.NS_MANIFEST)[0])

    def test_wrong_namespace_fails(self):
        self.assertFalse(m.verify_file_sig(self.doc, self.sig, self.allowed, "tester", m.NS_ENVELOPE)[0])

    def test_wrong_identity_fails(self):
        self.assertFalse(m.verify_file_sig(self.doc, self.sig, self.allowed, "someone-else", m.NS_MANIFEST)[0])

    def test_envelope_sign_and_tamper(self):
        payload = json.loads((ROOT / "bench/samples/03_usc_ao3_state_sync_record.json").read_text("utf-8"))
        envf = Path(self.td.name) / "envelope.json"
        envf.write_text(json.dumps(ao3_codec.build_envelope(payload)), encoding="utf-8")
        sig = m.sign_envelope(envf, self.key)
        self.assertTrue(m.verify_envelope_sig(envf, sig, self.allowed, "tester")[0])
        other = ao3_codec.build_envelope(dict(payload, action="TAMPERED"))
        envf.write_text(json.dumps(other), encoding="utf-8")
        self.assertFalse(m.verify_envelope_sig(envf, sig, self.allowed, "tester")[0])


class ReleaseManifest(unittest.TestCase):
    """The committed manifest must be well formed and cover itself correctly."""

    def test_committed_manifest_parses_and_excludes_itself(self):
        entries = m.parse_manifest((ROOT / m.MANIFEST).read_text(encoding="utf-8"))
        self.assertNotIn(m.MANIFEST, entries)
        self.assertNotIn(m.SIGNATURE, entries)
        self.assertIn("ao3_codec.py", entries)


if __name__ == "__main__":
    unittest.main()
