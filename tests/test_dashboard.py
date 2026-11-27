import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from aura.config import Config
from aura.dashboard import ACTIVE, Dashboard, Server
from aura.models import Plan, Step


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = Config.load(
            workspace=self.root / "workspace", state_dir=self.root / "state", offline=True
        )
        self.app = Dashboard(self.config, self.root / "settings.json")
        self.addCleanup(self.app.close)

    def wait_job(self, identifier, status=None):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            job = next(job for job in self.app.snapshot() if job["id"] == identifier)
            if job["status"] == status if status else job["status"] not in ACTIVE:
                return job
            time.sleep(0.01)
        self.fail("Job did not reach the expected state: " + str(job))

    def submit(self, tool="files.write", arguments=None, **options):
        plan = Plan(
            "Create note",
            (Step("save", tool, arguments or {"path": "note.md", "content": "Hello"}),),
        )
        return self.app.submit("Create note", plan.as_dict(), **options)["id"]

    def test_guided_workflow_records_progress_and_history(self):
        job = self.wait_job(self.submit())
        self.assertEqual(job["status"], "completed")
        self.assertEqual((self.config.workspace / "note.md").read_text(), "Hello")
        self.assertEqual(
            [event["status"] for event in job["events"]],
            ["running", "step_started", "step_completed", "completed"],
        )
        self.assertEqual(self.app.assistant.store.run_details(job["run_id"])["status"], "completed")

    def test_preview_runs_original_full_content(self):
        content = "x" * 20000
        preview = self.wait_job(
            self.submit(arguments={"path": "note.md", "content": content}, preview=True)
        )
        self.assertEqual(preview["status"], "ready")
        self.assertFalse((self.config.workspace / "note.md").exists())
        self.assertIn("Display shortened", preview["plan"]["steps"][0]["arguments"]["content"])
        job = self.wait_job(self.app.submit(preview_id=preview["id"])["id"])
        self.assertEqual(job["status"], "completed")
        self.assertEqual((self.config.workspace / "note.md").read_text(), content)

    def test_approval_decline_protects_existing_file(self):
        self.app.assistant.files.write("note.md", "Original")
        identifier = self.submit(
            arguments={"path": "note.md", "content": "Changed", "overwrite": True}
        )
        job = self.wait_job(identifier, "awaiting_approval")
        with self.assertRaises(RuntimeError):
            self.submit()
        with self.assertRaises(ValueError):
            self.app.approve(identifier, "stale", True)
        self.app.approve(identifier, job["approval"]["id"], False)
        self.assertEqual(self.wait_job(identifier)["status"], "denied")
        self.assertEqual((self.config.workspace / "note.md").read_text(), "Original")

    def test_approval_and_cancel_release_waiting_worker(self):
        self.app.assistant.files.write("note.md", "Original")
        identifier = self.submit(
            arguments={"path": "note.md", "content": "Changed", "overwrite": True}
        )
        job = self.wait_job(identifier, "awaiting_approval")
        self.app.approve(identifier, job["approval"]["id"], True)
        self.assertEqual(self.wait_job(identifier)["status"], "completed")
        self.assertEqual(len(self.app.assistant.store.checkpoints()), 1)
        identifier = self.submit(
            arguments={"path": "note.md", "content": "Never", "overwrite": True}
        )
        self.wait_job(identifier, "awaiting_approval")
        self.app.cancel(identifier)
        self.assertEqual(self.wait_job(identifier)["status"], "cancelled")
        self.assertEqual((self.config.workspace / "note.md").read_text(), "Changed")

    def test_shutdown_declines_pending_action(self):
        self.app.assistant.files.write("note.md", "Original")
        identifier = self.submit(
            arguments={"path": "note.md", "content": "Never", "overwrite": True}
        )
        self.wait_job(identifier, "awaiting_approval")
        self.app.close()
        self.assertEqual(self.wait_job(identifier)["status"], "cancelled")
        with self.assertRaises(RuntimeError):
            self.submit()

    def test_options_are_strictly_validated(self):
        for options in (
            {"resume": True},
            {"listen": "yes"},
            {"preview": 1},
            {"listen": True, "resume": "id"},
            {"preview_id": 42},
            {"listen": True, "plan": {}},
        ):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.app.submit("test", **options)

    def test_snapshot_redacts_upload_and_memory_is_bounded(self):
        import base64

        payload = base64.b64encode(b"uploaded").decode()
        job = self.wait_job(self.submit("files.import", {"path": "upload.txt", "data": payload}))
        self.assertNotIn(payload, json.dumps(job))
        self.assertIn(payload, json.dumps(self.app.assistant.store.run_details(job["run_id"])))
        for _ in range(22):
            self.wait_job(self.app.submit("list tasks")["id"])
        self.assertEqual(len(self.app.jobs), 20)
        self.assertEqual(len(self.app.assistant.store.recent_runs(50)), 23)

    def test_settings_persist_and_restart_reminders(self):
        with patch("aura.dashboard.ReminderMonitor") as monitor:
            self.app.save_settings({"user_name": "Alex", "reminders_enabled": True})
            monitor.return_value.start.assert_called_once()
            self.app.save_settings({"user_name": "Sam"})
            self.assertEqual(monitor.return_value.start.call_count, 2)
            loaded = Config.load(self.root / "settings.json")
            self.assertEqual(loaded.user_name, "Sam")
            self.assertTrue(loaded.reminders_enabled)
            self.app.reminders(False)
            self.assertIsNone(self.app.monitor)
        for invalid in ({"reminders_enabled": 1}, {"user_name": "x" * 81}, {"microphone": -1}):
            with self.assertRaises(ValueError):
                self.app.save_settings(invalid)


class DashboardHTTPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.app = Dashboard(
            Config(workspace=root / "work", state_dir=root / "state", offline=True),
            root / "config.json",
        )
        self.server = Server(("127.0.0.1", 0), self.app)
        self.thread = threading.Thread(
            target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True
        )
        self.thread.start()
        self.addCleanup(self.close)

    def close(self):
        self.server.shutdown()
        self.app.close()
        self.server.server_close()
        self.thread.join(2)

    def request(self, path, body=None, headers=None):
        headers = {"X-Aura-Token": self.server.token, **(headers or {})}
        request = Request(
            self.server.origin + path,
            headers=headers,
            data=json.dumps(body).encode() if body is not None else None,
        )
        try:
            response = urlopen(request, timeout=3)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.read(), response.headers

    def test_api_requires_token_origin_and_loopback_host(self):
        for headers in (
            {"X-Aura-Token": ""},
            {"Origin": "http://evil.test"},
            {"Host": "evil.test"},
        ):
            self.assertEqual(self.request("/api/tasks", headers=headers)[0], 403)
        self.assertEqual(self.request("/api/tasks")[0], 200)
        with self.assertRaises(ValueError):
            Server(("0.0.0.0", 0), self.app)

    def test_assets_have_token_and_security_headers(self):
        code, html, headers = self.request("/")
        self.assertEqual(code, 200)
        self.assertIn(self.server.token.encode(), html)
        self.assertNotIn(b"__AURA_TOKEN__", html)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(self.request("/app.js")[0], 200)
        self.assertNotIn(b"@import", self.request("/style.css")[1])
        self.assertEqual(self.request("/../config.py")[0], 404)

    def test_download_and_preview_enforce_workspace(self):
        self.app.assistant.files.write("notes.txt", "Plain text")
        self.assertEqual(self.request("/api/download?path=notes.txt")[1], b"Plain text")
        self.assertEqual(
            json.loads(self.request("/api/file?path=notes.txt")[1])["content"], "Plain text"
        )
        self.assertEqual(self.request("/api/download?path=../secret")[0], 400)

    def test_invalid_post_has_actionable_error(self):
        self.assertEqual(self.request("/api/jobs", {"request": "test", "shell": "run"})[0], 400)
        self.assertEqual(self.request("/api/approve", {"decision": "yes"})[0], 400)
        self.assertEqual(self.request("/api/cancel", {"job_id": "unknown"})[0], 400)
