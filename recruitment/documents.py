"""Text extraction from uploaded documents: PDF, DOCX, TXT and Markdown.

Design notes
------------
* DOCX is parsed with the standard library only (a .docx is a zip of XML),
  including paragraphs, tables, headers and footers.
* PDF uses ``pypdf`` when it is installed (``pip install -r requirements.txt``)
  because real-world PDFs use compressed object streams and subset fonts that
  need a proper parser. A small standard-library fallback handles simple,
  text-based PDFs when pypdf is absent, and says so clearly when it cannot.
* Scanned/image-only PDFs contain no text layer; they need OCR first. That is
  reported as an error rather than silently producing an empty CV.
* Extracted text is returned to the browser for the user to review and edit
  before saving, so evidence quotes always come from text a human has seen.
"""
from __future__ import annotations

import io
import re
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
SUPPORTED_EXTENSIONS = (".pdf", ".docx", ".txt", ".md")

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class ExtractionError(ValueError):
    """Raised with a user-facing message when text cannot be extracted."""


def extract_text(filename: str, data: bytes) -> str:
    if not data:
        raise ExtractionError("The uploaded file is empty.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ExtractionError("File is larger than the 10 MB upload limit.")

    suffix = Path(filename or "").suffix.lower()
    if suffix in (".txt", ".md"):
        text = _extract_plain_text(data)
    elif suffix == ".docx":
        text = _extract_docx(data)
    elif suffix == ".pdf":
        text = _extract_pdf(data)
    elif suffix == ".doc":
        raise ExtractionError(
            "Old-style .doc files are not supported. Please save the document "
            "as .docx or PDF and upload it again.")
    else:
        raise ExtractionError(
            f"Unsupported file type '{suffix or filename}'. "
            "Please upload a PDF, DOCX, TXT or Markdown file.")

    text = _tidy(text)
    if len(text) < 20:
        raise ExtractionError(
            "Almost no text could be extracted from that file. If it is a "
            "scanned document, run OCR on it first, or paste the text instead.")
    return text


def _tidy(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return "\n".join(line.strip() for line in text.split("\n")).strip()


def _extract_plain_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


# --------------------------------------------------------------------------
# DOCX (standard library: zip + XML)
# --------------------------------------------------------------------------
def _docx_part_text(xml_bytes: bytes) -> list[str]:
    root = ElementTree.fromstring(xml_bytes)
    paragraphs: list[str] = []
    for paragraph in root.iter(f"{_W_NS}p"):
        pieces: list[str] = []
        for node in paragraph.iter():
            if node.tag == f"{_W_NS}t" and node.text:
                pieces.append(node.text)
            elif node.tag == f"{_W_NS}tab":
                pieces.append("\t")
            elif node.tag in (f"{_W_NS}br", f"{_W_NS}cr"):
                pieces.append("\n")
        line = "".join(pieces).strip()
        if line:
            paragraphs.append(line)
    return paragraphs


def _extract_docx(data: bytes) -> str:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ExtractionError("That file is not a valid DOCX document.") from exc

    # Guard against zip bombs before decompressing anything.
    if sum(info.file_size for info in archive.infolist()) > 50 * 1024 * 1024:
        raise ExtractionError("That DOCX file expands to an unreasonable size.")

    names = archive.namelist()
    if "word/document.xml" not in names:
        raise ExtractionError("That file is not a valid DOCX document.")

    # Prefer python-docx when available; fall back to the stdlib parser.
    try:
        import docx  # type: ignore

        document = docx.Document(io.BytesIO(data))
        lines = [p.text for p in document.paragraphs if p.text.strip()]
        for table in document.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    lines.append(" | ".join(cells))
        if lines:
            return "\n".join(lines)
    except ImportError:
        pass
    except Exception:
        pass  # fall through to the stdlib parser below

    lines: list[str] = []
    # Headers/footers first (contact details often live there), then the body.
    extras = sorted(n for n in names
                    if re.fullmatch(r"word/(header|footer)\d*\.xml", n))
    for part in extras + ["word/document.xml"]:
        try:
            lines.extend(_docx_part_text(archive.read(part)))
        except ElementTree.ParseError:
            continue
    return "\n".join(lines)


# --------------------------------------------------------------------------
# PDF (pypdf when installed; small stdlib fallback otherwise)
# --------------------------------------------------------------------------
def _extract_pdf(data: bytes) -> str:
    if not data.lstrip().startswith(b"%PDF"):
        raise ExtractionError("That file is not a valid PDF document.")
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError:
        text = _extract_pdf_fallback(data)
        if len(_tidy(text)) < 20:
            raise ExtractionError(
                "Could not extract text from that PDF with the built-in "
                "parser. Install the PDF dependency with "
                "'pip install -r requirements.txt' and try again, or paste "
                "the text instead. Scanned PDFs also need OCR first.")
        return text

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            try:
                reader.decrypt("")
            except Exception as exc:
                raise ExtractionError(
                    "That PDF is password-protected. Please upload an "
                    "unprotected copy.") from exc
        pages = [(page.extract_text() or "") for page in reader.pages]
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError(f"Could not read that PDF ({exc.__class__.__name__}).") from exc
    return "\n\n".join(pages)


def _pdf_string(raw: bytes) -> str:
    """Decode a PDF literal-string body, handling escapes and UTF-16BE."""
    out = bytearray()
    i = 0
    escapes = {ord("n"): 10, ord("r"): 13, ord("t"): 9,
               ord("b"): 8, ord("f"): 12, ord("("): 40, ord(")"): 41, ord("\\"): 92}
    while i < len(raw):
        byte = raw[i]
        if byte == 0x5C and i + 1 < len(raw):  # backslash escape
            nxt = raw[i + 1]
            if nxt in escapes:
                out.append(escapes[nxt])
                i += 2
            elif 48 <= nxt <= 55:  # up to 3 octal digits
                j = i + 1
                while j < len(raw) and j < i + 4 and 48 <= raw[j] <= 55:
                    j += 1
                out.append(int(raw[i + 1:j], 8) & 0xFF)
                i = j
            elif nxt in (10, 13):  # line continuation
                i += 2
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(byte)
            i += 1
    if out[:2] == b"\xfe\xff":
        return bytes(out[2:]).decode("utf-16-be", errors="replace")
    if len(out) > 1 and out[0] == 0:  # UTF-16BE without BOM
        return bytes(out).decode("utf-16-be", errors="replace")
    return bytes(out).decode("cp1252", errors="replace")


def _extract_pdf_fallback(data: bytes) -> str:
    """Best-effort text extraction for simple text-based PDFs.

    Handles FlateDecode content streams and the Tj / TJ / ' / \" text-showing
    operators. It is not a full PDF parser — pypdf is the supported path.
    """
    chunks: list[str] = []
    for match in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", data, re.DOTALL):
        raw = match.group(1)
        try:
            content = zlib.decompress(raw)
        except zlib.error:
            content = raw
        if b"Tj" not in content and b"TJ" not in content:
            continue
        # Tokenise literal strings, hex strings and operators of interest.
        token_re = re.compile(
            rb"\((?:\\.|[^()\\])*\)|<([0-9A-Fa-f\s]+)>|\b(Tj|TJ|Td|TD|T\*)\b|('|\")")
        pending: list[str] = []
        for token in token_re.finditer(content):
            hex_digits, operator, quote_op = token.groups()
            whole = token.group(0)
            if whole.startswith(b"("):
                pending.append(_pdf_string(whole[1:-1]))
            elif hex_digits is not None:
                cleaned = re.sub(rb"\s", b"", hex_digits)
                if len(cleaned) % 2:
                    cleaned += b"0"
                pending.append(_pdf_string(bytes.fromhex(cleaned.decode())))
            elif operator in (b"Tj", b"TJ") or quote_op:
                if pending:
                    chunks.append("".join(pending))
                    pending = []
            elif operator in (b"Td", b"TD", b"T*"):
                chunks.append("\n")
    return " ".join(chunks)
