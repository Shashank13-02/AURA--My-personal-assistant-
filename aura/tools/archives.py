"""Bounded archives and duplicate discovery; no recursive deletion."""

import hashlib
import io
import stat
import zipfile

from aura.models import Tool


class ArchiveAgent:
    def __init__(self, files):
        self.files = files

    def create(self, path, destination):
        source = self.files.path(path, allow_root=True)
        target = self.files.path(destination)
        if target.exists():
            raise FileExistsError("Archive destination exists. Choose a new name.")
        if source.is_file():
            items = [source]
        elif source.is_dir():
            items = [
                item for item in self.files.walk() if source in item.parents and item != target
            ]
        else:
            raise FileNotFoundError(path)
        total = sum(item.stat().st_size for item in items)
        if len(items) > 2000 or total > 100_000_000:
            raise ValueError("Archives are limited to 2,000 files and 100 MB before compression.")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for item in items:
                self.files.checked_file(self.files.relative(item))
                name = item.name if source.is_file() else item.relative_to(source).as_posix()
                archive.write(item, name)
        result = self.files.write_binary(destination, buffer.getvalue())
        result["message"] += f" Archived {len(items)} files."
        return result

    def extract(self, path, destination):
        source = self.files.checked_file(path)
        root = self.files.path(destination)
        with zipfile.ZipFile(source) as archive:
            entries = archive.infolist()
            if len(entries) > 2000 or sum(item.file_size for item in entries) > 100_000_000:
                raise ValueError("Archive exceeds extraction limits.")
            targets, seen = [], set()
            for item in entries:
                if item.flag_bits & 1 or stat.S_ISLNK(item.external_attr >> 16):
                    raise PermissionError("Encrypted entries and symbolic links are unsupported.")
                if item.file_size > 50_000_000:
                    raise ValueError("An archive member exceeds 50 MB.")
                name = item.filename.replace("\\", "/").rstrip("/")
                if not name or name.startswith("/"):
                    raise PermissionError("Invalid archive member path.")
                target = self.files.path(self.files.relative(root) + "/" + name)
                if root not in target.parents or target in seen:
                    raise PermissionError("Duplicate or escaping archive member path.")
                if target.exists() and not (item.is_dir() and target.is_dir()):
                    raise FileExistsError("Extraction would replace an existing file.")
                seen.add(target)
                targets.append((item, target))
            file_targets = {target for item, target in targets if not item.is_dir()}
            if any(
                parent in file_targets or (parent.exists() and not parent.is_dir())
                for _, target in targets
                for parent in target.parents
                if parent == root or root in parent.parents
            ):
                raise PermissionError("Archive file and directory paths conflict.")
            written = []
            try:
                for item, target in targets:
                    if item.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(item) as input_file, target.open("xb") as output:
                        written.append(target)
                        count = 0
                        while chunk := input_file.read(65536):
                            count += len(chunk)
                            if count > item.file_size or count > 50_000_000:
                                raise ValueError("Archive member exceeded its declared size.")
                            output.write(chunk)
            except Exception:
                for target in written:
                    target.unlink(missing_ok=True)
                raise
        return {
            "message": f"Extracted {len(written)} files into {destination}.",
            "path": destination,
            "files": [self.files.relative(item) for item in written],
        }

    def duplicates(self):
        grouped, budget = {}, 100_000_000
        for path in self.files.walk():
            size = path.stat().st_size
            if size > 50_000_000 or size > budget:
                continue
            budget -= size
            digest = hashlib.sha256()
            with path.open("rb") as source:
                while chunk := source.read(65536):
                    digest.update(chunk)
            grouped.setdefault((size, digest.hexdigest()), []).append(self.files.relative(path))
        groups = [paths for paths in grouped.values() if len(paths) > 1]
        return {
            "message": "\n".join(" = ".join(group) for group in groups)
            or "No duplicates in the scanned files.",
            "groups": groups,
            "scan_limit_bytes": 100_000_000,
        }

    def tools(self):
        return [
            Tool(
                "files.archive",
                "Create a new bounded ZIP archive from workspace files.",
                {"path": str, "destination": str},
                self.create,
            ),
            Tool(
                "files.extract",
                "Extract a ZIP into the workspace; refuse traversal and overwrites.",
                {"path": str, "destination": str},
                self.extract,
                confirm=True,
            ),
            Tool(
                "files.duplicates",
                "Find identical workspace files by SHA-256 within scan limits.",
                {},
                self.duplicates,
            ),
        ]
