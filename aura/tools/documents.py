"""Local Office/PDF creation and text extraction, with no executable document content."""

import csv
import importlib.util
import io
import zipfile
from html import escape

from aura.models import Tool

MODULES = {".docx": "docx", ".pptx": "pptx", ".xlsx": "openpyxl", ".pdf": "reportlab"}


class DocumentAgent:
    def __init__(self, files):
        self.files = files

    @staticmethod
    def capabilities():
        return {
            extension: bool(importlib.util.find_spec(module))
            for extension, module in MODULES.items()
        }

    @staticmethod
    def sections(value):
        if not 1 <= len(value) <= 20:
            raise ValueError("Use 1-20 document sections.")
        for section in value:
            if not isinstance(section, dict) or set(section) - {"heading", "body", "table"}:
                raise ValueError("Each section accepts heading, body and optional CSV table.")
            for key in ("heading", "body", "table"):
                if key in section and not isinstance(section[key], str):
                    raise ValueError("Section values must be text.")
            if len(section.get("heading", "")) > 300 or len(section.get("body", "")) > 20000:
                raise ValueError("Section headings allow 300 characters; bodies allow 20,000.")
            if section.get("table"):
                rows = list(csv.reader(io.StringIO(section["table"])))
                if len(rows) > 200 or any(
                    len(row) > 12 or any(len(cell) > 1000 for cell in row) for row in rows
                ):
                    raise ValueError(
                        "Tables allow 200 rows, 12 columns and 1,000 characters per cell."
                    )
        if sum(len(str(item)) for item in value) > 200_000:
            raise ValueError("Document content exceeds 200,000 characters.")
        return value

    def create(self, path, title, sections):
        target = self.files.path(path)
        if target.exists():
            raise FileExistsError("Document already exists. Choose a new name.")
        if not title.strip() or len(title) > 300:
            raise ValueError("Document title must be 1-300 characters.")
        sections = self.sections(sections)
        suffix = target.suffix.lower()
        if suffix not in MODULES:
            raise ValueError("Choose a .docx, .pdf, .pptx or .xlsx file.")
        if not self.capabilities()[suffix]:
            raise RuntimeError('Install document features: python -m pip install -e ".[documents]"')
        output = io.BytesIO()
        if suffix == ".docx":
            self.word(output, title, sections)
        elif suffix == ".pdf":
            self.pdf(output, title, sections)
        elif suffix == ".pptx":
            self.slides(output, title, sections)
        else:
            self.spreadsheet(output, title, sections)
        return self.files.write_binary(path, output.getvalue())

    @staticmethod
    def word(output, title, sections):
        from docx import Document
        from docx.shared import Inches, Pt, RGBColor

        document = Document()
        section = document.sections[0]
        section.top_margin = section.bottom_margin = Inches(0.75)
        document.styles["Normal"].font.name = "Calibri"
        document.styles["Normal"].font.size = Pt(11)
        document.add_heading(title, 0)
        for item in sections:
            if item.get("heading"):
                document.add_heading(item["heading"], 1)
            for paragraph in item.get("body", "").split("\n\n"):
                if paragraph:
                    document.add_paragraph(paragraph)
            if item.get("table"):
                rows = list(csv.reader(io.StringIO(item["table"])))
                if rows:
                    table = document.add_table(rows=0, cols=max(map(len, rows)))
                    table.style = "Light Shading Accent 1"
                    for row in rows:
                        cells = table.add_row().cells
                        for index, value in enumerate(row):
                            cells[index].text = value
        document.styles["Heading 1"].font.color.rgb = RGBColor.from_string("215C68")
        document.save(output)

    @staticmethod
    def pdf(output, title, sections):
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        try:
            (title + "".join("".join(item.values()) for item in sections)).encode("cp1252")
        except UnicodeEncodeError as error:
            raise ValueError(
                "PDF export currently supports Western European text. "
                "Choose Word for Hindi or other Unicode text."
            ) from error
        styles = getSampleStyleSheet()
        styles["Normal"].leading = 15
        content = [Paragraph(escape(title), styles["Title"]), Spacer(1, 18)]
        for item in sections:
            if item.get("heading"):
                content.append(Paragraph(escape(item["heading"]), styles["Heading2"]))
            for paragraph in item.get("body", "").split("\n\n"):
                if paragraph:
                    content.extend(
                        [
                            Paragraph(escape(paragraph).replace("\n", "<br/>"), styles["Normal"]),
                            Spacer(1, 10),
                        ]
                    )
            if item.get("table"):
                rows = list(csv.reader(io.StringIO(item["table"])))
                if rows:
                    columns = max(map(len, rows))
                    if columns > 8:
                        raise ValueError(
                            "PDF tables support up to eight columns. Choose Excel for wider tables."
                        )
                    rows = [row + [""] * (columns - len(row)) for row in rows]
                    table = Table(
                        [
                            [Paragraph(escape(value), styles["Normal"]) for value in row]
                            for row in rows
                        ],
                        repeatRows=1,
                        colWidths=[(A4[0] - 96) / columns] * columns,
                    )
                    table.setStyle(
                        TableStyle(
                            [
                                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e1eef0")),
                                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#b8cdd0")),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("TOPPADDING", (0, 0), (-1, -1), 7),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                            ]
                        )
                    )
                    content.extend([table, Spacer(1, 12)])
        SimpleDocTemplate(
            output, pagesize=A4, leftMargin=48, rightMargin=48, topMargin=48, bottomMargin=48
        ).build(content)

    @staticmethod
    def slides(output, title, sections):
        from pptx import Presentation
        from pptx.dml.color import RGBColor
        from pptx.util import Inches, Pt

        deck = Presentation()
        deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
        first = deck.slides.add_slide(deck.slide_layouts[0])
        first.shapes.title.text = title
        first.placeholders[1].text = ""
        for item in sections:
            text = item.get("body", "")
            if item.get("table"):
                text += "\n" + "\n".join(
                    " | ".join(row) for row in csv.reader(io.StringIO(item["table"]))
                )
            fragments = []
            for line in text.splitlines():
                fragments.extend(line[index : index + 90] for index in range(0, len(line), 90))
            fragments = fragments or [""]
            for offset in range(0, len(fragments), 6):
                if len(deck.slides) >= 150:
                    raise ValueError(
                        "Presentation export allows up to 150 slides. Shorten the content."
                    )
                slide = deck.slides.add_slide(deck.slide_layouts[1])
                slide.shapes.title.text = (item.get("heading") or title) + (
                    " (continued)" if offset else ""
                )
                body = slide.placeholders[1].text_frame
                body.clear()
                for index, text in enumerate(fragments[offset : offset + 6]):
                    paragraph = body.paragraphs[0] if index == 0 else body.add_paragraph()
                    paragraph.text = text
                    paragraph.font.size = Pt(22)
        for slide in deck.slides:
            for paragraph in slide.shapes.title.text_frame.paragraphs:
                paragraph.font.size = Pt(32)
                paragraph.font.color.rgb = RGBColor.from_string("215C68")
        deck.save(output)

    @staticmethod
    def spreadsheet(output, title, sections):
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill

        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "Report"
        sheet.append([title])
        for item in sections:
            if item.get("heading"):
                sheet.append([item["heading"]])
            if item.get("table"):
                if item.get("body"):
                    for line in item["body"].splitlines():
                        sheet.append([line])
                for row in csv.reader(io.StringIO(item["table"])):
                    # Imported data must not become a spreadsheet formula or DDE command.
                    sheet.append(
                        [
                            "'" + value if value.startswith(("=", "+", "-", "@")) else value
                            for value in row
                        ]
                    )
            elif item.get("body"):
                for line in item["body"].splitlines():
                    sheet.append([line])
            sheet.append([])
        sheet.freeze_panes = "A2"
        for cell in sheet[1]:
            cell.fill = PatternFill("solid", fgColor="215C68")
            cell.font = Font(color="FFFFFF", bold=True, size=14)
        for column in sheet.columns:
            width = min(55, max(18, max(len(str(cell.value or "")) for cell in column) + 2))
            sheet.column_dimensions[column[0].column_letter].width = width
            for cell in column:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                cell.alignment = Alignment(wrap_text=True, vertical="top")
        workbook.save(output)

    def extract(self, path):
        source = self.files.checked_file(path)
        suffix = source.suffix.lower()
        if suffix in (".docx", ".xlsx", ".pptx"):
            with zipfile.ZipFile(source) as archive:
                if sum(item.file_size for item in archive.infolist()) > 100_000_000:
                    raise ValueError("Expanded document exceeds 100 MB.")
        if suffix == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(source)
            if reader.is_encrypted:
                raise ValueError("Encrypted PDFs require an unlocked local copy.")
            if len(reader.pages) > 100:
                raise ValueError("PDF extraction is limited to 100 pages.")
            text = "\n".join(page.extract_text() or "" for page in reader.pages)
        elif suffix == ".docx":
            from docx import Document

            document = Document(source)
            text = "\n".join(paragraph.text for paragraph in document.paragraphs)
            text += "\n" + "\n".join(
                " | ".join(cell.text for cell in row.cells)
                for table in document.tables
                for row in table.rows
            )
        elif suffix == ".pptx":
            from pptx import Presentation

            text = "\n".join(
                shape.text
                for slide in Presentation(source).slides
                for shape in slide.shapes
                if shape.has_text_frame
            )
        elif suffix == ".xlsx":
            from openpyxl import load_workbook

            workbook = load_workbook(source, read_only=True, data_only=True)
            try:
                parts = []
                for sheet in workbook:
                    for row in sheet.iter_rows(max_row=1000, max_col=30, values_only=True):
                        parts.append(" | ".join(str(cell) for cell in row if cell is not None))
                text = "\n".join(parts)
            finally:
                workbook.close()
        else:
            return self.files.read(path)
        return {"message": text[:30000], "content": text[:30000], "path": path}

    def tools(self):
        return [
            Tool(
                "documents.create",
                "Create a new Word/PDF/PowerPoint/Excel file with title and text sections.",
                {"path": str, "title": str, "sections": list},
                self.create,
            ),
            Tool(
                "documents.read",
                "Extract text from a workspace PDF, Word, PowerPoint or Excel file.",
                {"path": str},
                self.extract,
            ),
        ]
