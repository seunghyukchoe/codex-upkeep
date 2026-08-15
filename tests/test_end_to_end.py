from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/codex-upkeep/scripts"


def run_script(name: str, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / name), *args],
        text=True,
        capture_output=True,
        check=False,
        env=env,
    )


class CodexFixture:
    def __init__(self, root: Path, pinned: bool = False):
        self.root = root
        self.codex_home = root / ".codex"
        self.codex_home.mkdir()
        self.sessions = self.codex_home / "sessions/2026/07/03"
        self.sessions.mkdir(parents=True)
        self.db = self.codex_home / "state_5.sqlite"
        self.primary_id = "00000000-0000-4000-8000-000000000001"
        self.worker_id = "00000000-0000-4000-8000-000000000002"
        self._write_rollout(self.primary_id, primary=True)
        self._write_rollout(self.worker_id, primary=False)
        self._write_db(pinned)

    def rollout_path(self, thread_id: str) -> Path:
        return self.sessions / f"rollout-2026-07-03T12-00-00-{thread_id}.jsonl"

    def _write_rollout(self, thread_id: str, primary: bool) -> None:
        path = self.rollout_path(thread_id)
        events = [
            {
                "type": "response_item",
                "payload": {
                    "type": "message",
                    "role": "user",
                    "content": [
                        {
                            "type": "input_text",
                            "text": (
                                "Optimize the demo and use sk-abcdefghijklmnopqrstuvwxyz safely."
                                if primary
                                else "Inspect the rendering worker lane."
                            ),
                        }
                    ],
                },
            },
            {
                "type": "response_item",
                "payload": {
                    "type": "function_call",
                    "name": "exec_command",
                    "arguments": '{"cwd":"/Users/example/project"}',
                },
            },
            {
                "type": "event_msg",
                "payload": {
                    "type": "task_complete",
                    "last_agent_message": "Implemented the verified project change."
                    if primary
                    else "Worker finished.",
                },
            },
        ]
        path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")

    def _write_db(self, pinned: bool) -> None:
        connection = sqlite3.connect(self.db)
        connection.executescript(
            """
            CREATE TABLE threads (
                id TEXT PRIMARY KEY,
                rollout_path TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                updated_at INTEGER NOT NULL,
                source TEXT NOT NULL,
                cwd TEXT NOT NULL,
                title TEXT NOT NULL,
                first_user_message TEXT NOT NULL DEFAULT '',
                preview TEXT NOT NULL DEFAULT '',
                tokens_used INTEGER NOT NULL DEFAULT 0,
                archived INTEGER NOT NULL DEFAULT 0,
                is_pinned INTEGER NOT NULL DEFAULT 0,
                thread_source TEXT,
                agent_nickname TEXT,
                agent_role TEXT,
                agent_path TEXT
            );
            CREATE TABLE thread_spawn_edges (
                parent_thread_id TEXT NOT NULL,
                child_thread_id TEXT NOT NULL PRIMARY KEY,
                status TEXT NOT NULL
            );
            """
        )
        created = 1783066800  # 2026-07-03 in every practical CI timezone
        connection.execute(
            "INSERT INTO threads VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                self.primary_id,
                str(self.rollout_path(self.primary_id)),
                created,
                created,
                "cli",
                "/Users/example/project",
                "Primary fixture task",
                "Optimize the demo",
                "Optimize",
                100,
                0,
                int(pinned),
                "cli",
                None,
                None,
                None,
            ),
        )
        connection.execute(
            "INSERT INTO threads VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                self.worker_id,
                str(self.rollout_path(self.worker_id)),
                created + 1,
                created + 1,
                '{"subagent":{}}',
                "/Users/example/project",
                "Worker fixture task",
                "Inspect worker lane",
                "Inspect",
                50,
                0,
                0,
                "subagent",
                "worker",
                "reviewer",
                "/root/reviewer",
            ),
        )
        connection.execute(
            "INSERT INTO thread_spawn_edges VALUES (?,?,?)",
            (self.primary_id, self.worker_id, "completed"),
        )
        connection.commit()
        connection.close()


