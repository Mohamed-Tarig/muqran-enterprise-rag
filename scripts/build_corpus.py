"""Render the simulated Muqran enterprise corpus into knowledge-source folders.

The corpus is authored as Markdown revisions under ``corpus/documents`` and
described in ``corpus/catalog.toml``. This script renders the revision that is
current at ``--as-of`` into the document's real-world format (Markdown wiki
page, Word document, PDF, or scanned PDF without a text layer) and writes one
``manifest.json`` per source, matching what ``FilesystemConnector`` reads.

Output is byte-for-byte deterministic: rebuilding the same snapshot must not
change content hashes, or every build would register spurious new versions.

    uv run python -m scripts.build_corpus --as-of 2026-12-01 \\
        --out ../muqran-knowledge-sources
"""

import argparse
import io
import json
import os
import tomllib
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import docx
import pymupdf
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from markdown_it import MarkdownIt

CORPUS_ROOT = Path(__file__).resolve().parent.parent / "corpus"
CATALOG_PATH = CORPUS_ROOT / "catalog.toml"
DOCUMENTS_ROOT = CORPUS_ROOT / "documents"

FORMATS = {
    "md": ("md", "text/markdown"),
    "docx": (
        "docx",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ),
    "pdf": ("pdf", "application/pdf"),
    "scanned-pdf": ("pdf", "application/pdf"),
}

# Fixed timestamps keep DOCX/PDF bytes stable across builds.
FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
FIXED_PDF_DATE = "D:20260101000000Z"

DEFAULT_FONT_DIRS = (
    os.environ.get("MUQRAN_FONT_DIR", ""),
    "/mnt/c/Windows/Fonts",
    "/usr/share/fonts/truetype/msttcorefonts",
)
FONT_FILE = "tahoma.ttf"


@dataclass(frozen=True)
class Revision:
    file: str
    source_updated_at: datetime
    effective_from: datetime | None


@dataclass(frozen=True)
class CatalogDocument:
    external_id: str
    source: str
    title: str
    department: str
    language: str
    access_group: str
    document_type: str
    format: str
    revisions: tuple[Revision, ...]

    @property
    def directory(self) -> Path:
        return DOCUMENTS_ROOT / self.source

    def revision_at(self, as_of: datetime) -> Revision | None:
        """Latest revision published on or before ``as_of``."""
        published = [r for r in self.revisions if r.source_updated_at <= as_of]
        return max(published, key=lambda r: r.source_updated_at, default=None)

    def output_name(self) -> str:
        extension, _ = FORMATS[self.format]
        return f"{self.external_id.lower()}.{extension}"


def load_catalog(path: Path = CATALOG_PATH) -> list[CatalogDocument]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    documents = []

    for item in data["documents"]:
        if item["format"] not in FORMATS:
            raise ValueError(f"{item['external_id']}: unknown format {item['format']}")

        revisions = tuple(
            Revision(
                file=rev["file"],
                source_updated_at=datetime.fromisoformat(rev["source_updated_at"]),
                effective_from=(
                    datetime.fromisoformat(rev["effective_from"])
                    if rev.get("effective_from")
                    else None
                ),
            )
            for rev in item["revisions"]
        )

        documents.append(
            CatalogDocument(
                external_id=item["external_id"],
                source=item["source"],
                title=item["title"],
                department=item["department"],
                language=item["language"],
                access_group=item["access_group"],
                document_type=item["document_type"],
                format=item["format"],
                revisions=revisions,
            )
        )

    return documents


# --- Renderers -------------------------------------------------------------


def _markdown() -> MarkdownIt:
    return MarkdownIt("commonmark").enable("table")


