"""Text/voice entry points and inspectable JSON plans."""

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from urllib.request import urlopen

from aura.app import Assistant
from aura.config import Config
from aura.models import Plan

HELP = """Commands:
  create folder Hackathon
  write file Hackathon/notes.md: Project notes
  read file Hackathon/notes.md
  list files in Hackathon
  find files notes
  remember project: Preparing for the hackathon
  recall project
  search knowledge hackathon
  search history project
  open chrome | open github | search web industrial robotics
  read website https://example.com
  system status | battery status | what time is it
  find research sources industrial robotics
  add task Prepare report due 2026-11-20
  remind me Review slides at 2026-11-20T09:00:00+05:30
  add event Hackathon at 2026-11-21T10:00:00+05:30
  list tasks | daily briefing | export calendar to calendar/hackathon.ics
  delete file Hackathon/notes.md | restore CHECKPOINT_ID
  /tools | /runs | /help | /stop | /quit
Use 'then' between explicit commands, or describe a supported workflow for local Ollama to plan.
Ctrl+C stops the current workflow; confirmed changes already completed remain recorded.
"""


def confirm(tool, arguments):
    print(f"\nConfirmation required: {tool}\n{json.dumps(arguments, ensure_ascii=False, indent=2)}")
    try:
        return input("Type yes to approve this action: ").strip().lower() == "yes"
    except EOFError:
        return False


def doctor(config):
    report = {
        "python": sys.version.split()[0],
        "workspace": str(config.workspace),
        "state_dir": str(config.state_dir),
        "offline": config.offline,
        "optional_dependencies": {
            name: bool(importlib.util.find_spec(name))
            for name in (
                "psutil",
                "pyautogui",
                "PIL",
                "faster_whisper",
                "sounddevice",
                "pyttsx3",
                "docx",
                "pptx",
                "openpyxl",
                "reportlab",
                "pypdf",
            )
        },
    }
    if not config.offline:
        try:
            with urlopen(config.ollama_url.rstrip("/") + "/api/tags", timeout=5) as response:
                names = [model["name"] for model in json.load(response).get("models", [])]
            report["ollama"] = {
                "reachable": True,
                "model_installed": config.ollama_model in names,
                "models": names,
            }
        except Exception as error:
            report["ollama"] = {"reachable": False, "error": str(error)}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if config.offline or report["ollama"].get("model_installed") else 1


def parser():
    result = argparse.ArgumentParser(
        description="AURA — local personal assistant and bounded tool workflows"
    )
    result.add_argument("--config", type=Path, help="JSON configuration file")
    result.add_argument("--workspace", type=Path, help="Explicit authorized file workspace")
    result.add_argument("--state-dir", type=Path, help="Local memory/audit/checkpoint directory")
    result.add_argument(
        "--offline",
        action="store_true",
        default=None,
        help="Run explicit local commands without Ollama or web tools",
    )
    result.add_argument("--command", help="Run one natural-language request")
    result.add_argument(
        "--plan", action="store_true", help="Print the command's JSON plan without executing tools"
    )
    result.add_argument(
        "--execute-plan", type=Path, help="Execute a reviewed JSON plan with normal confirmations"
    )
    result.add_argument(
        "--doctor", action="store_true", help="Check the runtime, optional dependencies and Ollama"
    )
    result.add_argument("--tools", action="store_true", help="List registered tool contracts")
    result.add_argument(
        "--voice",
        action="store_true",
        help="Listen continuously with local Whisper and speak replies",
    )
    result.add_argument(
        "--wake-word",
        action="store_true",
        help="Gate voice requests on 'Hey AURA', with a 30-second follow-up window",
    )
    result.add_argument("--list-microphones", action="store_true")
    result.add_argument("--ui", action="store_true", help="Open the local desktop dashboard")
    result.add_argument("--port", type=int, default=8765, help="Dashboard port (default: 8765)")
    result.add_argument("--no-browser", action="store_true", help="Serve without opening a browser")
    result.add_argument("--resume", help="Resume an incomplete workflow by its run ID")
    result.add_argument(
        "--reminders",
        action="store_true",
        help="Enable local due-reminder alerts while interactive AURA is running",
    )
    return result


