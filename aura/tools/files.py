"""Workspace-only file operations with recoverable overwrites and deletion."""

import base64
import os
import re
import shutil
import uuid
from pathlib import Path

from aura.models import Tool

MAX_TEXT_BYTES = 1_000_000
MAX_FILE_BYTES = 50_000_000
PROTECTED = {"node_modules", "__pycache__", "venv"}
RESERVED = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{i}" for i in range(1, 10)),
    *(f"lpt{i}" for i in range(1, 10)),
}


class FileAgent:
    def __init__(self, workspace, state_dir, store):
        self.workspace = workspace.resolve()
        self.vault = state_dir / "checkpoints"
        self.store = store

    def path(self, value, allow_root=False):
        if not value or "\x00" in value:
            raise ValueError("A workspace path is required.")
        candidate = Path(value.replace("\\", "/"))
        relative = candidate
        if candidate.is_absolute():
            try:
                relative = candidate.relative_to(self.workspace)
            except ValueError as error:
                raise PermissionError("Path is outside the authorized workspace.") from error
        for part in relative.parts:
            if part == ".." or part.startswith(".") or part.lower() in PROTECTED:
                raise PermissionError("Traversal and hidden/protected paths are not allowed.")
            if part.endswith((" ", ".")) or re.search(r'[:*?<>|"\x00-\x1f]', part):
                raise PermissionError("Unsupported path component.")
            if part.split(".")[0].lower() in RESERVED:
                raise PermissionError("Windows device names are not file paths.")
        resolved = (self.workspace / relative).resolve()
        if resolved != self.workspace and self.workspace not in resolved.parents:
            raise PermissionError("Path resolves outside the authorized workspace.")
        if resolved == self.workspace and not allow_root:
            raise PermissionError("This operation cannot target the workspace root.")
        return resolved

    def relative(self, path):
        return path.relative_to(self.workspace).as_posix()

    def checked_file(self, value, maximum=MAX_FILE_BYTES):
        path = self.path(value)
        if not path.is_file():
            raise FileNotFoundError(f"Not a file: {value}")
        if path.stat().st_size > maximum:
            raise ValueError(f"File exceeds the {maximum:,}-byte limit.")
        return path

    def mkdir(self, path):
        destination = self.path(path)
        destination.mkdir(parents=True, exist_ok=True)
        return {
            "message": f"Folder ready: {self.relative(destination)}",
            "path": self.relative(destination),
        }

    def read(self, path):
        source = self.checked_file(path, MAX_TEXT_BYTES)
        content = source.read_text(encoding="utf-8")
        return {"message": content, "content": content, "path": self.relative(source)}

    def backup(self, source, kind):
        self.vault.mkdir(parents=True, exist_ok=True)
        identifier = uuid.uuid4().hex
        shutil.copy2(source, self.vault / identifier)
        self.store.checkpoint(identifier, self.relative(source), kind)
        return identifier

    def write(self, path, content, overwrite=False):
        destination = self.path(path)
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_TEXT_BYTES:
            raise ValueError("Text exceeds the 1 MB limit.")
        checkpoint = None
        if destination.exists():
            if not overwrite:
                raise FileExistsError(
                    f"File exists: {path}. Set overwrite=true and confirm to replace it."
                )
            self.checked_file(path)
            checkpoint = self.backup(destination, "overwrite")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if checkpoint:
            temporary = destination.parent / f"aura-write-{uuid.uuid4().hex}.tmp"
            try:
                with temporary.open("xb") as output:
                    output.write(encoded)
                os.replace(temporary, destination)
            finally:
                temporary.unlink(missing_ok=True)
        else:
            with destination.open("xb") as output:
                output.write(encoded)
        message = f"Saved {self.relative(destination)} ({len(encoded)} bytes)."
        if checkpoint:
            message += f" Previous version checkpoint: {checkpoint}"
        return {
            "message": message,
            "path": self.relative(destination),
            "bytes": len(encoded),
            "checkpoint": checkpoint,
        }

    def list(self, path="."):
        directory = self.path(path, allow_root=True)
        if not directory.is_dir():
            raise NotADirectoryError(path)
        entries = []
        for child in sorted(directory.iterdir(), key=lambda item: item.name.lower()):
            if len(entries) >= 200:
                break
            try:
                allowed = self.path(self.relative(child))
            except (ValueError, PermissionError, OSError):
                continue
            entries.append({"path": self.relative(child), "directory": allowed.is_dir()})
        return {
            "message": "\n".join(
                item["path"] + ("/" if item["directory"] else "") for item in entries
            )
            or "Folder is empty.",
            "entries": entries,
        }

    def write_binary(self, path, data):
        destination = self.path(path)
        if len(data) > MAX_FILE_BYTES:
            raise ValueError("File exceeds the 50 MB limit.")
        if destination.exists():
            raise FileExistsError("A file already exists at that location. Choose a new name.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as output:
            output.write(data)
        return {
            "message": f"Saved {self.relative(destination)} ({len(data):,} bytes).",
            "path": self.relative(destination),
            "bytes": len(data),
        }

    def import_file(self, path, data):
        if len(data) > 7_000_000:
            raise ValueError("Dashboard uploads must be smaller than 5 MB.")
        decoded = base64.b64decode(data, validate=True)
        if len(decoded) > 5_000_000:
            raise ValueError("Dashboard uploads must be smaller than 5 MB.")
        return self.write_binary(path, decoded)

    def walk(self):
        if not self.workspace.exists():
            return
        visited = 0
        seen_directories = set()
        for directory, subdirectories, filenames in os.walk(self.workspace, followlinks=False):
            actual_directory = Path(directory).resolve()
            if actual_directory in seen_directories:
                subdirectories[:] = []
                continue
            seen_directories.add(actual_directory)
            if len(seen_directories) > 2000:
                return
            safe_directories = []
            for name in subdirectories:
                child = Path(directory) / name
                try:
                    self.path(self.relative(child))
                    if not child.is_symlink():
                        safe_directories.append(name)
                except (ValueError, PermissionError, OSError):
                    continue
            subdirectories[:] = safe_directories
            for filename in filenames:
                visited += 1
                if visited > 2000:
                    return
                try:
                    path = self.path(self.relative(Path(directory) / filename))
                    if path.is_file():
                        yield path
                except (ValueError, PermissionError, OSError):
                    continue

    def search(self, query):
        if not query.strip():
            raise ValueError("A nonempty search query is required.")
        paths = []
        for path in self.walk():
            if query.casefold() in self.relative(path).casefold():
                paths.append(self.relative(path))
                if len(paths) >= 100:
                    break
        return {"message": "\n".join(paths) or "No matching files.", "paths": paths}

    def copy(self, source, destination, move=False):
        original, target = self.checked_file(source), self.path(destination)
        if target.exists():
            raise FileExistsError(f"Destination already exists: {destination}")
        target.parent.mkdir(parents=True, exist_ok=True)
        with original.open("rb") as input_file, target.open("xb") as output_file:
            shutil.copyfileobj(input_file, output_file)
        checkpoint = None
        if move:
            checkpoint = self.backup(original, "trash")
            original.unlink()
        return {
            "message": f"{'Moved' if move else 'Copied'} {source} to {destination}.",
            "path": self.relative(target),
            "checkpoint": checkpoint,
        }

    def move(self, source, destination):
        return self.copy(source, destination, move=True)

    def trash(self, path):
        source = self.checked_file(path)
        checkpoint = self.backup(source, "trash")
        source.unlink()
        return {
            "message": f"Removed {path} with recovery checkpoint {checkpoint}.",
            "checkpoint": checkpoint,
        }

    def restore(self, checkpoint):
        record = self.store.get_checkpoint(checkpoint)
        if not re.fullmatch(r"[0-9a-f]{32}", checkpoint):
            raise ValueError("Invalid checkpoint id.")
        destination = self.path(record["original"])
        source = self.vault / checkpoint
        if not source.is_file():
            raise FileNotFoundError("Checkpoint data is missing.")
        if destination.exists() and record["kind"] == "trash":
            raise FileExistsError("Restore destination exists. Move that file first.")
        undo = None
        if destination.exists():
            self.checked_file(record["original"])
            undo = self.backup(destination, "overwrite")
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary = destination.parent / f"aura-restore-{uuid.uuid4().hex}.tmp"
        try:
            shutil.copy2(source, temporary)
            if record["kind"] == "trash":
                with temporary.open("rb") as input_file, destination.open("xb") as output_file:
                    shutil.copyfileobj(input_file, output_file)
            else:
                os.replace(temporary, destination)
        finally:
            temporary.unlink(missing_ok=True)
        self.store.mark_restored(checkpoint)
        return {
            "message": f"Restored {record['original']}.",
            "path": record["original"],
            "checkpoint": undo,
        }

    def tools(self):
        return [
            Tool(
                "files.import",
                "Import a user-selected base64 file into the workspace.",
                {"path": str, "data": str},
                self.import_file,
            ),
            Tool("files.mkdir", "Create a workspace folder.", {"path": str}, self.mkdir),
            Tool(
                "files.read", "Read a UTF-8 workspace file (up to 1 MB).", {"path": str}, self.read
            ),
            Tool(
                "files.write",
                "Write UTF-8 text; existing files need overwrite=true and confirmation.",
                {"path": str, "content": str, "overwrite": bool},
                self.write,
                optional=frozenset({"overwrite"}),
                confirm=lambda args: args.get("overwrite", False),
            ),
            Tool(
                "files.list",
                "List a workspace folder (up to 200 entries).",
                {"path": str},
                self.list,
                optional=frozenset({"path"}),
            ),
            Tool(
                "files.search",
                "Find workspace files by name/path (up to 100).",
                {"query": str},
                self.search,
            ),
            Tool(
                "files.copy",
                "Copy a file; never overwrite.",
                {"source": str, "destination": str},
                self.copy,
            ),
            Tool(
                "files.move",
                "Move a file with a recovery checkpoint; never overwrite.",
                {"source": str, "destination": str},
                self.move,
                confirm=True,
            ),
            Tool(
                "files.trash",
                "Remove a single file with a recoverable checkpoint.",
                {"path": str},
                self.trash,
                confirm=True,
            ),
            Tool(
                "files.restore",
                "Restore an overwrite or deletion checkpoint.",
                {"checkpoint": str},
                self.restore,
                confirm=True,
            ),
        ]
