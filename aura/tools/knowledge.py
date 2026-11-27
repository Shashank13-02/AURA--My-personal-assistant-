"""Bounded keyword retrieval with workspace file and line citations."""

import re

from aura.models import Tool
from aura.tools.files import MAX_TEXT_BYTES

TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".py",
    ".json",
    ".csv",
    ".rst",
    ".html",
    ".cpp",
    ".c",
    ".h",
    ".js",
    ".ts",
    ".toml",
}


class KnowledgeAgent:
    def __init__(self, files, store):
        self.files, self.store = files, store

    def search(self, query):
        terms = {word.casefold() for word in re.findall(r"\w+", query)}
        if not terms:
            raise ValueError("Search needs at least one word.")
        matches, budget = [], 10_000_000
        for path in self.files.walk():
            if path.suffix.lower() not in TEXT_EXTENSIONS:
                continue
            size = path.stat().st_size
            if size > MAX_TEXT_BYTES or size > budget:
                continue
            budget -= size
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except (UnicodeError, OSError):
                continue
            for number, line in enumerate(lines, 1):
                score = len(terms & {word.casefold() for word in re.findall(r"\w+", line)})
                if score:
                    matches.append(
                        {
                            "path": self.files.relative(path),
                            "line": number,
                            "text": line[:500],
                            "score": score,
                        }
                    )
                    if len(matches) >= 1000:
                        break
            if len(matches) >= 1000 or budget <= 0:
                break
        matches.sort(key=lambda item: (-item["score"], item["path"], item["line"]))
        matches = matches[:20]
        return {
            "message": "\n".join(
                f"{item['path']}:{item['line']}: {item['text']}" for item in matches
            )
            or "No matching passages.",
            "matches": matches,
        }

    def history(self, query):
        matches = self.store.search_history(query)
        return {
            "message": "\n".join(
                f"{item['created']} {item['role']}: {item['content'][:500]}" for item in matches
            )
            or "No matching conversations.",
            "matches": matches,
        }

    def tools(self):
        return [
            Tool(
                "memory.remember",
                "Save or update a personal note by key.",
                {"key": str, "content": str},
                self.store.remember,
            ),
            Tool(
                "memory.recall",
                "Search saved notes by text or key.",
                {"query": str},
                self.store.recall,
            ),
            Tool("memory.history", "Search previous conversations.", {"query": str}, self.history),
            Tool(
                "knowledge.search",
                "Search workspace text/code with file and line citations.",
                {"query": str},
                self.search,
            ),
        ]
