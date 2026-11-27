"""Small, strict contracts between the intelligence engine and tools."""

import re
from dataclasses import dataclass, field
from typing import Any, Callable


@dataclass(frozen=True)
class Step:
    id: str
    tool: str
    arguments: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Plan:
    goal: str
    steps: tuple[Step, ...] = ()
    answer: str = ""

    @classmethod
    def parse(cls, value: dict, max_steps: int = 12):
        if not isinstance(value, dict) or set(value) - {"goal", "steps", "answer"}:
            raise ValueError("A plan must contain only goal, steps and answer.")
        goal, answer, steps = value.get("goal", ""), value.get("answer", ""), value.get("steps", [])
        if not isinstance(goal, str) or not isinstance(answer, str) or not isinstance(steps, list):
            raise ValueError("Invalid plan field types.")
        if len(steps) > max_steps:
            raise ValueError(f"Plan exceeds the {max_steps}-step limit.")
        seen, parsed = set(), []
        for value in steps:
            if not isinstance(value, dict) or set(value) != {"id", "tool", "arguments"}:
                raise ValueError(
                    "Every step requires id, tool and arguments, with no extra fields."
                )
            identifier, tool, arguments = value["id"], value["tool"], value["arguments"]
            if not isinstance(identifier, str) or not re.fullmatch(
                r"[a-zA-Z][a-zA-Z0-9_-]{0,39}", identifier
            ):
                raise ValueError("Invalid step id.")
            if identifier in seen or not isinstance(tool, str) or not isinstance(arguments, dict):
                raise ValueError("Duplicate step id or invalid step fields.")
            for reference in references(arguments):
                if reference.split(".")[0] not in seen:
                    raise ValueError("References must point to an earlier step.")
            seen.add(identifier)
            parsed.append(Step(identifier, tool, arguments))
        return cls(goal, tuple(parsed), answer)

    def as_dict(self):
        return {
            "goal": self.goal,
            "answer": self.answer,
            "steps": [
                {"id": step.id, "tool": step.tool, "arguments": step.arguments}
                for step in self.steps
            ],
        }


def references(value):
    if isinstance(value, dict):
        if "$ref" in value:
            if set(value) != {"$ref"} or not isinstance(value["$ref"], str):
                raise ValueError("A reference must be an object containing only a string $ref.")
            if not re.fullmatch(
                r"[a-zA-Z][a-zA-Z0-9_-]{0,39}(\.[a-zA-Z_][a-zA-Z0-9_]*)*", value["$ref"]
            ):
                raise ValueError("Invalid reference syntax.")
            yield value["$ref"]
        else:
            for item in value.values():
                yield from references(item)
    elif isinstance(value, list):
        for item in value:
            yield from references(item)


def resolve(value, results):
    if isinstance(value, dict):
        if "$ref" in value:
            keys = value["$ref"].split(".")
            current = results[keys[0]]
            for key in keys[1:]:
                current = current[key]
            return current
        return {key: resolve(item, results) for key, item in value.items()}
    if isinstance(value, list):
        return [resolve(item, results) for item in value]
    return value


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict[str, type]
    handler: Callable[..., dict]
    optional: frozenset[str] = frozenset()
    confirm: bool | Callable[[dict], bool] = False
    retryable: bool = False

    def validate(self, arguments: dict, allow_refs: bool = False):
        extra = set(arguments) - set(self.parameters)
        missing = set(self.parameters) - self.optional - set(arguments)
        if extra or missing:
            raise ValueError(
                f"{self.name}: unknown arguments {sorted(extra)}, missing {sorted(missing)}."
            )
        for key, value in arguments.items():
            if allow_refs and isinstance(value, dict) and set(value) == {"$ref"}:
                continue
            expected = self.parameters[key]
            if type(value) is not expected:
                raise ValueError(f"{self.name}.{key} must be {expected.__name__}.")

    def requires_confirmation(self, arguments):
        return self.confirm(arguments) if callable(self.confirm) else self.confirm

    def catalog(self):
        return {
            "name": self.name,
            "description": self.description,
            "arguments": {
                key: {"type": kind.__name__, "required": key not in self.optional}
                for key, kind in self.parameters.items()
            },
            "confirmation": bool(self.confirm),
        }


@dataclass
class RunResult:
    run_id: str
    status: str
    results: dict[str, Any] = field(default_factory=dict)
    error: str = ""

    def summary(self):
        lines = [f"Run {self.run_id}: {self.status}."]
        for identifier, result in self.results.items():
            lines.append(f"{identifier}: {result.get('message', str(result))}")
        if self.error:
            lines.append(self.error)
        return "\n".join(lines)
