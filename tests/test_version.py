"""The version is stated in one place and echoed consistently elsewhere."""
import re
import unittest
from pathlib import Path

from recruitment import __version__

ROOT = Path(__file__).resolve().parent.parent


class VersionTests(unittest.TestCase):
    def test_semver(self):
        self.assertRegex(__version__, r"^\d+\.\d+\.\d+$")

    def test_changelog_documents_current_version(self):
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn(f"## [{__version__}]", changelog)

    def test_readme_and_ui_show_current_version(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        index = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        self.assertIn(f"Version {__version__}", readme)
        self.assertIn(f"Version {__version__}", index)

    def test_no_stale_version_strings(self):
        # Any "Version x.y.z" mention in the UI/README must be current.
        for rel in ("README.md", "static/index.html"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            for found in re.findall(r"Version (\d+\.\d+\.\d+)", text):
                self.assertEqual(found, __version__, rel)


if __name__ == "__main__":
    unittest.main()
