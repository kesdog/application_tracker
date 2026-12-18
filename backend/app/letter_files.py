"""Text-only letter ingestion: never retain uploaded PDF objects or active content."""
from io import BytesIO
from pathlib import Path
from threading import RLock
import unicodedata
from xml.sax.saxutils import escape

from pypdf import PdfReader
import reportlab
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer

from app.applications import InvalidApplication

MAX_LETTER_BYTES = 2 * 1024 * 1024
MAX_LETTER_TEXT = 30000
MAX_LETTER_PAGES = 12
_pdf_lock = RLock()


def clean_text(value: str) -> str:
    value = unicodedata.normalize('NFC', value.replace('\r\n', '\n').replace('\r', '\n'))
    value = ''.join(c for c in value if c in '\n\t' or unicodedata.category(c) not in {'Cc', 'Cf', 'Cs'})
    value = value.strip()
    if not value or len(value) > MAX_LETTER_TEXT:
        raise InvalidApplication('Letters must contain 1–30,000 characters of readable text.')
    return value


def pdf_bytes(body: str) -> bytes:
    body = clean_text(body)
    with _pdf_lock:
        if 'LetterVera' not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont('LetterVera', str(Path(reportlab.__file__).parent / 'fonts' / 'Vera.ttf')))
        glyphs = pdfmetrics.getFont('LetterVera').face.charToGlyph
        if any(ord(c) not in glyphs for c in body if not c.isspace()):
            raise InvalidApplication('This PDF font does not support some characters. Save as text instead.')
        output = BytesIO()
        style = ParagraphStyle('Letter', fontName='LetterVera', fontSize=11, leading=17,
                               spaceAfter=12, splitLongWords=True)
        story = []
        for paragraph in body.split('\n\n'):
            story.extend([Paragraph(escape(paragraph).replace('\n', '<br/>').replace('\t', '    '), style), Spacer(1, 3)])
        SimpleDocTemplate(output, pagesize=(595.28, 841.89), leftMargin=56, rightMargin=56,
                          topMargin=56, bottomMargin=56, title='Motivation letter', author='').build(story)
        return output.getvalue()


def read_upload(raw: bytes, filename: str) -> str:
    if not raw or len(raw) > MAX_LETTER_BYTES:
        raise InvalidApplication('Upload a non-empty PDF or UTF-8 TXT letter no larger than 2 MiB.')
    suffix = Path(filename).suffix.lower()
    try:
        if suffix == '.txt':
            return clean_text(raw.decode('utf-8-sig'))
        if suffix != '.pdf' or not raw.startswith(b'%PDF-'):
            raise InvalidApplication('Upload a readable PDF or UTF-8 TXT letter.')
        reader = PdfReader(BytesIO(raw), strict=True)
        if reader.is_encrypted or not 1 <= len(reader.pages) <= MAX_LETTER_PAGES:
            raise InvalidApplication('Use an unencrypted PDF with at most 12 pages.')
        parts, length = [], 0
        for page in reader.pages:
            # Bound decompressed streams before invoking text extraction.
            content = page.get_contents()
            if content and len(content.get_data()) > 4 * MAX_LETTER_BYTES:
                raise InvalidApplication('The PDF page is too complex. Upload a TXT version instead.')
            part = page.extract_text(extraction_mode='layout') or ''
            length += len(part)
            if length > MAX_LETTER_TEXT:
                raise InvalidApplication('Letters must contain at most 30,000 characters.')
            parts.append(part)
        return clean_text('\n\n'.join(parts))
    except InvalidApplication:
        raise
    except Exception:
        raise InvalidApplication('This file has no readable text or is invalid. Upload a readable PDF or UTF-8 TXT letter.') from None


def sanitize(raw: bytes, filename: str) -> bytes:
    body = read_upload(raw, filename)
    return pdf_bytes(body) if Path(filename).suffix.lower() == '.pdf' else body.encode('utf-8')
