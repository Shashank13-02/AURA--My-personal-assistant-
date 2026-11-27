import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aura.app import Assistant
from aura.cli import main
from aura.config import Config
from aura.intelligence import direct_plan, direct_step


class InterfaceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.config = Config.load(
            workspace=self.root / "workspace", state_dir=self.root / "state", offline=True
        )

    def test_text_mode_does_not_load_speech_dependencies(self):
        with patch("aura.voice.VoiceInterface", side_effect=AssertionError("must not load")):
            assistant = Assistant(self.config)
            self.assertIn("completed", assistant.run("write file notes.md: Test"))

    def test_explicit_workflow_without_ollama(self):
        assistant = Assistant(self.config)
        answer = assistant.run("create folder Demo then write file Demo/README.md: Hello AURA")
        self.assertIn("completed", answer)
        self.assertEqual((self.config.workspace / "Demo/README.md").read_text(), "Hello AURA")

    def test_file_contents_preserve_case_punctuation_and_then(self):
        step = direct_step("Hey AURA, write file Notes.md: Hello, AURA! then Goodbye.")
        self.assertEqual(step.arguments["path"], "Notes.md")
        self.assertEqual(step.arguments["content"], "Hello, AURA! then Goodbye.")

    def test_discussion_does_not_accidentally_trigger_windows_actions(self):
        for text in (
            "Explain how Chrome uses memory",
            "How do I open notepad?",
            "Tell me about battery chemistry",
        ):
            self.assertIsNone(direct_plan(text))

    def test_offline_mode_excludes_web_and_model_tools(self):
        tools = Assistant(self.config).engine.tools
        self.assertNotIn("browser.read", tools)
        self.assertNotIn("research.summarize", tools)

    def test_plan_preview_has_no_file_effects(self):
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(
                [
                    "--offline",
                    "--workspace",
                    str(self.config.workspace),
                    "--state-dir",
                    str(self.config.state_dir),
                    "--command",
                    "write file preview.txt: no effect",
                    "--plan",
                ]
            )
        self.assertEqual(code, 0)
        self.assertFalse((self.config.workspace / "preview.txt").exists())

    def test_noninteractive_confirmation_is_denied(self):
        with (
            contextlib.redirect_stdout(io.StringIO()),
            patch("builtins.input", side_effect=EOFError),
        ):
            code = main(
                [
                    "--offline",
                    "--workspace",
                    str(self.config.workspace),
                    "--state-dir",
                    str(self.config.state_dir),
                    "--command",
                    "open notepad",
                ]
            )
        self.assertEqual(code, 1)

    def test_configuration_resolves_relative_paths(self):
        config_path = self.root / "settings.json"
        config_path.write_text(json.dumps({"workspace": "work", "state_dir": "state"}))
        self.assertEqual(Config.load(config_path).workspace, self.root / "work")

    def test_configuration_rejects_unsafe_and_invalid_values(self):
        values = [
            {"max_steps": True},
            {"max_steps": 21},
            {"record_seconds": 0},
            {"workspace": "same", "state_dir": "same"},
            {"offline": "false"},
            {"ollama_url": "https://example.com"},
            {"ollama_url": "http://localhost/path"},
            {"unexpected": True},
        ]
        path = self.root / "settings.json"
        for value in values:
            path.write_text(json.dumps(value))
            with self.subTest(value=value), self.assertRaises(ValueError):
                Config.load(path)

    def test_importing_compatibility_launcher_has_no_startup_effects(self):
        with patch("aura.cli.main", side_effect=AssertionError("must not start")):
            import aura_voice  # noqa: F401


if __name__ == "__main__":
    unittest.main()
