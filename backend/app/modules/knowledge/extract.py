"""File type sniffing and text extraction. Pure apart from reading the bytes it is given.

The type comes from the bytes, not the browser's claim: `%PDF-` is a PDF; otherwise UTF-8
text without NUL bytes is text (markdown when the name says .md). Anything else is refused."""

import io
import re
from dataclasses import dataclass

from app.core.errors import AppError
from app.modules.knowledge.models import DocumentKind


class UnsupportedFile(AppError):
    status = 415
    code = "unsupported_file_type"
    title = "Unsupported file type"


@dataclass(frozen=True)
class Sniffed:
    kind: DocumentKind
    mime_type: str


MARKDOWN_EXT = (".md", ".markdown", ".mdown")


def sniff(data: bytes, filename: str) -> Sniffed:
    if data.startswith(b"%PDF-"):
        return Sniffed(DocumentKind.pdf, "application/pdf")
    if b"\x00" not in data[:8192]:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            if filename.lower().endswith(MARKDOWN_EXT):
                return Sniffed(DocumentKind.markdown, "text/markdown")
            return Sniffed(DocumentKind.text, "text/plain")
    raise UnsupportedFile("Upload a PDF, a markdown file or a plain-text file.")


@dataclass(frozen=True)
class Extracted:
    pages: list[tuple[int, str]]
    page_count: int | None

    @property
    def text(self) -> str:
        return "\f".join(t for _, t in self.pages)


def extract(data: bytes, kind: DocumentKind) -> Extracted:
    """Text by page for a PDF (pypdf), or the whole decoded file. Raises ValueError when a
    PDF can't be read; a PDF without a text layer (a scan) yields empty pages."""
    if kind != DocumentKind.pdf:
        text = data.decode("utf-8").replace("\r\n", "\n")
        return Extracted([(1, text)], None)
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ValueError("The PDF is password-protected.")
        pages = []
        for i, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            pages.append((i, re.sub(r"-\n(?=[a-z])", "", text)))
    except PdfReadError as exc:
        raise ValueError(f"The PDF could not be read: {exc}") from exc
    return Extracted(pages, len(pages))


def pages_from_text(text: str, kind: DocumentKind) -> list[tuple[int, str]]:
    """The stored text back into pages (PDF pages are joined by form feeds)."""
    if kind != DocumentKind.pdf:
        return [(1, text)]
    return list(enumerate(text.split("\f"), start=1))
