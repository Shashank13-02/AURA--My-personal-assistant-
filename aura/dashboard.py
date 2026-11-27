"""Loopback-only dashboard API with asynchronous jobs and explicit approval handoffs."""

import hmac
import importlib.util
import json
import mimetypes
import secrets
import threading
import time
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen

from aura import __version__
from aura.app import Assistant
from aura.config import REPOSITORY, Config
from aura.models import Plan
from aura.tools.productivity import ReminderMonitor

WEB = Path(__file__).parent / "web"
ACTIVE = {"planning", "running", "awaiting_approval", "listening"}


def display_value(value):
    """Bound browser payloads while retaining full recovery data in SQLite."""
    if isinstance(value, dict):
        return {
            key: "[upload data omitted]" if key == "data" else display_value(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [display_value(item) for item in value[:200]]
    if isinstance(value, str) and len(value) > 12000:
        return value[:12000] + "\n[Display shortened; the saved workflow retains the full content.]"
    return value


class Dashboard:
    def __init__(self, config, config_path=None):
        self.config, self.config_path = config, config_path or REPOSITORY / "aura.local.json"
        self.lock = threading.RLock()
        self.condition = threading.Condition(self.lock)
        self.jobs, self.notices = {}, []
        self.assistant = Assistant(config, self.confirm)
        config.workspace.mkdir(parents=True, exist_ok=True)
        self.monitor = None
        self.closed = False
        self._set_monitor(config.reminders_enabled)

    def busy(self):
        return any(job["status"] in ACTIVE for job in self.jobs.values())

    def snapshot(self):
        with self.lock:
            return display_value(list(self.jobs.values())[-20:])

    def confirm(self, tool, arguments):
        with self.condition:
            job = next(
                (job for job in reversed(list(self.jobs.values())) if job["status"] in ACTIVE), None
            )
            if not job or job.get("cancelled") or self.closed:
                return False
            approval = {"id": secrets.token_hex(8), "tool": tool, "arguments": arguments}
            job["approval"], job["status"] = approval, "awaiting_approval"
            while "decision" not in approval and not job.get("cancelled") and not self.closed:
                self.condition.wait(timeout=1)
            decision = approval.get("decision", False) and not job.get("cancelled")
            job["approval"], job["status"] = None, "running"
            return decision

    def approve(self, job_id, approval_id, decision):
        if type(decision) is not bool:
            raise ValueError("Approval must be true or false.")
        with self.condition:
            job = self.jobs.get(job_id)
            approval = job and job.get("approval")
            if not approval or approval["id"] != approval_id or "decision" in approval:
                raise ValueError("This approval is no longer pending.")
            approval["decision"] = decision
            self.condition.notify_all()

    def cancel(self, job_id):
        with self.condition:
            job = self.jobs.get(job_id)
            if not job or job["status"] not in ACTIVE:
                raise ValueError("No active task to stop.")
            job["cancelled"] = True
            self.assistant.engine.stop()
            self.condition.notify_all()

    def submit(
        self, request="", plan=None, preview=False, resume=None, listen=False, preview_id=None
    ):
        if type(preview) is not bool or type(listen) is not bool:
            raise ValueError("Invalid job options.")
        for identifier in (resume, preview_id):
            if identifier is not None and (not isinstance(identifier, str) or not identifier):
                raise ValueError("Workflow IDs must be nonempty strings.")
        if sum((resume is not None, listen, preview_id is not None)) > 1:
            raise ValueError("Choose one workflow mode.")
        if (resume or listen or preview_id) and (plan is not None or preview):
            raise ValueError("This workflow mode cannot include a new plan or preview.")
        if preview_id:
            with self.lock:
                previous = self.jobs.get(preview_id)
                if not previous or previous["status"] != "ready":
                    raise ValueError("The plan preview expired. Review a new plan.")
                plan, request = previous["plan"], previous["request"]
        if not isinstance(request, str) or len(request) > 16000:
            raise ValueError("Request is too long.")
        if not request.strip() and not (resume or listen):
            raise ValueError("Tell AURA what you want to do.")
        parsed = Plan.parse(plan, self.config.max_steps) if plan is not None else None
        if parsed:
            self.assistant.engine.validate(parsed)
        with self.lock:
            if self.closed:
                raise RuntimeError("AURA is shutting down.")
            if self.busy():
                raise RuntimeError("A task is already running. Wait for it or press Stop.")
            while len(self.jobs) >= 20:
                del self.jobs[next(iter(self.jobs))]
            identifier = secrets.token_hex(6)
            job = {
                "id": identifier,
                "request": request,
                "status": "listening" if listen else "planning",
                "created": time.time(),
                "events": [],
                "plan": None,
                "approval": None,
                "answer": "",
                "error": "",
                "preview": preview,
            }
            self.jobs[identifier] = job
            self.assistant.engine.reset_stop()

        def progress(event):
            with self.lock:
                job["events"].append(display_value(event))
                job["run_id"] = event["run_id"]
                job["status"] = "running"

        def run():
            try:
                if listen:
                    from aura.voice import VoiceInterface

                    voice = VoiceInterface(self.config)
                    text = voice.listen()
                    if not text:
                        raise ValueError(
                            "No clear speech was detected. Check the microphone and try again."
                        )
                    with self.lock:
                        job["request"], job["answer"] = text, text
                        job["status"] = "cancelled" if job.get("cancelled") else "transcribed"
                    return
                if resume:
                    previous = self.assistant.store.run_details(resume)
                    with self.lock:
                        job["plan"] = previous["plan"]
                        job["status"] = "running"
                    result = self.assistant.engine.resume(resume, progress)
                    with self.lock:
                        job["answer"], job["status"] = result.summary(), result.status
                    return
                proposed = parsed or self.assistant.plan(request)
                with self.lock:
                    job["plan"] = proposed.as_dict()
                    if job.get("cancelled"):
                        job["status"] = "cancelled"
                        return
                    if preview:
                        job["status"] = "ready"
                        return
                    job["status"] = "running"
                answer = self.assistant.run(request, proposed, progress=progress)
                with self.lock:
                    job["answer"] = answer
                    job["status"] = job["events"][-1]["status"] if proposed.steps else "completed"
            except Exception as error:
                with self.lock:
                    job["status"] = "cancelled" if job.get("cancelled") else "failed"
                    job["error"] = str(error)
            finally:
                with self.lock:
                    if job["status"] in ACTIVE:
                        job["status"] = "failed"
                        job["error"] = job["error"] or "The task ended without a result."

        threading.Thread(target=run, name=f"aura-job-{identifier}", daemon=True).start()
        return {"id": identifier}

    def settings(self):
        return {
            key: str(value) if isinstance(value, Path) else value
            for key, value in asdict(self.config).items()
        }

    def save_settings(self, values):
        if not isinstance(values, dict):
            raise ValueError("Settings must be an object.")
        with self.lock:
            if self.busy():
                raise RuntimeError("Finish the active task before changing settings.")
            unknown = set(values) - set(self.settings())
            if unknown:
                raise ValueError("Unknown settings: " + ", ".join(sorted(unknown)))
            combined = {**self.settings(), **values}
            candidate = Config.load(**combined)
            candidate.workspace.mkdir(parents=True, exist_ok=True)
            replacement = Assistant(candidate, self.confirm)
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.config_path.with_suffix(".tmp")
            temporary.write_text(
                json.dumps(combined, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            temporary.replace(self.config_path)
            self._set_monitor(False)
            self.config, self.assistant = candidate, replacement
            self.jobs.clear()
            self.notices.clear()
            self._set_monitor(candidate.reminders_enabled)
        return self.settings()

    def reminders(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("Reminder setting must be true or false.")
        self.save_settings({"reminders_enabled": enabled})
        return {"enabled": enabled}

    def _set_monitor(self, enabled):
        if self.monitor:
            self.monitor.close()
            self.monitor = None
        if enabled:

            def notify(message):
                with self.lock:
                    self.notices.append({"message": message, "created": time.time()})
                    self.notices = self.notices[-50:]

            self.monitor = ReminderMonitor(self.assistant.productivity, notify)
            self.monitor.start()

    def health(self):
        model = {"reachable": False, "installed": False}
        if not self.config.offline:
            try:
                with urlopen(
                    self.config.ollama_url.rstrip("/") + "/api/tags", timeout=3
                ) as response:
                    names = [item["name"] for item in json.load(response).get("models", [])]
                model = {"reachable": True, "installed": self.config.ollama_model in names}
            except Exception:
                pass
        return {
            "version": __version__,
            "model": model,
            "offline": self.config.offline,
            "documents": self.assistant.documents.capabilities(),
            "voice": all(
                importlib.util.find_spec(name) for name in ("faster_whisper", "sounddevice")
            ),
            "reminders_enabled": self.monitor is not None,
        }

    def close(self):
        with self.condition:
            self.closed = True
            self.assistant.engine.stop()
            self.condition.notify_all()
        if self.monitor:
            self.monitor.close()
            self.monitor = None


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, dashboard):
        if address[0] != "127.0.0.1":
            raise ValueError("The dashboard may only bind to 127.0.0.1.")
        self.dashboard, self.token = dashboard, secrets.token_hex(32)
        super().__init__(address, Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def reply(self, body, status=200, content_type="application/json", extra=None):
        data = (
            body
            if isinstance(body, bytes)
            else json.dumps(body, ensure_ascii=False).encode("utf-8")
        )
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self'; "
            "img-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'",
        )
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(data)

    def authorized(self):
        host = self.headers.get("Host", "")
        if host != f"127.0.0.1:{self.server.server_port}":
            return False
        if self.headers.get("Origin") not in (None, self.server.origin):
            return False
        return hmac.compare_digest(self.headers.get("X-Aura-Token", ""), self.server.token)

    def do_GET(self):
        parsed = urlsplit(self.path)
        if not parsed.path.startswith("/api/"):
            if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                self.reply({"error": "Untrusted host."}, 403)
                return
            names = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css"}
            name = names.get(parsed.path)
            if name is None:
                self.reply({"error": "Page not found."}, 404)
                return
            data = (WEB / name).read_bytes().replace(b"__AURA_TOKEN__", self.server.token.encode())
            self.reply(data, content_type=mimetypes.guess_type(name)[0] + "; charset=utf-8")
            return
        if not self.authorized():
            self.reply({"error": "Access denied. Reload AURA from its local address."}, 403)
            return
        app, query = self.server.dashboard, parse_qs(parsed.query)
        try:
            route = parsed.path
            if route == "/api/health":
                result = app.health()
            elif route == "/api/state":
                result = {"jobs": app.snapshot(), "notices": app.notices[-20:]}
            elif route == "/api/home":
                result = {
                    "briefing": app.assistant.productivity.briefing(),
                    "runs": app.assistant.store.recent_runs(5),
                }
            elif route == "/api/tasks":
                result = app.assistant.productivity.list_tasks(include_completed=True)
            elif route == "/api/calendar":
                result = app.assistant.productivity.list_events()
            elif route == "/api/files":
                result = app.assistant.files.list(query.get("path", ["."])[0])
            elif route == "/api/file":
                result = app.assistant.documents.extract(query.get("path", [""])[0])
            elif route == "/api/download":
                path = app.assistant.files.checked_file(query.get("path", [""])[0])
                self.reply(path.read_bytes(), content_type="application/octet-stream")
                return
            elif route == "/api/activity":
                result = {
                    "runs": app.assistant.store.recent_runs(50),
                    "checkpoints": app.assistant.store.checkpoints(),
                }
            elif route == "/api/run":
                result = display_value(app.assistant.store.run_details(query.get("id", [""])[0]))
            elif route == "/api/settings":
                result = app.settings()
            elif route == "/api/history":
                result = display_value({"messages": app.assistant.store.history(limit=30)})
            else:
                self.reply({"error": "Not found."}, 404)
                return
            self.reply(result)
        except (ValueError, OSError, RuntimeError, ImportError) as error:
            self.reply({"error": str(error)}, 400)

    def do_POST(self):
        if not self.authorized():
            self.reply({"error": "Access denied."}, 403)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 8_000_000:
                raise ValueError("The request is empty or too large.")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("Expected an object.")
            app, route = self.server.dashboard, urlsplit(self.path).path
            if route == "/api/jobs":
                if set(body) - {"request", "plan", "preview", "resume", "listen", "preview_id"}:
                    raise ValueError("Unknown task options.")
                result = app.submit(**body)
            elif route == "/api/approve":
                app.approve(body["job_id"], body["approval_id"], body["decision"])
                result = {"ok": True}
            elif route == "/api/cancel":
                app.cancel(body["job_id"])
                result = {"ok": True}
            elif route == "/api/settings":
                result = app.save_settings(body)
            elif route == "/api/reminders":
                result = app.reminders(body["enabled"])
            else:
                self.reply({"error": "Not found."}, 404)
                return
            self.reply(result)
        except (ValueError, KeyError, TypeError, OSError, RuntimeError) as error:
            self.reply({"error": str(error)}, 400)


def serve(config, port=8765, open_browser=True, config_path=None):
    dashboard = Dashboard(config, config_path)
    try:
        server = Server(("127.0.0.1", port), dashboard)
    except OSError as error:
        dashboard.close()
        if getattr(error, "winerror", None) == 10048 or error.errno in (48, 98, 10048):
            origin = f"http://127.0.0.1:{port}"
            try:
                with urlopen(origin, timeout=2) as response:
                    if b'content="AURA Dashboard"' not in response.read(3000):
                        raise ValueError("The port is occupied by another application.")
                if open_browser:
                    webbrowser.open(origin)
                print(f"AURA is already running: {origin}", flush=True)
                return
            except Exception as occupied:
                raise RuntimeError("Port is occupied. Choose another with --port.") from occupied
        raise
    print(f"AURA dashboard: {server.origin}", flush=True)
    if open_browser:
        webbrowser.open(server.origin)
    try:
        server.serve_forever(poll_interval=0.2)
    except KeyboardInterrupt:
        pass
    finally:
        dashboard.close()
        server.server_close()
