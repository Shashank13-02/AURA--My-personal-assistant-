"""Opt-in integration check against local Ollama; never touches the user's workspace."""

import json
import tempfile
from pathlib import Path

from aura.app import Assistant
from aura.config import Config


def main():
    with tempfile.TemporaryDirectory(prefix="aura-model-check-") as directory:
        root = Path(directory)
        config = Config.load(
            workspace=root / "workspace", state_dir=root / "state", request_timeout=120
        )
        assistant = Assistant(config)
        request = (
            "Please prepare a folder named ModelCheck and put a README.md file inside it. "
            "The file must contain exactly this text: AURA model planning verified."
        )
        plan = assistant.plan(request)
        print(json.dumps(plan.as_dict(), ensure_ascii=False, indent=2), flush=True)
        allowed = {"files.mkdir", "files.write"}
        if not plan.steps or any(step.tool not in allowed for step in plan.steps):
            raise AssertionError("Model did not produce a scoped file-creation workflow.")
        result = assistant.engine.execute(request, plan)
        print(result.summary(), flush=True)
        if result.status != "completed":
            raise AssertionError(result.error)
        content = (config.workspace / "ModelCheck/README.md").read_text(encoding="utf-8")
        if content.strip() != "AURA model planning verified.":
            raise AssertionError(f"Model did not preserve the requested contents: {content!r}")
        print("Local Ollama planning and execution verified.")


if __name__ == "__main__":
    main()
