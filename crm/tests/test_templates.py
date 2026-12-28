from io import BytesIO
import unittest
from docx import Document
from openpyxl import Workbook, load_workbook
from reportlab.pdfgen.canvas import Canvas
from pypdf import PdfReader

from app.partner_models import Mapping
from app.template_engine import validate_file, fill


class TemplateTest(unittest.TestCase):
    def test_docx(self):
        doc = Document()
        doc.add_paragraph("Client {{customer}}")
        data = BytesIO()
        doc.save(data)
        validate_file(data.getvalue(), "docx")
        result = fill(data.getvalue(), "docx", "tokens",
                      [Mapping(source="customer", target="customer")], {"customer": "Test"})
        self.assertEqual(Document(BytesIO(result)).paragraphs[0].text, "Client Test")
        with self.assertRaises(ValueError):
            fill(data.getvalue(), "docx", "tokens", [Mapping(source="customer", target="missing")], {"customer": "Test"})

    def test_xlsx(self):
        wb = Workbook()
        wb.active.title = "Foaie"
        data = BytesIO()
        wb.save(data)
        validate_file(data.getvalue(), "xlsx")
        result = fill(data.getvalue(), "xlsx", "tokens",
                      [Mapping(source="customer", target="Foaie!A1")], {"customer": "=text"})
        cell = load_workbook(BytesIO(result)).active["A1"]
        self.assertEqual(cell.value, "=text")
        self.assertEqual(cell.data_type, "s")
        wb.active["A1"] = "=1+1"
        data = BytesIO()
        wb.save(data)
        with self.assertRaises(ValueError):
            validate_file(data.getvalue(), "xlsx")

    def test_pdf_form_and_position(self):
        data = BytesIO()
        canvas = Canvas(data)
        canvas.acroForm.textfield(name="client", x=50, y=700, width=200, height=20)
        canvas.showPage()
        canvas.save()
        validate_file(data.getvalue(), "pdf")
        result = fill(data.getvalue(), "pdf", "form", [Mapping(source="customer", target="client")],
                      {"customer": "Test"})
        self.assertEqual(PdfReader(BytesIO(result)).get_fields()["client"]["/V"], "Test")
        result = fill(data.getvalue(), "pdf", "position",
                      [Mapping(source="customer", page=0, x=50, y=650)], {"customer": "Test"})
        self.assertEqual(len(PdfReader(BytesIO(result)).pages), 1)


if __name__ == "__main__":
    unittest.main()
