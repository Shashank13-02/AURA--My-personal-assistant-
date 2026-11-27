import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from aura.app import Assistant
from aura.config import Config
from aura.store import Store
from aura.tools.files import FileAgent
from aura.tools.productivity import ProductivityAgent, ReminderMonitor, parse_time


class ProductivityTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.config = Config.load(workspace=root / "work", state_dir=root / "state", offline=True)
        self.store = Store(self.config.state_dir)
        self.files = FileAgent(self.config.workspace, self.config.state_dir, self.store)
        self.agent = ProductivityAgent(self.store, self.files)

    def test_task_persistence_and_completion(self):
        task = self.agent.add_task("Prepare report", due="2026-11-20", priority="high")
        reopened = ProductivityAgent(Store(self.config.state_dir), self.files)
        self.assertEqual(reopened.list_tasks()["tasks"][0]["title"], "Prepare report")
        reopened.complete_task(task["id"])
        self.assertEqual(reopened.list_tasks()["tasks"], [])
        self.assertEqual(len(reopened.list_tasks(include_completed=True)["tasks"]), 1)

    def test_deadline_and_timezone_validation(self):
        self.assertEqual(parse_time("2026-11-20", deadline=True).hour, 23)
        first = parse_time("2026-11-20T09:00:00+05:30")
        second = parse_time("2026-11-20T03:30:00Z")
        self.assertEqual(first.timestamp(), second.timestamp())
        with self.assertRaises(ValueError):
            self.agent.add_event("Meeting", "2026-11-20")
        with self.assertRaises(ValueError):
            self.agent.add_task("Report", "not a date")

    def test_invalid_priority_and_unknown_task(self):
        with self.assertRaises(ValueError):
            self.agent.add_task("Report", priority="urgent")
        with self.assertRaises(ValueError):
            self.agent.complete_task("unknown")

    def test_calendar_export_escapes_injection_and_folds_utf8(self):
        self.agent.add_event(
            "Meeting\nEND:VEVENT\nInjected, title; " + "हिंदी" * 30, "2026-11-20T09:00:00+05:30"
        )
        self.agent.add_task("Report", "2026-11-19")
        self.agent.export_calendar("calendar/test.ics")
        raw = (self.config.workspace / "calendar/test.ics").read_bytes()
        lines = raw.split(b"\r\n")
        self.assertTrue(all(len(line) <= 75 for line in lines))
        self.assertEqual(lines.count(b"BEGIN:VEVENT"), 1)
        self.assertEqual(lines.count(b"END:VEVENT"), 1)
        self.assertIn(b"DTSTART:20261120T033000Z", lines)
        self.assertIn(b"BEGIN:VTODO", lines)
        raw.decode("utf-8")
        with self.assertRaises(FileExistsError):
            self.agent.export_calendar("calendar/test.ics")

    def test_reminders_fire_once_and_skip_completed_tasks(self):
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        self.agent.add_reminder("Due now", past)
        completed = self.agent.add_reminder("Completed", past)
        self.agent.complete_task(completed["id"])
        messages = []
        monitor = ReminderMonitor(self.agent, messages.append)
        monitor.tick()
        monitor.tick()
        self.assertEqual(len(messages), 1)
        self.assertIn("Due now", messages[0])

    def test_failed_notification_can_be_retried(self):
        self.agent.add_reminder(
            "Due now", (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        )

        def fail(message):
            raise RuntimeError("display failed")

        with self.assertRaises(RuntimeError):
            ReminderMonitor(self.agent, fail).tick()
        self.assertEqual(len(self.agent.due_reminders()), 1)

    def test_briefing_lists_only_upcoming_events(self):
        now = datetime.now(timezone.utc)
        self.agent.add_event("Upcoming", (now + timedelta(hours=1)).isoformat())
        self.agent.add_event("Past", (now - timedelta(days=1)).isoformat())
        self.agent.add_task("Overdue", (now - timedelta(days=1)).isoformat())
        result = self.agent.briefing()
        self.assertEqual(len(result["events"]), 1)
        self.assertEqual(len(result["overdue"]), 1)

    def test_offline_productivity_workflow(self):
        assistant = Assistant(self.config)
        answer = assistant.run(
            "add task Prepare report due 2026-11-20 then export calendar to calendar/deadlines.ics"
        )
        self.assertIn("completed", answer)
        self.assertTrue((self.config.workspace / "calendar/deadlines.ics").is_file())
