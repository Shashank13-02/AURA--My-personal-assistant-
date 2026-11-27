import io
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path

from aura.app import Assistant
from aura.config import Config
from aura.tools.archives import ArchiveAgent


class FilesAndDocumentsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.app = Assistant(
            Config(workspace=root / "work", state_dir=root / "state", offline=True)
        )
        self.files, self.docs = self.app.files, self.app.documents
        self.archives = ArchiveAgent(self.files)

    def test_zip_round_trip_and_duplicates(self):
        self.files.write("project/notes.md", "Important content")
        self.archives.create("project", "backup.zip")
        self.archives.extract("backup.zip", "restored")
        self.assertEqual(self.files.read("restored/notes.md")["content"], "Important content")
        self.assertEqual(
            self.archives.duplicates()["groups"], [["project/notes.md", "restored/notes.md"]]
        )
        with self.assertRaises(FileExistsError):
            self.archives.extract("backup.zip", "restored")

    def make_zip(self, entries):
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w") as archive:
            for name, data in entries:
                archive.writestr(name, data)
        self.files.write_binary("unsafe.zip", output.getvalue())

    def test_zip_rejects_traversal_before_writing_any_file(self):
        self.make_zip([("safe.txt", "safe"), ("../escape.txt", "bad")])
        with self.assertRaises(PermissionError):
            self.archives.extract("unsafe.zip", "destination")
        self.assertFalse(self.files.path("destination").exists())

    def test_zip_rejects_links_and_conflicting_paths(self):
        link = zipfile.ZipInfo("link")
        link.create_system = 3
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.make_zip([(link, "../escape")])
        with self.assertRaises(PermissionError):
            self.archives.extract("unsafe.zip", "destination")
        self.files.path("unsafe.zip").unlink()
        self.make_zip([("file", "text"), ("file/note.txt", "conflict")])
        with self.assertRaises(PermissionError):
            self.archives.extract("unsafe.zip", "destination")
        self.assertFalse(self.files.path("destination").exists())

    def test_documents_round_trip_body_and_table(self):
        for suffix, available in self.docs.capabilities().items():
            if not available:
                continue
            with self.subTest(suffix=suffix):
                path = "documents/report" + suffix
                self.docs.create(
                    path,
                    "Project report",
                    [
                        {
                            "heading": "Findings",
                            "body": "Important content",
                            "table": "Name,Value\nSensor,Working",
                        }
                    ],
                )
                content = self.docs.extract(path)["content"]
                self.assertIn("Important content", content)
                self.assertIn("Sensor", content)
                self.assertIn("Working", content)
                with self.assertRaises(FileExistsError):
                    self.docs.create(path, "Another", [{}])

    def test_document_limits_and_pdf_unicode_fail_clearly(self):
        with self.assertRaises(ValueError):
            self.docs.create("report.docx", "Report", [{"table": ",".join(["cell"] * 13)}])
        if self.docs.capabilities()[".pdf"]:
            with self.assertRaisesRegex(ValueError, "Choose Word"):
                self.docs.create("report.pdf", "नमस्ते", [{"body": "नमस्ते"}])
            self.assertFalse(self.files.path("report.pdf").exists())

    def test_excel_never_executes_formulas_from_user_content(self):
        if not self.docs.capabilities()[".xlsx"]:
            self.skipTest("Document extra not installed")
        from openpyxl import load_workbook

        self.docs.create(
            "report.xlsx", "=1+1", [{"heading": "=2+2", "body": "=3+3", "table": "=4+4,Normal"}]
        )
        workbook = load_workbook(self.files.path("report.xlsx"))
        self.addCleanup(workbook.close)
        self.assertFalse(any(cell.data_type == "f" for row in workbook.active for cell in row))
