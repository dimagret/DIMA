import json
import os
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path

from hermesops.provisioner import provision_tenant
from hermesops.security import assert_safe_output_path, reject_forbidden_keys
from tests.test_validation import VALID_BUSINESS, VALID_PLAYBOOK


class SecurityTests(unittest.TestCase):
    def test_forbidden_secret_key_is_rejected_case_insensitively(self):
        payload = {"nested": {"Api_Key": "not-allowed"}}

        with self.assertRaisesRegex(ValueError, "Api_Key"):
            reject_forbidden_keys(payload)

    def test_forbidden_key_variants_are_rejected(self):
        for key in ("secret_key", "access_token", "apiToken"):
            with self.subTest(key=key):
                with self.assertRaisesRegex(ValueError, key):
                    reject_forbidden_keys({"nested": {key: "not-allowed"}})

    def test_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)

            with self.assertRaisesRegex(ValueError, "path traversal"):
                assert_safe_output_path(base / "../escape")

    def test_absolute_protected_paths_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "protected"):
            assert_safe_output_path(Path.home() / ".hermes" / "tenant")

    def test_absolute_paths_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with self.assertRaisesRegex(ValueError, "absolute"):
                assert_safe_output_path(Path(temp_dir) / "tenant")

    def test_home_expansion_paths_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "home expansion"):
            assert_safe_output_path(Path("~/tenant"))

    def test_symlink_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            outside = base / "outside"
            outside.mkdir()
            link = base / "link"
            os.symlink(outside, link)

            with self.assertRaisesRegex(ValueError, "symlink"):
                assert_safe_output_path(link / "tenant")

    def test_generated_files_do_not_contain_secret_keys(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            business_path = Path("business.json")
            playbook_path = Path("playbook.json")
            output_path = Path("tenant")

            with chdir(base):
                business_path.write_text(json.dumps(VALID_BUSINESS), encoding="utf-8")
                playbook_path.write_text(json.dumps(VALID_PLAYBOOK), encoding="utf-8")
                provision_tenant(business_path, playbook_path, output_path)

                forbidden = ("token", "api_key", "password", "secret", "auth")
                for generated_path in output_path.iterdir():
                    if generated_path.is_file():
                        content = generated_path.read_text(encoding="utf-8").lower()
                        for key in forbidden:
                            self.assertNotIn(key, content, generated_path.name)


if __name__ == "__main__":
    unittest.main()