def render_docx(markdown_text: str, language: str) -> bytes:
    """Render Markdown into a Word document with real headings and tables."""
    document = docx.Document()
    rtl = language == "ar"

    props = document.core_properties
    fixed = datetime(2026, 1, 1)
    props.author = "Muqran Technologies"
    props.last_modified_by = "Muqran Technologies"
    props.created = fixed
    props.modified = fixed
    props.revision = 1

    tokens = _markdown().parse(markdown_text)
    i = 0
    list_style = None

    while i < len(tokens):
        token = tokens[i]

        if token.type == "heading_open":
            level = int(token.tag[1])
            paragraph = document.add_heading(tokens[i + 1].content, level=level)
            _set_rtl(paragraph, rtl)
            i += 3
            continue

        if token.type in ("bullet_list_open", "ordered_list_open"):
            list_style = (
                "List Bullet" if token.type == "bullet_list_open" else "List Number"
            )
        elif token.type in ("bullet_list_close", "ordered_list_close"):
            list_style = None

        elif token.type == "paragraph_open":
            text = tokens[i + 1].content
            paragraph = document.add_paragraph(text, style=list_style)
            _set_rtl(paragraph, rtl)
            i += 3
            continue

        elif token.type == "table_open":
            rows, i = _collect_table(tokens, i)
            table = document.add_table(rows=len(rows), cols=len(rows[0]))
            table.style = "Table Grid"
            for r, row in enumerate(rows):
                for c, cell_text in enumerate(row):
                    table.cell(r, c).text = cell_text
                    for paragraph in table.cell(r, c).paragraphs:
                        _set_rtl(paragraph, rtl)
            continue

        elif token.type == "fence":
            paragraph = document.add_paragraph(token.content.rstrip("\n"))
            for run in paragraph.runs:
                run.font.name = "Consolas"

        i += 1

    buffer = io.BytesIO()
    document.save(buffer)
    return _normalize_zip(buffer.getvalue())


def _set_rtl(paragraph, rtl: bool) -> None:
    if not rtl:
        return

    paragraph.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    properties = paragraph._p.get_or_add_pPr()
    bidi = properties.makeelement(qn("w:bidi"), {})
    properties.append(bidi)

    for run in paragraph.runs:
        run_properties = run._r.get_or_add_rPr()
        run_properties.append(run_properties.makeelement(qn("w:rtl"), {}))


def _collect_table(tokens, start: int) -> tuple[list[list[str]], int]:
    rows: list[list[str]] = []
    current: list[str] | None = None
    i = start

    while tokens[i].type != "table_close":
        token = tokens[i]
        if token.type == "tr_open":
            current = []
        elif token.type == "tr_close":
            rows.append(current)
        elif token.type == "inline" and current is not None:
            current.append(token.content)
        i += 1

    return rows, i + 1


def _normalize_zip(data: bytes) -> bytes:
    """Rewrite a ZIP container with fixed timestamps (DOCX determinism)."""
    source = zipfile.ZipFile(io.BytesIO(data))
    output = io.BytesIO()

    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            fixed = zipfile.ZipInfo(info.filename, date_time=FIXED_ZIP_TIME)
            fixed.compress_type = zipfile.ZIP_DEFLATED
            fixed.external_attr = 0o644 << 16
            target.writestr(fixed, source.read(info.filename))

    return output.getvalue()


def _font_archive() -> pymupdf.Archive:
    for directory in DEFAULT_FONT_DIRS:
        if directory and (Path(directory) / FONT_FILE).is_file():
            return pymupdf.Archive(directory)

    raise FileNotFoundError(
        f"{FONT_FILE} not found; set MUQRAN_FONT_DIR to a folder that contains it"
    )


PDF_CSS = """
@font-face { font-family: body; src: url(FONT_FILE); }
* { font-family: body; font-size: 10.5pt; line-height: 1.35; }
h1 { font-size: 17pt; } h2 { font-size: 13.5pt; } h3 { font-size: 11.5pt; }
table { border-collapse: collapse; }
td, th { border: 1px solid #444; padding: 3px 6px; }
pre { font-size: 9pt; }
""".replace("FONT_FILE", FONT_FILE)

PAGE_RECT = pymupdf.paper_rect("a4")
CONTENT_RECT = PAGE_RECT + (56, 64, -56, -64)


