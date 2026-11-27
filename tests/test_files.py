import tempfile
import unittest
from pathlib import Path

from aura.store import Store
from aura.tools.files import FileAgent
from aura.tools.knowledge import KnowledgeAgent


class FileTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.store = Store(root / "state")
        self.files = FileAgent(root / "workspace", root / "state", self.store)

    def test_write_and_read_preserve_content(self):
        self.files.write("Project/README.md", "# AURA\nHindi: नमस्ते\n")
        self.assertEqual(self.files.read("Project/README.md")["content"], "# AURA\nHindi: नमस्ते\n")

    def test_write_never_overwrites_by_default(self):
        self.files.write("notes.txt", "first")
        with self.assertRaises(FileExistsError):
            self.files.write("notes.txt", "second")
        self.assertEqual(self.files.read("notes.txt")["content"], "first")

    def test_overwrite_and_restore_create_checkpoints(self):
        self.files.write("notes.txt", "first")
        changed = self.files.write("notes.txt", "second", overwrite=True)
        restored = self.files.restore(changed["checkpoint"])
        self.assertEqual(self.files.read("notes.txt")["content"], "first")
        self.assertIsNotNone(restored["checkpoint"])
        self.files.restore(restored["checkpoint"])
        self.assertEqual(self.files.read("notes.txt")["content"], "second")

    def test_trash_is_recoverable(self):
        self.files.write("notes.txt", "keep this")
        checkpoint = self.files.trash("notes.txt")["checkpoint"]
        self.assertFalse((self.files.workspace / "notes.txt").exists())
        self.files.restore(checkpoint)
        self.assertEqual(self.files.read("notes.txt")["content"], "keep this")
        with self.assertRaises(ValueError):
            self.files.restore(checkpoint)

    def test_restore_does_not_replace_a_new_file_after_trash(self):
        self.files.write("notes.txt", "old")
        checkpoint = self.files.trash("notes.txt")["checkpoint"]
        self.files.write("notes.txt", "new")
        with self.assertRaises(FileExistsError):
            self.files.restore(checkpoint)
        self.assertEqual(self.files.read("notes.txt")["content"], "new")

    def test_protected_paths_and_device_names(self):
        for path in (
            "../escape.txt",
            "folder/../../escape.txt",
            ".env",
            ".git/config",
            "CON.txt",
            "folder/NUL",
            "file.txt:secret",
            "folder./note.txt",
            "node_modules/pkg.txt",
        ):
            with self.subTest(path=path), self.assertRaises(PermissionError):
                self.files.write(path, "no")

    def test_absolute_path_outside_workspace(self):
        with self.assertRaises(PermissionError):
            self.files.write(str(Path(self.temporary.name) / "outside.txt"), "no")

    def test_symlink_escape(self):
        self.files.mkdir("safe")
        outside = Path(self.temporary.name) / "outside"
        outside.mkdir()
        link = self.files.workspace / "escape"
        try:
            link.symlink_to(outside, target_is_directory=True)
        except OSError:
            self.skipTest("Creating symlinks is not permitted on this host.")
        with self.assertRaises(PermissionError):
            self.files.write("escape/no.txt", "no")

    def test_root_and_bulk_deletion_are_protected(self):
        self.files.mkdir("folder")
        with self.assertRaises(PermissionError):
            self.files.trash(".")
        with self.assertRaises(FileNotFoundError):
            self.files.trash("folder")

    def test_copy_and_move_do_not_overwrite(self):
        self.files.write("source.txt", "content")
        self.files.copy("source.txt", "copy.txt")
        with self.assertRaises(FileExistsError):
            self.files.move("source.txt", "copy.txt")
        self.assertTrue((self.files.workspace / "source.txt").exists())
        moved = self.files.move("source.txt", "moved.txt")
        self.assertFalse((self.files.workspace / "source.txt").exists())
        self.files.restore(moved["checkpoint"])
        self.assertEqual(self.files.read("source.txt")["content"], "content")

    def test_text_size_limit(self):
        with self.assertRaises(ValueError):
            self.files.write("large.txt", "x" * 1_000_001)

    def test_knowledge_preserves_file_and_line_citations(self):
        self.files.write("research/notes.md", "Introduction\nIndustrial robotics project\n")
        result = KnowledgeAgent(self.files, self.store).search("robotics project")
        self.assertEqual(result["matches"][0]["path"], "research/notes.md")
        self.assertEqual(result["matches"][0]["line"], 2)

    def test_search_skips_hidden_files(self):
        self.files.mkdir("safe")
        (self.files.workspace / ".env").write_text("secret robotics", encoding="utf-8")
        result = KnowledgeAgent(self.files, self.store).search("robotics")
        self.assertEqual(result["matches"], [])

    def test_memory_survives_reopening(self):
        self.store.remember("project", "AURA foundation")
        self.store.add_message("user", "AURA status?")
        reopened = Store(self.store.path.parent)
        self.assertEqual(reopened.recall("foundation")["notes"][0]["key"], "project")
        self.assertEqual(reopened.history()[0]["content"], "AURA status?")


if __name__ == "__main__":
    unittest.main()
