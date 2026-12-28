"""Boundary cases for the offline P6 inventory review."""

import unittest

from p6_advisories import classify, ranks


class ReviewTests(unittest.TestCase):
    def outcomes(self, events, versions, ecosystem="PyPI", kind="ECOSYSTEM"):
        row = {
            "ecosystem": ecosystem,
            "locked": versions,
            "explicit": [],
            "listed_count": 0,
            "ranges": [(kind, events)],
        }
        order = ranks([row])
        return [classify(row, version, order) for version in versions]

    def test_fixed_exclusive_last_affected_inclusive(self):
        self.assertEqual(
            self.outcomes(
                [
                    {"introduced": "0"},
                    {"fixed": "1.9"},
                    {"introduced": "1.10"},
                    {"last_affected": "2.0"},
                ],
                ["1.8", "1.9", "1.10", "2.0", "2.1"],
            ),
            ["affected", "no_match", "affected", "affected", "no_match"],
        )

    def test_npm_prerelease(self):
        self.assertEqual(
            self.outcomes(
                [{"introduced": "0"}, {"fixed": "2.0.0"}],
                ["2.0.0-beta.1", "2.0.0"],
                "npm",
                "SEMVER",
            ),
            ["affected", "no_match"],
        )

    def test_unsupported_and_invalid_need_review(self):
        for kind, events in [
            ("GIT", [{"introduced": "0"}]),
            ("ECOSYSTEM", [{"introduced": "invalid"}]),
            ("ECOSYSTEM", [{"fixed": "1.2"}]),
        ]:
            self.assertEqual(self.outcomes(events, ["1.0"], kind=kind), ["review"])

    def test_explicit_version(self):
        row = {"explicit": ["1.0"], "listed_count": 1, "ranges": []}
        self.assertEqual(classify(row, "1.0", {}), "affected")
        self.assertEqual(classify(row, "1.1", {"1.1": 1}), "no_match")


if __name__ == "__main__":
    unittest.main()
