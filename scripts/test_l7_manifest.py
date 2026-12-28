"""Exercise reviewed-candidate checks without package builds."""

import unittest
from pathlib import Path
from unittest.mock import patch

import l7_manifest as candidate


class ReviewedInputs(unittest.TestCase):
    def test_wrong_revision_dirty_and_ignored_files(self):
        sha = "a" * 40
        for answers in [["b" * 40], [sha, "?? extra"], [sha, "", "ignored.py"]]:
            with patch.object(candidate, "git", side_effect=answers), self.assertRaises(ValueError):
                candidate.inventory(Path("."), sha)

    def test_missing_dashboard_input(self):
        sha = "a" * 40
        with (
            patch.object(candidate, "git", side_effect=[sha, "", "", "scripts/check_runtime.py"]),
            patch.object(candidate, "digest", return_value="unused"),
            patch.object(candidate, "locked_inventory", return_value=({"cli": "0.2.1"}, {}, {}, "")),
            self.assertRaisesRegex(ValueError, "Missing reviewed"),
        ):
            candidate.inventory(Path("."), sha)


if __name__ == "__main__":
    unittest.main()
