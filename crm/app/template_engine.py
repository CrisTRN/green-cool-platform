"""Completare deterministă a șabloanelor pasive, fără executare de macrocomenzi."""
from io import BytesIO
import re
from zipfile import ZipFile, BadZipFile

TOKEN = re.compile(r"\{\{([A-Za-z0-9_]{1,60})\}\}")


def validate_archive(data, format):
    try:
        with ZipFile(BytesIO(data)) as archive:
            items = archive.infolist()
            if len(items) > 3000 or sum(i.file_size for i in items) > 40 * 1024 * 1024:
                raise ValueError("Arhivă prea mare.")
            names = [i.filename.lower() for i in items]
            if any(any(bad in n for bad in ("vbaproject", "activex", "embeddings/", "externallinks/",
                                              "connections.xml", "querytables/", "customui/")) for n in names):
                raise ValueError("Șablonul conține elemente active.")
            required = "word/document.xml" if format == "docx" else "xl/workbook.xml"
            if required not in names:
                raise ValueError("Format de arhivă invalid.")
            for item in items:
                if item.filename.lower().endswith((".xml", ".rels")):
                    xml = archive.read(item)
                    if re.search(br"<!DOCTYPE|<!ENTITY|TargetMode\s*=\s*['\"]External", xml, re.I):
                        raise ValueError("Referințele externe și entitățile XML nu sunt permise.")
                    if re.search(br"<(?:\w+:)?(?:instrText|fldSimple|altChunk|object)(?:\s|>)", xml):
                        raise ValueError("Câmpurile active nu sunt permise.")
                    if format == "xlsx" and re.search(br"<(?:\w+:)?f(?:\s|>)", xml):
                        raise ValueError("Șabloanele cu formule necesită o copie cu valori fixe.")
    except BadZipFile as exc:
        raise ValueError("Arhivă invalidă.") from exc


def pdf_reader(data):
    from pypdf import PdfReader
    try:
        reader = PdfReader(BytesIO(data), strict=True)
        if reader.is_encrypted or len(reader.pages) > 100:
            raise ValueError("PDF criptat sau prea lung.")
        visited = set()
        def visit(obj, depth=0):
            if depth > 80:
                raise ValueError("Structură PDF prea complexă.")
            if hasattr(obj, "idnum"):
                key = (obj.idnum, obj.generation)
                if key in visited:
                    return
                visited.add(key)
                if len(visited) > 30000:
                    raise ValueError("Structură PDF prea complexă.")
                obj = obj.get_object()
            if isinstance(obj, dict):
                if any(k in obj for k in ("/OpenAction", "/AA", "/JS", "/JavaScript", "/XFA", "/EmbeddedFiles",
                                           "/EmbeddedFile", "/RichMedia", "/Launch")):
                    raise ValueError("PDF-ul conține elemente active.")
                if str(obj.get("/S", "")) in ("/JavaScript", "/Launch", "/GoToR", "/SubmitForm",
                                                "/ImportData", "/URI", "/Rendition"):
                    raise ValueError("Acțiunile PDF nu sunt permise.")
                for value in obj.values():
                    visit(value, depth + 1)
            elif isinstance(obj, (list, tuple)):
                for value in obj:
                    visit(value, depth + 1)
        visit(reader.trailer)
        return reader
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("PDF invalid.") from exc


def validate_file(data, format):
    if not data or len(data) > 8 * 1024 * 1024:
        raise ValueError("Fișierul depășește limita de 8 MB sau este gol.")
    if format in ("docx", "xlsx"):
        validate_archive(data, format)
    elif format == "pdf":
        pdf_reader(data)
    else:
        raise ValueError("Format neacceptat.")


def paragraphs(document):
    def container(obj):
        yield from obj.paragraphs
        for table in obj.tables:
            for row in table.rows:
                for cell in row.cells:
                    yield from container(cell)
    yield from container(document)
    for section in document.sections:
        yield from container(section.header)
        yield from container(section.footer)


def fill(data, format, mode, mapping, values):
    for m in mapping:
        if not values.get(m.source):
            raise ValueError("Câmp lipsă în dosar: " + m.source)
    out = BytesIO()
    if format == "docx" and mode == "tokens":
        from docx import Document
        document = Document(BytesIO(data))
        replacements = {m.target: str(values[m.source]) for m in mapping}
        found = set()
        for paragraph in paragraphs(document):
            for run in paragraph.runs:
                def replace(match):
                    key = match.group(1)
                    if key not in replacements:
                        raise ValueError("Marcaj nemapat: " + key)
                    found.add(key)
                    return replacements[key]
                if TOKEN.search(run.text):
                    run.text = TOKEN.sub(replace, run.text)
        if found != set(replacements):
            raise ValueError("Marcaj DOCX absent sau împărțit între fragmente de text.")
        document.save(out)
    elif format == "xlsx" and mode == "tokens":
        from openpyxl import load_workbook
        workbook = load_workbook(BytesIO(data), keep_links=False)
        for m in mapping:
            try:
                sheet, address = m.target.rsplit("!", 1)
                if not re.fullmatch(r"[A-Z]{1,3}[1-9][0-9]{0,5}", address):
                    raise ValueError()
                cell = workbook[sheet][address]
                cell.value = str(values[m.source])
                cell.data_type = "s"
            except (KeyError, ValueError, IndexError) as exc:
                raise ValueError("Celulă XLSX invalidă: " + m.target) from exc
        workbook.save(out)
    elif format == "pdf" and mode in ("form", "position"):
        from pypdf import PdfWriter
        reader = pdf_reader(data)
        writer = PdfWriter(clone_from=reader)
        if mode == "form":
            fields = reader.get_fields() or {}
            for m in mapping:
                if m.target not in fields or str(fields[m.target].get("/FT")) != "/Tx":
                    raise ValueError("Câmp PDF text absent: " + m.target)
            fields = {m.target: str(values[m.source]) for m in mapping}
            for page in writer.pages:
                if page.get("/Annots"):
                    writer.update_page_form_field_values(page, fields, auto_regenerate=False)
        else:
            from reportlab.pdfgen.canvas import Canvas
            from pypdf import PdfReader
            from .documents import register_font
            register_font()
            for index in sorted({m.page for m in mapping if m.page is not None}):
                if index >= len(writer.pages):
                    raise ValueError("Pagină PDF inexistentă.")
                page = writer.pages[index]
                width, height = float(page.mediabox.width), float(page.mediabox.height)
                overlay = BytesIO()
                canvas = Canvas(overlay, pagesize=(width, height))
                for m in [m for m in mapping if m.page == index]:
                    if m.x is None or m.y is None or m.x >= width or m.y >= height:
                        raise ValueError("Poziție PDF invalidă.")
                    canvas.setFont("GreenMontserrat", m.size)
                    canvas.drawString(m.x, m.y, str(values[m.source]))
                canvas.save()
                page.merge_page(PdfReader(overlay).pages[0])
            if any(m.page is None for m in mapping):
                raise ValueError("Pagina este obligatorie.")
        writer.write(out)
    else:
        raise ValueError("Mod de mapare incompatibil cu formatul.")
    return out.getvalue()
