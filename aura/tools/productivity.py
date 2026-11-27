"""Persistent local tasks, reminders, daily briefings and importable calendars."""

import threading
import uuid
from datetime import datetime, timedelta, timezone

from aura.models import Tool
from aura.store import timestamp


def parse_time(value, deadline=False):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Use an ISO date/time, such as 2026-11-20T09:00:00+05:30.")
    value = value.strip()
    if len(value) == 10:
        if not deadline:
            raise ValueError("Calendar events need a time as well as a date.")
        value += "T23:59:59"
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return result.astimezone()


def escape_ical(value):
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", "\n")
        .replace("\r", "\n")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


def fold_ical(line):
    # RFC 5545 folds at 75 octets, without splitting a UTF-8 character.
    lines, current = [], ""
    for character in line:
        if len((current + character).encode("utf-8")) > 75:
            lines.append(current)
            current = " "
        current += character
    lines.append(current)
    return "\r\n".join(lines)


def ical_time(value):
    return datetime.fromisoformat(value).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


class ProductivityAgent:
    def __init__(self, store, files):
        self.store, self.files = store, files

    @staticmethod
    def check_text(title, description):
        if not title.strip() or len(title) > 300 or len(description) > 10000:
            raise ValueError(
                "Use a title of 1-300 characters and description of at most 10,000 characters."
            )

    def add_task(self, title, due="", description="", priority="normal"):
        self.check_text(title, description)
        if priority not in ("low", "normal", "high"):
            raise ValueError("Priority must be low, normal or high.")
        instant = parse_time(due, deadline=True) if due else None
        identifier = uuid.uuid4().hex[:12]
        with self.store.connect() as connection:
            connection.execute(
                "INSERT INTO tasks (id, title, description, priority, due, due_timestamp, created) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    identifier,
                    title,
                    description,
                    priority,
                    instant.isoformat() if instant else "",
                    instant.timestamp() if instant else None,
                    timestamp(),
                ),
            )
        return {
            "message": f"Task saved: {title} [{identifier}]"
            + (f" — due {instant.isoformat()}" if instant else ""),
            "id": identifier,
            "title": title,
            "due": instant.isoformat() if instant else "",
        }

    def list_tasks(self, include_completed=False):
        with self.store.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM tasks WHERE completed=0 OR ? ORDER BY "
                "CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, "
                "due_timestamp IS NULL, due_timestamp, created LIMIT 100",
                (include_completed,),
            ).fetchall()
        tasks = [dict(row) for row in rows]
        message = "\n".join(
            f"[{row['id']}] {'done' if row['completed'] else row['priority']}: {row['title']}"
            + (f" — due {row['due']}" if row["due"] else "")
            for row in tasks
        )
        return {"message": message or "No matching tasks.", "tasks": tasks}

    def complete_task(self, id):
        with self.store.connect() as connection:
            result = connection.execute("UPDATE tasks SET completed=1 WHERE id=?", (id,))
            if result.rowcount != 1:
                raise ValueError("Unknown task id.")
        return {"message": f"Task {id} marked complete.", "id": id}

    def add_reminder(self, title, due):
        result = self.add_task(title, due=due)
        result["message"] += ". Enable --reminders to receive due alerts while AURA is running."
        return result

    def due_reminders(self, now=None):
        instant = now or datetime.now().astimezone()
        with self.store.connect() as connection:
            rows = connection.execute(
                "SELECT id, title, due FROM tasks WHERE completed=0 AND notified IS NULL "
                "AND due_timestamp <= ? ORDER BY due_timestamp LIMIT 20",
                (instant.timestamp(),),
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_notified(self, id):
        with self.store.connect() as connection:
            connection.execute("UPDATE tasks SET notified=? WHERE id=?", (timestamp(), id))

    def add_event(self, title, start, duration_minutes=60, description=""):
        self.check_text(title, description)
        if type(duration_minutes) is not int or not 1 <= duration_minutes <= 1440:
            raise ValueError("Event duration must be 1-1440 minutes.")
        instant, identifier = parse_time(start), uuid.uuid4().hex[:12]
        end = instant + timedelta(minutes=duration_minutes)
        with self.store.connect() as connection:
            connection.execute(
                "INSERT INTO calendar_events VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    identifier,
                    title,
                    description,
                    instant.isoformat(),
                    end.isoformat(),
                    instant.timestamp(),
                    timestamp(),
                ),
            )
        return {
            "message": f"Local calendar event saved: {title} "
            f"at {instant.isoformat()} [{identifier}].",
            "id": identifier,
            "start": instant.isoformat(),
            "end": end.isoformat(),
        }

    def list_events(self):
        with self.store.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM calendar_events ORDER BY start_timestamp LIMIT 100"
            ).fetchall()
        events = [dict(row) for row in rows]
        return {
            "message": "\n".join(f"[{row['id']}] {row['start']}: {row['title']}" for row in events)
            or "No local calendar events.",
            "events": events,
        }

    def export_calendar(self, path="calendar/aura.ics"):
        lines = [
            "BEGIN:VCALENDAR",
            "VERSION:2.0",
            "PRODID:-//AURA//Local Personal Calendar//EN",
            "CALSCALE:GREGORIAN",
        ]
        events, tasks = (
            self.list_events()["events"],
            self.list_tasks(include_completed=True)["tasks"],
        )
        now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        for event in events:
            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:{event['id']}@aura.local",
                    f"DTSTAMP:{now}",
                    "DTSTART:" + ical_time(event["start"]),
                    "DTEND:" + ical_time(event["end"]),
                    "SUMMARY:" + escape_ical(event["title"]),
                    "DESCRIPTION:" + escape_ical(event["description"]),
                    "END:VEVENT",
                ]
            )
        for task in tasks:
            lines.extend(
                [
                    "BEGIN:VTODO",
                    f"UID:{task['id']}@aura.local",
                    f"DTSTAMP:{now}",
                    "SUMMARY:" + escape_ical(task["title"]),
                    "DESCRIPTION:" + escape_ical(task["description"]),
                    "STATUS:" + ("COMPLETED" if task["completed"] else "NEEDS-ACTION"),
                ]
            )
            if task["due"]:
                lines.append("DUE:" + ical_time(task["due"]))
            lines.append("END:VTODO")
        lines.append("END:VCALENDAR")
        content = "\r\n".join(fold_ical(line) for line in lines) + "\r\n"
        result = self.files.write(path, content)
        result["message"] += (
            f" Exported {len(events)} events and {len(tasks)} tasks for calendar import."
        )
        return result

    def briefing(self):
        now = datetime.now().astimezone()
        tasks = self.list_tasks()["tasks"]
        events = [
            event
            for event in self.list_events()["events"]
            if now.timestamp() <= event["start_timestamp"] <= (now + timedelta(days=1)).timestamp()
        ]
        overdue = [
            task
            for task in tasks
            if task["due_timestamp"] is not None and task["due_timestamp"] <= now.timestamp()
        ]
        lines = [
            now.strftime("Daily briefing — %A, %d %B %Y"),
            f"{len(tasks)} open tasks, {len(overdue)} overdue, "
            f"{len(events)} calendar events in the next 24 hours.",
        ]
        lines.extend(f"Event: {event['title']} — {event['start']}" for event in events)
        lines.extend(
            f"Task: {task['title']} [{task['priority']}]"
            + (f" — due {task['due']}" if task["due"] else "")
            for task in tasks[:10]
        )
        return {"message": "\n".join(lines), "tasks": tasks, "events": events, "overdue": overdue}

    def tools(self):
        return [
            Tool(
                "productivity.add_task",
                "Save a local task; due uses ISO date/time, optional priority low/normal/high.",
                {"title": str, "due": str, "description": str, "priority": str},
                self.add_task,
                optional=frozenset({"due", "description", "priority"}),
            ),
            Tool(
                "productivity.list_tasks",
                "List saved tasks.",
                {"include_completed": bool},
                self.list_tasks,
                optional=frozenset({"include_completed"}),
            ),
            Tool(
                "productivity.complete_task",
                "Mark a saved task complete.",
                {"id": str},
                self.complete_task,
            ),
            Tool(
                "reminders.add",
                "Save a due reminder. --reminders enables local alerts while AURA runs.",
                {"title": str, "due": str},
                self.add_reminder,
            ),
            Tool(
                "productivity.briefing",
                "Read outstanding tasks, overdue deadlines and upcoming local events.",
                {},
                self.briefing,
            ),
            Tool(
                "calendar.add_event",
                "Save a LOCAL calendar event with ISO start time; not a connected account.",
                {"title": str, "start": str, "duration_minutes": int, "description": str},
                self.add_event,
                optional=frozenset({"duration_minutes", "description"}),
            ),
            Tool("calendar.list_events", "List local calendar events.", {}, self.list_events),
            Tool(
                "calendar.export",
                "Export local events and tasks to a new .ics file for manual import.",
                {"path": str},
                self.export_calendar,
                optional=frozenset({"path"}),
            ),
        ]


class ReminderMonitor:
    def __init__(self, productivity, notify, interval=15):
        self.productivity, self.notify, self.interval = productivity, notify, interval
        self.stopped = threading.Event()
        self.thread = None

    def tick(self):
        for reminder in self.productivity.due_reminders():
            self.notify(f"Reminder: {reminder['title']} — due {reminder['due']}")
            self.productivity.mark_notified(reminder["id"])

    def start(self):
        def run():
            while not self.stopped.is_set():
                try:
                    self.tick()
                except Exception as error:
                    self.notify(f"Reminder monitor error: {error}")
                self.stopped.wait(self.interval)

        self.thread = threading.Thread(target=run, name="aura-reminders", daemon=True)
        self.thread.start()

    def close(self):
        self.stopped.set()
        if self.thread:
            self.thread.join(timeout=2)
