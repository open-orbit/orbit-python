import json
import unittest
from pathlib import Path

from orbit_sdk import Document, OrbitValidationError, validate


FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


class SdkTests(unittest.TestCase):
    def test_registered_snapshot_and_staging_cases(self):
        cases = ((FIXTURES / "composed-twin", {"core-only.json", "staging-site.json"}),
                 (FIXTURES / "staging-exchange", {"staging-area.json"}))
        for directory, accepted in cases:
            for path in sorted(directory.glob("*.json")):
                with self.subTest(path=path.name):
                    _, errors = validate(path.read_bytes())
                    self.assertEqual(not errors, path.name in accepted)

    def test_readers_preserve_projected_axis_and_lag(self):
        document = Document((FIXTURES / "composed-twin/staging-site.json").read_bytes())
        inspection = document.inspect()
        self.assertEqual(inspection["positions"][0]["eastNorthMetres"], [499996, 4500003])
        self.assertEqual(inspection["precedence"][0]["lagBasis"], "working")
        self.assertEqual(inspection["kindCounts"]["observation"], 2)
        asset = document.resolve("entities", "urn:example:record:crane-pad")
        asset["name"] = "Modified"
        self.assertEqual(document.resolve("entities", asset["id"])["name"], "Crane pad")

    def test_duplicate_keys_and_future_versions_rejected(self):
        for payload in ('{"x":1,"\\u0078":2}', '{"format":"ORBIT-COMPOSED-TWIN","specificationVersion":"0.3.0"}'):
            with self.subTest(payload=payload), self.assertRaises(OrbitValidationError):
                Document(payload)
