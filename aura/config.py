"""Explicit configuration; importing AURA never loads a model or accesses a device."""

import json
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

REPOSITORY = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    workspace: Path = REPOSITORY / "workspace"
    state_dir: Path = REPOSITORY / ".aura"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.2:3b"
    request_timeout: int = 180
    max_steps: int = 12
    offline: bool = False
    microphone: int | None = None
    whisper_model: str = "base"
    language: str | None = None
    record_seconds: int = 8
    voice_id: str | None = None
    allow_model_download: bool = False
    user_name: str = ""
    reminders_enabled: bool = False

    @classmethod
    def load(cls, path: Path | None = None, **overrides):
        values = {}
        base = REPOSITORY
        if path is not None:
            path = path.resolve()
            base = path.parent
            values = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(values, dict):
                raise ValueError("Configuration must be a JSON object.")
        unknown = set(values) - set(cls.__dataclass_fields__)
        if unknown:
            raise ValueError(f"Unknown configuration keys: {', '.join(sorted(unknown))}")
        values.update({key: value for key, value in overrides.items() if value is not None})
        for name in ("workspace", "state_dir"):
            if name in values:
                location = Path(values[name]).expanduser()
                values[name] = (
                    (base / location).resolve()
                    if not location.is_absolute()
                    else location.resolve()
                )
        config = cls(**values)
        for name, minimum, maximum in (
            ("max_steps", 1, 20),
            ("request_timeout", 1, 300),
            ("record_seconds", 1, 30),
        ):
            value = getattr(config, name)
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError(f"{name} must be an integer between {minimum} and {maximum}.")
        for name in ("offline", "allow_model_download", "reminders_enabled"):
            if type(getattr(config, name)) is not bool:
                raise ValueError(f"{name} must be true or false.")
        if config.microphone is not None and type(config.microphone) is not int:
            raise ValueError("microphone must be a device index or null.")
        if config.microphone is not None and config.microphone < 0:
            raise ValueError("microphone must be a nonnegative device index.")
        if not isinstance(config.user_name, str) or len(config.user_name) > 80:
            raise ValueError("user_name must be text of at most 80 characters.")
        for name in ("ollama_model", "whisper_model"):
            if not isinstance(getattr(config, name), str) or not getattr(config, name).strip():
                raise ValueError(f"{name} must be a nonempty string.")
        for name in ("language", "voice_id"):
            if getattr(config, name) is not None and not isinstance(getattr(config, name), str):
                raise ValueError(f"{name} must be a string or null.")
        parts = urlsplit(config.ollama_url)
        if parts.scheme != "http" or parts.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("Ollama must use a local HTTP address.")
        if (
            parts.username
            or parts.password
            or parts.query
            or parts.fragment
            or parts.path not in ("", "/")
        ):
            raise ValueError(
                "ollama_url must be a local server base URL, such as http://127.0.0.1:11434."
            )
        _ = parts.port
        work, state = config.workspace.resolve(), config.state_dir.resolve()
        if work == state or work in state.parents or state in work.parents:
            raise ValueError(
                "workspace and state_dir must be separate, non-overlapping directories."
            )
        return config