class EndToEndTests(unittest.TestCase):
    def test_build_and_verify_archive(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            fixture = CodexFixture(Path(temp))
            archive = Path(temp) / "recall"
            build = run_script(
                "build_recall_archive.py",
                "--month",
                "2026-07",
                "--output",
                str(archive),
                "--codex-home",
                str(fixture.codex_home),
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            stats = json.loads((archive / "statistics.json").read_text())
            self.assertEqual(stats["thread_count"], 2)
            self.assertEqual(stats["category_counts"], {"primary": 1, "subagent": 1})
            self.assertNotIn("\r\n", (archive / "deletion-manifest.tsv").read_text())
            catalog = (archive / "thread-catalog.jsonl").read_text()
            self.assertIn("[REDACTED]", catalog)
            self.assertNotIn("sk-abcdefghijklmnopqrstuvwxyz", catalog)

            verify = run_script(
                "verify_recall_archive.py",
                str(archive),
                "--phase",
                "pre-prune",
                "--codex-home",
                str(fixture.codex_home),
            )
            self.assertEqual(verify.returncode, 0, verify.stderr)
            receipt = json.loads((archive / "verification.json").read_text())
            self.assertTrue(receipt["verified"])
            self.assertTrue(receipt["prune_eligible"])
            self.assertEqual(receipt["checked_rollout_files"], 2)

    def test_changed_rollout_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            fixture = CodexFixture(Path(temp))
            archive = Path(temp) / "recall"
            build = run_script(
                "build_recall_archive.py",
                "--month",
                "2026-07",
                "--output",
                str(archive),
                "--codex-home",
                str(fixture.codex_home),
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            with fixture.rollout_path(fixture.primary_id).open("a", encoding="utf-8") as handle:
                handle.write("{}\n")
            verify = run_script(
                "verify_recall_archive.py",
                str(archive),
                "--codex-home",
                str(fixture.codex_home),
                "--no-write",
            )
            self.assertEqual(verify.returncode, 2)
            self.assertIn("changed after archive build", verify.stdout)

    def test_pinned_thread_blocks_prune(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            fixture = CodexFixture(Path(temp), pinned=True)
            archive = Path(temp) / "recall"
            build = run_script(
                "build_recall_archive.py",
                "--month",
                "2026-07",
                "--output",
                str(archive),
                "--codex-home",
                str(fixture.codex_home),
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            verify = run_script(
                "verify_recall_archive.py",
                str(archive),
                "--codex-home",
                str(fixture.codex_home),
            )
            self.assertEqual(verify.returncode, 0, verify.stderr)
            receipt = json.loads((archive / "verification.json").read_text())
            self.assertTrue(receipt["verified"])
            self.assertFalse(receipt["prune_eligible"])
            self.assertIn("pinned", receipt["blockers"][0])

    def test_current_thread_blocks_prune(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            fixture = CodexFixture(Path(temp))
            archive = Path(temp) / "recall"
            build = run_script(
                "build_recall_archive.py",
                "--month",
                "2026-07",
                "--output",
                str(archive),
                "--codex-home",
                str(fixture.codex_home),
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            env = os.environ.copy()
            env["CODEX_THREAD_ID"] = fixture.primary_id
            verify = run_script(
                "verify_recall_archive.py",
                str(archive),
                "--codex-home",
                str(fixture.codex_home),
                env=env,
            )
            self.assertEqual(verify.returncode, 0, verify.stderr)
            receipt = json.loads((archive / "verification.json").read_text())
            self.assertFalse(receipt["prune_eligible"])
            self.assertIn("current", receipt["blockers"][0])

    def test_thread_pinned_after_build_blocks_prune(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            fixture = CodexFixture(Path(temp))
            archive = Path(temp) / "recall"
            build = run_script(
                "build_recall_archive.py",
                "--month",
                "2026-07",
                "--output",
                str(archive),
                "--codex-home",
                str(fixture.codex_home),
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            connection = sqlite3.connect(fixture.db)
            connection.execute("UPDATE threads SET is_pinned=1 WHERE id=?", (fixture.primary_id,))
            connection.commit()
            connection.close()
            verify = run_script(
                "verify_recall_archive.py",
                str(archive),
                "--codex-home",
                str(fixture.codex_home),
            )
            self.assertEqual(verify.returncode, 0, verify.stderr)
            receipt = json.loads((archive / "verification.json").read_text())
            self.assertFalse(receipt["prune_eligible"])
            self.assertIn("pinned", receipt["blockers"][0])

    def test_audit_omits_titles_and_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            fixture = CodexFixture(Path(temp))
            audit = run_script(
                "audit_codex_storage.py",
                "--month",
                "2026-07",
                "--json",
                "--codex-home",
                str(fixture.codex_home),
            )
            self.assertEqual(audit.returncode, 0, audit.stderr)
            self.assertNotIn("Primary fixture task", audit.stdout)
            self.assertNotIn(fixture.primary_id, audit.stdout)
            report = json.loads(audit.stdout)
            self.assertEqual(report["thread_count"], 2)

    def test_prune_preview_uses_exact_verified_ids(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            fixture = CodexFixture(Path(temp))
            archive = Path(temp) / "recall"
            build = run_script(
                "build_recall_archive.py",
                "--month",
                "2026-07",
                "--output",
                str(archive),
                "--codex-home",
                str(fixture.codex_home),
            )
            self.assertEqual(build.returncode, 0, build.stderr)
            verify = run_script(
                "verify_recall_archive.py",
                str(archive),
                "--codex-home",
                str(fixture.codex_home),
            )
            self.assertEqual(verify.returncode, 0, verify.stderr)

            backend_log = Path(temp) / "backend.log"
            backend = Path(temp) / "codex-sessions"
            backend.write_text(
                "#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$CODEX_UPKEEP_TEST_LOG\"\nprintf '{}\\n'\n",
                encoding="utf-8",
            )
            backend.chmod(0o755)
            env = os.environ.copy()
            env["CODEX_UPKEEP_TEST_LOG"] = str(backend_log)
            preview = run_script(
                "prune_verified_sessions.py",
                str(archive),
                "--codex-home",
                str(fixture.codex_home),
                "--backend",
                str(backend),
                env=env,
            )
            self.assertEqual(preview.returncode, 0, preview.stderr)
            command = backend_log.read_text(encoding="utf-8")
            self.assertIn("plan-delete", command)
            self.assertIn(fixture.primary_id, command)
            self.assertIn(fixture.worker_id, command)
            self.assertNotIn("--yes", command)


if __name__ == "__main__":
    unittest.main()
