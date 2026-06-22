import hashlib
import json
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path

from hermesops.provisioner import provision_tenant
from tests.test_validation import VALID_BUSINESS, VALID_PLAYBOOK


EXPECTED_FILES = {
    "SOUL.md",
    "AGENTS.md",
    "BUSINESS_PROFILE.json",
    "PLAYBOOK.json",
    "INSTALL_MANIFEST.json",
}
EXPECTED_HASHED_FILES = EXPECTED_FILES - {"INSTALL_MANIFEST.json"}


def write_inputs(base: Path) -> tuple[Path, Path]:
    business_path = base / "business.json"
    playbook_path = base / "playbook.json"
    business_path.write_text(
        json.dumps(VALID_BUSINESS, ensure_ascii=True, sort_keys=True),
        encoding="utf-8",
    )
    playbook_path.write_text(
        json.dumps(VALID_PLAYBOOK, ensure_ascii=True, sort_keys=True),
        encoding="utf-8",
    )
    return business_path, playbook_path


def tree_digest(path: Path) -> str:
    digest = hashlib.sha256()
    for file_path in sorted(p for p in path.iterdir() if p.is_file()):
        digest.update(file_path.name.encode("utf-8"))
        digest.update(file_path.read_bytes())
    return digest.hexdigest()


class ProvisionerTests(unittest.TestCase):
    def test_provision_creates_exactly_expected_files(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            business_path, playbook_path = write_inputs(base)
            output_path = Path("tenant")

            with chdir(base):
                manifest = provision_tenant(business_path, playbook_path, output_path)

            generated_dir = base / output_path
            self.assertEqual({path.name for path in generated_dir.iterdir()}, EXPECTED_FILES)
            self.assertEqual(manifest["tenant_id"], "demo-service")
            self.assertEqual(manifest["platform_version"], "0.1.0")
            self.assertEqual(set(manifest["generated_files"].keys()), EXPECTED_HASHED_FILES)
            self.assertEqual(
                manifest["source_paths"],
                {
                    "business": str(business_path),
                    "playbook": str(playbook_path),
                },
            )

    def test_repeated_provision_is_deterministic(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            business_path, playbook_path = write_inputs(base)
            output_path = Path("tenant")

            with chdir(base):
                provision_tenant(business_path, playbook_path, output_path)
                first_digest = tree_digest(output_path)
                first_manifest = (output_path / "INSTALL_MANIFEST.json").read_text(
                    encoding="utf-8"
                )
                provision_tenant(business_path, playbook_path, output_path)
                second_digest = tree_digest(output_path)
                second_manifest = (output_path / "INSTALL_MANIFEST.json").read_text(
                    encoding="utf-8"
                )

            self.assertEqual(first_digest, second_digest)
            self.assertEqual(first_manifest, second_manifest)

    def test_provision_does_not_write_outside_output(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            base = Path(temp_dir)
            business_path, playbook_path = write_inputs(base)
            output_path = Path("tenant")
            outside = base / "outside.txt"

            with chdir(base):
                provision_tenant(business_path, playbook_path, output_path)

            self.assertFalse(outside.exists())
            generated_dir = base / output_path
            self.assertEqual({path.name for path in generated_dir.iterdir()}, EXPECTED_FILES)


if __name__ == "__main__":
    unittest.main()
