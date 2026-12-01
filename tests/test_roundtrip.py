"""Round-trip and tamper tests for the AO3 codec over the benchmark samples."""
import json, math, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import ao3_codec  # noqa: E402

SAMPLES = sorted((ROOT / "bench" / "samples").glob("*.json"))
RESULTS = json.loads((ROOT / "bench" / "results.json").read_text(encoding="utf-8"))


class RoundTrip(unittest.TestCase):
    def test_samples_present(self):
        self.assertGreaterEqual(len(SAMPLES), 6)

    def test_every_sample_round_trips(self):
        for path in SAMPLES:
            with self.subTest(sample=path.name):
                payload = json.loads(path.read_text(encoding="utf-8"))
                env = ao3_codec.build_envelope(payload)
                self.assertTrue(ao3_codec.verify_envelope(env))
                decoded = ao3_codec.decode_carrier(env["carrier"])
                self.assertEqual(decoded, ao3_codec.canonicalize(payload))
                self.assertEqual(json.loads(decoded.decode("utf-8")), payload)
                self.assertEqual(env["L"], math.ceil(4 * env["bytes"] / 3))

    def test_matches_published_results(self):
        published = {r["sample"]: r for r in RESULTS["rows"]}
        for path in SAMPLES:
            with self.subTest(sample=path.name):
                env = ao3_codec.build_envelope(json.loads(path.read_text(encoding="utf-8")))
                row = published[f"bench/samples/{path.name}"]
                self.assertEqual(env["H"], row["input_sha256_H"])
                self.assertEqual(env["bytes"], row["input_canonical_bytes"])
                self.assertEqual(env["L"], row["output_carrier_bytes"])

    def test_spec_s4_fixture_values(self):
        env = ao3_codec.build_envelope(json.loads((ROOT / "bench/samples/01_s4_parity_fixture.json").read_text("utf-8")))
        self.assertEqual((env["bytes"], env["L"]), (98, 131))
        self.assertEqual(env["H"], "2f9a5916cbf1fe643b2e8718556d9bea01ab55ef81ba330ef52bb0d7d4a8894d")


class Tamper(unittest.TestCase):
    def setUp(self):
        payload = json.loads((ROOT / "bench/samples/04_gusf_bounce_back_message.json").read_text("utf-8"))
        self.env = ao3_codec.build_envelope(payload)

    def test_every_single_character_change_is_rejected(self):
        carrier = self.env["carrier"]
        for i in range(len(carrier)):
            swapped = "A" if carrier[i] != "A" else "B"
            bad = dict(self.env, carrier=carrier[:i] + swapped + carrier[i + 1:])
            self.assertFalse(ao3_codec.verify_envelope(bad), f"change at index {i} was accepted")

    def test_wrong_digest_is_rejected(self):
        self.assertFalse(ao3_codec.verify_envelope(dict(self.env, H="0" * 64)))

    def test_wrong_length_is_rejected(self):
        self.assertFalse(ao3_codec.verify_envelope(dict(self.env, L=self.env["L"] + 1)))

    def test_truncated_carrier_is_rejected(self):
        c = self.env["carrier"][:-4]
        self.assertFalse(ao3_codec.verify_envelope(dict(self.env, carrier=c, L=len(c))))


if __name__ == "__main__":
    unittest.main()