def main(argv=None):
    arguments = parser().parse_args(argv)
    monitor = None
    if arguments.plan and not arguments.command:
        parser().error("--plan requires --command")
    if arguments.command and arguments.execute_plan:
        parser().error("--command and --execute-plan cannot be combined")
    if arguments.wake_word and not arguments.voice:
        parser().error("--wake-word requires --voice")
    if not 1 <= arguments.port <= 65535:
        parser().error("--port must be between 1 and 65535")
    if arguments.ui and any(
        (
            arguments.command,
            arguments.execute_plan,
            arguments.resume,
            arguments.voice,
            arguments.tools,
            arguments.doctor,
        )
    ):
        parser().error("--ui cannot be combined with other execution modes")
    if arguments.resume and (arguments.command or arguments.execute_plan):
        parser().error("--resume cannot be combined with a new command or plan")
    try:
        config_path = arguments.config
        if config_path is None and Path("aura.local.json").is_file():
            config_path = Path("aura.local.json")
        config = Config.load(
            config_path,
            workspace=arguments.workspace,
            state_dir=arguments.state_dir,
            offline=arguments.offline,
            reminders_enabled=True if arguments.reminders else None,
        )
        if arguments.ui:
            from aura.dashboard import serve

            serve(config, arguments.port, not arguments.no_browser, config_path)
            return 0
        if arguments.doctor:
            return doctor(config)
        if arguments.list_microphones:
            from aura.voice import microphones

            print(microphones())
            return 0
        assistant = Assistant(config, confirm=confirm)
        if arguments.resume:
            result = assistant.engine.resume(arguments.resume)
            print(result.summary())
            return 0 if result.status == "completed" else 1
        if arguments.tools:
            print(json.dumps(assistant.catalog(), indent=2))
            return 0
        if arguments.execute_plan:
            plan = Plan.parse(
                json.loads(arguments.execute_plan.read_text(encoding="utf-8")), config.max_steps
            )
            assistant.engine.validate(plan)
            print(assistant.run(plan.goal or "Execute reviewed plan", plan))
            return 0 if assistant.store.recent_runs(1)[0]["status"] == "completed" else 1
        if arguments.command:
            plan = assistant.plan(arguments.command)
            if arguments.plan:
                print(json.dumps(plan.as_dict(), ensure_ascii=False, indent=2))
                return 0
            print(assistant.run(arguments.command, plan))
            return (
                0
                if not plan.steps or assistant.store.recent_runs(1)[0]["status"] == "completed"
                else 1
            )
        voice = None
        if arguments.voice:
            from aura.voice import VoiceInterface

            print("Loading local speech model...")
            voice = VoiceInterface(config)
        print(
            f"AURA ready. Workspace: {config.workspace}\n"
            "Type /help for commands. Ctrl+C interrupts work."
        )
        if config.reminders_enabled:
            from aura.tools.productivity import ReminderMonitor

            monitor = ReminderMonitor(
                assistant.productivity, lambda message: print("\n" + message, flush=True)
            )
            monitor.start()
        while True:
            try:
                if voice:
                    text = voice.listen(wake_word=arguments.wake_word)
                    if not text:
                        continue
                    print("YOU:", text)
                else:
                    text = input("\nYOU: ").strip()
                command = text.lower().strip().rstrip(".!?")
                if command in (
                    "/quit",
                    "/exit",
                    "quit",
                    "exit",
                    "goodbye",
                    "stop aura",
                    "shutdown aura",
                ):
                    break
                if command in ("/help", "help"):
                    print(HELP)
                    continue
                if command == "/tools":
                    print(json.dumps(assistant.catalog(), indent=2))
                    continue
                if command == "/runs":
                    print(json.dumps(assistant.store.recent_runs(), ensure_ascii=False, indent=2))
                    continue
                if command == "/stop":
                    assistant.engine.stop()
                    print("Execution stopped. The next request starts a new workflow.")
                    continue
                if not text:
                    continue
                assistant.engine.reset_stop()
                answer = assistant.run(text)
                print("AURA:", answer)
                if voice:
                    voice.speak(answer[:2000])
                    if arguments.wake_word:
                        voice.activate_follow_up()
            except KeyboardInterrupt:
                assistant.engine.stop()
                print("\nCurrent work stopped. Type /quit to exit.")
            except EOFError:
                break
            except Exception as error:
                print(f"AURA: {error}", file=sys.stderr)
        return 0
    except KeyboardInterrupt:
        print("\nAURA stopped.")
        return 130
    except Exception as error:
        print(f"AURA: {error}", file=sys.stderr)
        return 1
    finally:
        if monitor is not None:
            monitor.close()
