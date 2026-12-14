"""Word (.docx): Text extrahieren und Begriffe durch Balken ersetzen."""
from __future__ import annotations

import re
from collections.abc import Iterator

import docx
from docx.document import Document
from docx.text.paragraph import Paragraph

BLOCK = "█"


def _paragraphs(doc: Document) -> Iterator[Paragraph]:
    def walk(container):
        yield from container.paragraphs
        for table in getattr(container, "tables", []):
            for row in table.rows:
                for cell in row.cells:
                    yield from walk(cell)

    yield from walk(doc)
    for section in doc.sections:
        for part in (section.header, section.footer, section.first_page_header,
                     section.first_page_footer, section.even_page_header, section.even_page_footer):
            if part is not None and not part.is_linked_to_previous:
                yield from walk(part)


def extract_text(path: str) -> str:
    return "\n".join(p.text for p in _paragraphs(docx.Document(path)))


def _redact_paragraph(par: Paragraph, pattern: re.Pattern) -> int:
    runs = par.runs
    if not runs:
        return 0
    full = "".join(r.text for r in runs)
    matches = list(pattern.finditer(full))
    if not matches:
        return 0
    chars = list(full)
    for m in matches:
        for i in range(m.start(), m.end()):
            if not chars[i].isspace():
                chars[i] = BLOCK
    new = "".join(chars)
    pos = 0  # Formatierung je Run erhalten
    for r in runs:
        n = len(r.text)
        r.text = new[pos:pos + n]
        pos += n
    return len(matches)


def redact(src: str, dst: str, terms: list[str]) -> int:
    terms = [t for t in set(terms) if t.strip()]
    doc = docx.Document(src)
    count = 0
    if terms:
        alts = "|".join(r"\s+".join(re.escape(w) for w in t.split()) for t in sorted(terms, key=len, reverse=True))
        # nur ganze Wörter – nie Buchstaben mitten in einem Wort
        pattern = re.compile(r"(?<!\w)(?:" + alts + r")(?!\w)", re.IGNORECASE)
        for par in _paragraphs(doc):
            count += _redact_paragraph(par, pattern)
    cp = doc.core_properties
    for attr in ("author", "last_modified_by", "title", "subject", "keywords", "comments", "category"):
        setattr(cp, attr, "")
    doc.save(dst)
    return count
