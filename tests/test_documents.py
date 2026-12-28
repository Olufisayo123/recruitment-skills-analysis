"""Run with: python3 -m unittest discover -s tests -v"""
import io
import os
import sys
import unittest
import zipfile
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from recruitment.documents import ExtractionError, extract_text

CV_LINES = [
    "Alex Example — Data Analyst",
    "Four years of Python experience building reporting pipelines.",
    "Wrote SQL queries daily and presented findings to stakeholders.",
]


def make_docx(lines):
    paragraphs = "".join(
        f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in lines)
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/'
        f'wordprocessingml/2006/main"><w:body>{paragraphs}</w:body></w:document>')
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", document_xml)
    return buffer.getvalue()


def make_pdf(lines):
    """Build a minimal but valid one-page PDF with a FlateDecode text stream."""
    text_ops = ["BT /F1 12 Tf 72 720 Td"]
    for i, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        text_ops.append(f"({escaped}) Tj")
        if i < len(lines) - 1:
            text_ops.append("0 -16 Td")
    text_ops.append("ET")
    stream = zlib.compress("\n".join(text_ops).encode("cp1252"))

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() +
        b" /Filter /FlateDecode >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
        b"/Encoding /WinAnsiEncoding >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += f"{offset:010d} 00000 n \n".encode()
    out += (f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref}\n%%EOF").encode()
    return bytes(out)


class TestExtraction(unittest.TestCase):
    def test_docx(self):
        text = extract_text("cv.docx", make_docx(CV_LINES))
        for line in CV_LINES:
            self.assertIn(line, text)

    def test_pdf(self):
        text = extract_text("cv.pdf", make_pdf(CV_LINES))
        self.assertIn("Python experience", text)
        self.assertIn("SQL queries", text)

    def test_plain_text(self):
        text = extract_text("cv.txt", "\n".join(CV_LINES).encode())
        self.assertIn("Data Analyst", text)

    def test_rejects_old_doc_and_unknown_types(self):
        with self.assertRaises(ExtractionError):
            extract_text("cv.doc", b"not really a doc file at all........")
        with self.assertRaises(ExtractionError):
            extract_text("cv.exe", b"MZ......................")

    def test_rejects_corrupt_files(self):
        with self.assertRaises(ExtractionError):
            extract_text("cv.docx", b"this is not a zip archive........")
        with self.assertRaises(ExtractionError):
            extract_text("cv.pdf", b"this is not a pdf document......")

    def test_rejects_empty_and_oversized(self):
        with self.assertRaises(ExtractionError):
            extract_text("cv.pdf", b"")
        with self.assertRaises(ExtractionError):
            extract_text("cv.txt", b"x" * (10 * 1024 * 1024 + 1))


if __name__ == "__main__":
    unittest.main()