def render_pdf(markdown_text: str, language: str) -> bytes:
    """Lay out Markdown as a multi-page A4 PDF with a real text layer."""
    html = _markdown().render(markdown_text)
    if language == "ar":
        html = f'<div dir="rtl" style="text-align: right">{html}</div>'

    story = pymupdf.Story(html=html, user_css=PDF_CSS, archive=_font_archive())
    buffer = io.BytesIO()
    writer = pymupdf.DocumentWriter(buffer)

    more = True
    while more:
        device = writer.begin_page(PAGE_RECT)
        more, _ = story.place(CONTENT_RECT)
        story.draw(device)
        writer.end_page()

    writer.close()
    return _finalize_pdf(pymupdf.open("pdf", buffer.getvalue()))


def render_scanned_pdf(markdown_text: str, language: str) -> bytes:
    """Rasterize the PDF so it has no text layer, like a scanned paper form."""
    text_pdf = pymupdf.open("pdf", render_pdf(markdown_text, language))
    scanned = pymupdf.open()

    for page in text_pdf:
        pixmap = page.get_pixmap(dpi=110, colorspace=pymupdf.csGRAY)
        new_page = scanned.new_page(width=page.rect.width, height=page.rect.height)
        new_page.insert_image(new_page.rect, stream=pixmap.tobytes("png"))

    return _finalize_pdf(scanned)


def _finalize_pdf(document: pymupdf.Document) -> bytes:
    document.set_metadata(
        {
            "producer": "Muqran Document Services",
            "creator": "Muqran Document Services",
            "creationDate": FIXED_PDF_DATE,
            "modDate": FIXED_PDF_DATE,
        }
    )
    return document.tobytes(garbage=3, deflate=True, no_new_id=True)


RENDERERS = {
    "md": lambda text, language: text.encode("utf-8"),
    "docx": render_docx,
    "pdf": render_pdf,
    "scanned-pdf": render_scanned_pdf,
}


# --- Build -------------------------------------------------------------------


def build(as_of: datetime, out_dir: Path) -> dict[str, int]:
    """Render every document current at ``as_of`` and write source manifests.

    Everything is rendered in memory first; files are written only if all
    renders succeed, so a failure never leaves new document bytes next to an
    old manifest. Manifests are written last.
    """
    catalog = load_catalog()
    manifests: dict[str, list[dict]] = {}
    outputs: list[tuple[Path, bytes]] = []
    stats = {"rendered": 0, "not_yet_published": 0}

    for item in catalog:
        revision = item.revision_at(as_of)
        manifests.setdefault(item.source, [])

        if revision is None:
            stats["not_yet_published"] += 1
            continue

        markdown_text = (item.directory / revision.file).read_text(encoding="utf-8")
        content = RENDERERS[item.format](markdown_text, item.language)
        outputs.append((out_dir / item.source / item.output_name(), content))

        manifests[item.source].append(
            {
                "external_id": item.external_id,
                "title": item.title,
                "path": item.output_name(),
                "department": item.department,
                "language": item.language,
                "access_group": item.access_group,
                "document_type": item.document_type,
                "source_updated_at": revision.source_updated_at.isoformat(),
                "effective_from": (
                    revision.effective_from.isoformat()
                    if revision.effective_from
                    else None
                ),
            }
        )
        stats["rendered"] += 1

    for path, content in outputs:
        _write_if_changed(path, content)

    for source, entries in manifests.items():
        entries.sort(key=lambda entry: entry["external_id"])
        manifest = json.dumps({"documents": entries}, ensure_ascii=False, indent=2)
        _write_if_changed(out_dir / source / "manifest.json", manifest.encode() + b"\n")

    return stats


def _write_if_changed(path: Path, content: bytes) -> None:
    if path.exists() and path.read_bytes() == content:
        return

    # Write to a temporary file and rename, so readers never see partial files.
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_bytes(content)
    os.replace(temporary, path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--as-of",
        required=True,
        type=datetime.fromisoformat,
        help="Snapshot date, e.g. 2026-12-01 (Riyadh time assumed if no offset)",
    )
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    as_of = args.as_of
    if as_of.tzinfo is None:
        as_of = as_of.replace(
            tzinfo=datetime.fromisoformat("2026-01-01T00:00:00+03:00").tzinfo
        )

    stats = build(as_of, args.out.expanduser().resolve())
    print(f"Corpus snapshot {as_of.date()}: {stats}")


if __name__ == "__main__":
    main()
