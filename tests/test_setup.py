import re
import unittest
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"
TEMPLATES_DIR = BASE_DIR / "templates"

LINK_OR_SCRIPT_TAG = re.compile(r"<(?:link|script)\b[^>]*>", re.IGNORECASE)
EXTERNAL_URL = re.compile(r"https?://", re.IGNORECASE)


class TestSetup(unittest.TestCase):
    def test_req_set_01_bootstrap_files_exist(self):
        required_files = [
            STATIC_DIR / "css" / "bootstrap.min.css",
            STATIC_DIR / "js" / "bootstrap.bundle.min.js",
        ]
        missing = [str(p.relative_to(BASE_DIR)) for p in required_files if not p.is_file()]
        self.assertEqual(missing, [], f"Missing offline Bootstrap files: {missing}")

    def test_req_set_01_no_external_urls_in_templates(self):
        if not TEMPLATES_DIR.exists():
            return

        offenders = []
        for path in sorted(TEMPLATES_DIR.rglob("*")):
            if not path.is_file():
                continue
            content = path.read_text(encoding="utf-8")
            for match in LINK_OR_SCRIPT_TAG.finditer(content):
                tag = match.group(0)
                if EXTERNAL_URL.search(tag):
                    offenders.append(f"{path.relative_to(BASE_DIR)}: {tag}")

        self.assertEqual(
            offenders,
            [],
            f"Found external URLs in <link> or <script> tags:\n" + "\n".join(offenders),
        )


if __name__ == "__main__":
    unittest.main()
