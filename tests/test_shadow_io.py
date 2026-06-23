import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from hermesops.process_io import repository_cwd
from tests.test_process_engine import ProcessScenario, new_request


class ShadowIoTests(unittest.TestCase):
    def test_atomic_event_write_preserves_existing_file_on_conflict_and_failure(self):
        from hermesops import shadow_io

        scenario = ProcessScenario.create()
        target = scenario.base / "runtime/shadow-events/decision-0001.json"
        first = b'{"event_id":"owner-decision-0001"}\n'
        shadow_io.atomic_write_file(target, first)
        before = target.read_bytes()

        result = shadow_io.atomic_write_file(target, first)

        self.assertEqual(result, "duplicate_decision_ignored")
        self.assertEqual(before, target.read_bytes())
        with self.assertRaisesRegex(ValueError, "decision_id_conflict"):
            shadow_io.atomic_write_file(target, b'{"event_id":"different"}\n')
        self.assertEqual(before, target.read_bytes())
        with mock.patch.object(shadow_io, "_test_failure_point", return_value="before_replace"):
            with self.assertRaisesRegex(OSError, "forced test failure"):
                shadow_io.atomic_write_file(scenario.base / "runtime/shadow-events/new.json", first)
        self.assertFalse((scenario.base / "runtime/shadow-events/new.json").exists())

    def test_preview_output_rejects_bad_existing_shape(self):
        from hermesops import shadow_io

        scenario = ProcessScenario.create()
        output = scenario.base / "runtime/shadow-previews/demo-service/lead-0001"
        output.mkdir(parents=True)
        (output / "extra.txt").write_text("x", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "preview_integrity_error"):
            shadow_io.atomic_write_preview(output, {"OWNER_PREVIEW.json": b"{}\n"})

    def test_path_resolution_rejects_absolute_traversal_and_symlink_components(self):
        from hermesops.shadow_adapter import generate_shadow_preview

        scenario = ProcessScenario.create()
        scenario.run(new_request())
        link = scenario.base / "runtime/link"
        link.symlink_to(scenario.base / scenario.workspace.parent)

        for workspace in ["/tmp/outside", "../outside", "runtime/link/lead-0001"]:
            with self.subTest(workspace=workspace):
                with self.assertRaises(ValueError):
                    with repository_cwd(scenario.base):
                        generate_shadow_preview(workspace, "runtime/shadow-previews/demo-service/lead-0001")

    def tearDown(self):
        temp_root = Path(tempfile.gettempdir())
        for candidate in temp_root.glob("tmp*"):
            if (candidate / ".git").exists() and (candidate / "runtime").exists():
                shutil.rmtree(candidate, ignore_errors=True)
