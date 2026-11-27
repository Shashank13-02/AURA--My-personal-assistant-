"""Allowlisted Windows launching and optional desktop diagnostics."""

import os
import shutil
import subprocess
from datetime import datetime

from aura.models import Tool

APPS = {"notepad": "notepad.exe", "calculator": "calc.exe", "file explorer": "explorer.exe"}
ALIASES = {
    "calc": "calculator",
    "explorer": "file explorer",
    "google chrome": "chrome",
    "microsoft edge": "edge",
}


class SystemAgent:
    def __init__(self, files):
        self.files = files

    def open_app(self, name):
        if os.name != "nt":
            raise RuntimeError("Application launching is supported on Windows only.")
        name = ALIASES.get(name.strip().lower(), name.strip().lower())
        executable = None
        if name in APPS:
            executable = shutil.which(APPS[name])
        elif name in ("chrome", "edge"):
            suffix = (
                "Google/Chrome/Application/chrome.exe"
                if name == "chrome"
                else "Microsoft/Edge/Application/msedge.exe"
            )
            for root in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData"):
                candidate = os.path.join(os.environ.get(root, ""), suffix)
                if os.path.isfile(candidate):
                    executable = candidate
                    break
        else:
            raise PermissionError(
                "Approved applications: notepad, calculator, file explorer, chrome, edge."
            )
        if not executable:
            raise FileNotFoundError(f"Application not installed or not found: {name}")
        process = subprocess.Popen([executable], shell=False)
        return {
            "message": f"Launch requested for {name} (process {process.pid}).",
            "pid": process.pid,
            "app": name,
        }

    def time(self):
        now = datetime.now().astimezone()
        return {
            "message": now.strftime("Today is %A, %d %B %Y. The time is %I:%M %p %Z."),
            "time": now.isoformat(),
        }

    @staticmethod
    def psutil():
        try:
            import psutil
        except ImportError as error:
            raise RuntimeError(
                'Install desktop extras: python -m pip install -e ".[desktop]"'
            ) from error
        return psutil

    def battery(self):
        battery = self.psutil().sensors_battery()
        if battery is None:
            return {"message": "Battery information is unavailable.", "available": False}
        state = "charging" if battery.power_plugged else "on battery"
        return {
            "message": f"Battery is at {battery.percent:.0f}% and {state}.",
            "percent": battery.percent,
            "charging": battery.power_plugged,
        }

    def status(self):
        psutil = self.psutil()
        cpu, memory = psutil.cpu_percent(interval=0.2), psutil.virtual_memory()
        disk = psutil.disk_usage(self.files.workspace.anchor)
        return {
            "message": f"CPU: {cpu:.0f}%. RAM: {memory.percent:.0f}%, "
            f"{memory.available / 1024**3:.1f} GB available. "
            f"Disk: {disk.free / 1024**3:.1f} GB free of {disk.total / 1024**3:.1f} GB.",
            "cpu_percent": cpu,
            "ram_percent": memory.percent,
            "disk_free_bytes": disk.free,
        }

    def screenshot(self):
        try:
            import pyautogui
        except ImportError as error:
            raise RuntimeError(
                'Install desktop extras: python -m pip install -e ".[desktop]"'
            ) from error
        name = "screenshots/AURA_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".png"
        path = self.files.path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        image = pyautogui.screenshot()
        with path.open("xb") as output:
            image.save(output, format="PNG")
        return {"message": f"Screenshot saved: {name}", "path": name}

    def tools(self):
        return [
            Tool(
                "system.open_app",
                "Launch an approved Windows application.",
                {"name": str},
                self.open_app,
                confirm=True,
            ),
            Tool("system.time", "Read local date and time.", {}, self.time),
            Tool("system.battery", "Read battery percentage and charging state.", {}, self.battery),
            Tool("system.status", "Read CPU, RAM and disk usage.", {}, self.status),
            Tool(
                "system.screenshot",
                "Capture the screen into workspace/screenshots.",
                {},
                self.screenshot,
                confirm=True,
            ),
        ]
