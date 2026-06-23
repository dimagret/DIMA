import json
import os
import shutil
import tempfile
import unittest
from hashlib import sha256
from pathlib import Path
from unittest import mock

from hermesops import process_io
from hermesops.process_engine import run_process
from tests.test_process_engine import ProcessScenario, base_event, new_request


def file_hashes(workspace: Path) -> dict[str, str]:
    return {
        path.name: sha256(path.read_bytes()).hexdigest()
        for path in sorted(workspace.iterdir())
    }


class ProcessIoTests(unittest.TestCase):
    def test_workspace_extra_file_is_rejected(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        (scenario.base / scenario.workspace / "extra.txt").write_text("x", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "workspace_integrity_error"):
            scenario.run(
                base_event(
                    "evt-0002",
                    "owner_approved",
                    {"approval_id": "approval-lead-0001-001"},
                )
            )

    def test_workspace_symlink_is_rejected(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        os.symlink(
            scenario.base / scenario.workspace / "PROCESS_STATE.json",
            scenario.base / scenario.workspace / "linked",
        )

        with self.assertRaisesRegex(ValueError, "workspace_integrity_error"):
            scenario.run(
                base_event(
                    "evt-0002",
                    "owner_approved",
                    {"approval_id": "approval-lead-0001-001"},
                )
            )

    def test_path_traversal_is_rejected(self):
        scenario = ProcessScenario.create()
        with self.assertRaisesRegex(ValueError, "path traversal"):
            with process_io.repository_cwd(scenario.base):
                run_process(
                    "../tenant",
                    scenario.event_path,
                    scenario.workspace,
                )

    def test_write_outside_workspace_is_impossible(self):
        scenario = ProcessScenario.create()
        outside = scenario.base / "outside"
        with self.assertRaises(ValueError):
            with process_io.repository_cwd(scenario.base):
                process_io.assert_workspace_output_path(outside / "PROCESS_STATE.json", scenario.base / scenario.workspace)

    def test_fcntl_lock_blocks_second_holder(self):
        scenario = ProcessScenario.create()
        workspace = scenario.base / scenario.workspace
        workspace.parent.mkdir(parents=True, exist_ok=True)
        lock = process_io.process_lock(workspace)

        with lock:
            with self.assertRaisesRegex(ValueError, "process_locked"):
                with process_io.process_lock(workspace):
                    pass

    def test_lock_released_after_exception(self):
        scenario = ProcessScenario.create()
        workspace = scenario.base / scenario.workspace
        workspace.parent.mkdir(parents=True, exist_ok=True)

        with self.assertRaises(RuntimeError):
            with process_io.process_lock(workspace):
                raise RuntimeError("boom")
        with process_io.process_lock(workspace):
            acquired = True

        self.assertTrue(acquired)

    def test_stale_lock_file_does_not_block(self):
        scenario = ProcessScenario.create()
        workspace = scenario.base / scenario.workspace
        lock_path = process_io.lock_path_for_workspace(workspace)
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path.write_text("stale", encoding="utf-8")

        with process_io.process_lock(workspace):
            acquired = True

        self.assertTrue(acquired)

    def test_snapshot_creates_exactly_four_files(self):
        scenario = ProcessScenario.create()

        scenario.run(new_request())

        self.assertEqual(
            sorted(path.name for path in (scenario.base / scenario.workspace).iterdir()),
            sorted(process_io.OUTPUT_FILES),
        )

    def test_failure_during_second_output_write_leaves_old_snapshot_unchanged(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request(budget=""))
        before = file_hashes(scenario.base / scenario.workspace)

        with mock.patch.object(process_io, "_test_failure_point", return_value="second_output_write"):
            with self.assertRaisesRegex(OSError, "forced test failure"):
                scenario.run(
                    base_event(
                        "evt-0002",
                        "client_answer",
                        {
                            "response_type": "provide_info",
                            "fields": {"budget": "1000"},
                        },
                    )
                )

        self.assertEqual(before, file_hashes(scenario.base / scenario.workspace))

    def test_failure_during_directory_swap_restores_old_snapshot(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request(budget=""))
        before = file_hashes(scenario.base / scenario.workspace)

        with mock.patch.object(process_io, "_test_failure_point", return_value="after_backup_replace"):
            with self.assertRaisesRegex(OSError, "forced test failure"):
                scenario.run(
                    base_event(
                        "evt-0002",
                        "client_answer",
                        {
                            "response_type": "provide_info",
                            "fields": {"budget": "1000"},
                        },
                    )
                )

        self.assertEqual(before, file_hashes(scenario.base / scenario.workspace))

    def test_same_event_duplicate_leaves_all_hashes_unchanged(self):
        scenario = ProcessScenario.create()
        event = new_request()
        scenario.run(event)
        before = file_hashes(scenario.base / scenario.workspace)

        scenario.run(event)

        self.assertEqual(before, file_hashes(scenario.base / scenario.workspace))

    def test_workspace_rejects_directories_and_hidden_files(self):
        scenario = ProcessScenario.create()
        scenario.run(new_request())
        (scenario.base / scenario.workspace / ".hidden").write_text("x", encoding="utf-8")

        with self.assertRaisesRegex(ValueError, "workspace_integrity_error"):
            scenario.run(
                base_event(
                    "evt-0002",
                    "owner_approved",
                    {"approval_id": "approval-lead-0001-001"},
                )
            )
        (scenario.base / scenario.workspace / ".hidden").unlink()
        (scenario.base / scenario.workspace / "nested").mkdir()

        with self.assertRaisesRegex(ValueError, "workspace_integrity_error"):
            scenario.run(
                base_event(
                    "evt-0002",
                    "owner_approved",
                    {"approval_id": "approval-lead-0001-001"},
                )
            )

    def tearDown(self):
        # ProcessScenario uses mkdtemp so failed tests can still inspect state during
        # a single test. Clean old directories that are no longer needed.
        temp_root = Path(tempfile.gettempdir())
        for candidate in temp_root.glob("tmp*"):
            if (candidate / ".git").exists() and (candidate / "runtime").exists():
                shutil.rmtree(candidate, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
