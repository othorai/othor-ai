# SPDX-License-Identifier: Apache-2.0
"""The three writers of the Business Model document (D3–D5): PDF (WeasyPrint, the bundled fonts,
the brief PDF's local-only fetcher), Markdown and Word. Each renders the same `Doc` and adds
nothing; the same Doc gives the same bytes (no clock: the fonts and the Word file's dates are the
document's own date).

The owner's text is escaped in each: HTML-escaped in the PDF's template, `<` and `>` as entities
in Markdown (no HTML passes through), and written by the library in Word (never pasted XML).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import zipfile
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from othor.bm_document.build import WORKED, Doc

FORMATS = {
    "pdf": "application/pdf",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "md": "text/markdown; charset=utf-8",
}
# the Markdown's comment line: "<!-- othor-bm 1 · document BM-7Q4K · v42 -->"
MARK = "othor-bm 1"


def md_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def to_markdown(doc: Doc) -> bytes:
    out = [
        f"# {md_escape(doc.title)}",
        "",
        f"<!-- {MARK} · document {doc.doc_id} · v{doc.version} -->",
        f"*{md_escape(doc.subtitle)} · document {doc.doc_id}*",
        "",
    ]
    for p in doc.intro:
        out += [md_escape(p), ""]
    out += ["## Contents", ""]
    out += [f"{s.number}. {s.title} ({s.span})" for s in doc.sections]
    out.append("")
    for sec in doc.sections:
        out += [f"## {sec.number} · {sec.title}", ""]
        if sec.intro:
            out += [md_escape(sec.intro), ""]
        if not sec.entries:
            out += ["*None yet.*", ""]
        for e in sec.entries:
            out.append(f"### {e.ref} · {md_escape(e.title)}")
            for f in e.fields:
                label = f.label + (WORKED if f.worked else "")
                out.append(f"- {label}: {md_escape(f.value)}".rstrip())
            if e.set_by:
                out.append(f"- Set by: {e.set_by[1]} · {e.set_by[2]}")
            out.append("")
    out += ["— Othor AI", ""]
    return "\n".join(out).encode("utf-8")


# --- Word ----------------------------------------------------------------------------------------


def to_docx(doc: Doc) -> bytes:
    from docx import Document
    from docx.shared import Pt

    d = Document()
    when = dt.datetime.combine(doc.made_on, dt.time(), tzinfo=dt.UTC)
    cp = d.core_properties
    cp.title, cp.author, cp.last_modified_by = doc.title, "Othor AI", "Othor AI"
    cp.identifier = doc.doc_id  # read back first on upload
    cp.keywords = f"{MARK} · document {doc.doc_id} · v{doc.version}"
    cp.subject = f"{doc.company} · Business Model v{doc.version}"
    cp.created = cp.modified = when.replace(tzinfo=None)
    cp.revision = 1
    cp.comments = ""
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(10.5)
    d.add_heading(doc.title, 0)
    d.add_paragraph(f"{doc.subtitle} · document {doc.doc_id}")
    for p in doc.intro:
        d.add_paragraph(p)
    d.add_heading("Contents", 2)
    for s in doc.sections:
        d.add_paragraph(f"{s.number} · {s.title} ({s.span})", style="List Number")
    for sec in doc.sections:
        d.add_heading(f"{sec.number} · {sec.title}", 2)
        if sec.intro:
            d.add_paragraph(sec.intro)
        if not sec.entries:
            d.add_paragraph("None yet.")
        for e in sec.entries:
            d.add_heading(f"{e.ref} · {e.title}", 3)
            for f in e.fields:
                para = d.add_paragraph(style="List Bullet")
                lead = para.add_run(f"{f.label}{WORKED if f.worked else ''}: ")
                lead.bold = True
                para.add_run(f.value)
            if e.set_by:
                para = d.add_paragraph(style="List Bullet")
                para.add_run("Set by: ").bold = True
                para.add_run(f"{e.set_by[1]} · {e.set_by[2]}")
    d.add_paragraph("— Othor AI")
    footer = d.sections[0].footer.paragraphs[0]
    footer.text = doc.footer
    buf = io.BytesIO()
    d.save(buf)
    return _fixed_zip(buf.getvalue(), doc.made_on)


def _fixed_zip(raw: bytes, day: dt.date) -> bytes:
    """The Word file's zip with every entry dated to the document's day, in a fixed order: the
    library stamps the clock's time, so two downloads a second apart differed."""
    src = zipfile.ZipFile(io.BytesIO(raw))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for info in src.infolist():
            fixed = zipfile.ZipInfo(
                info.filename, date_time=(day.year, day.month, day.day, 0, 0, 0)
            )
            fixed.compress_type = zipfile.ZIP_DEFLATED
            fixed.external_attr = 0o600 << 16
            z.writestr(fixed, src.read(info.filename))
    return out.getvalue()


# --- PDF -----------------------------------------------------------------------------------------

HERE = Path(__file__).resolve().parents[1] / "web" / "pdf"
env = Environment(
    loader=FileSystemLoader(str(HERE)),
    autoescape=select_autoescape(["html"]),
    undefined=StrictUndefined,
)


def css_string(text: str) -> str:
    """Text inside a CSS string (the page footer): quotes, backslashes and `<` escaped."""
    out = text.replace("\\", "\\\\").replace('"', '\\"').replace("<", "\\3c ")
    return " ".join(out.split())


def pdf_html(doc: Doc) -> str:
    from othor.web.brief_pdf import FONTS

    return env.get_template("bm_document.html").render(
        doc=doc,
        footer=css_string(doc.footer),
        paper="A4" if doc.currency == "INR" else "letter",
        fonts={p.stem: p.as_uri() for p in sorted(FONTS.glob("Inter-*.ttf"))},
        worked=WORKED,
    )


def to_pdf(doc: Doc) -> bytes:
    import weasyprint  # type: ignore[import-untyped]

    from othor.web.brief_pdf import LocalOnlyFetcher, fonts_dated

    html = pdf_html(doc)
    ident = hashlib.sha256(html.encode()).digest()[:16]
    with fonts_dated(doc.made_on):
        return bytes(
            weasyprint.HTML(
                string=html, base_url=str(HERE), url_fetcher=LocalOnlyFetcher()
            ).write_pdf(pdf_identifier=ident, uncompressed_pdf=False)
        )


def render(doc: Doc, fmt_: str) -> bytes:
    writer: dict[str, Any] = {"pdf": to_pdf, "docx": to_docx, "md": to_markdown}
    return bytes(writer[fmt_](doc))


def export(
    s: Any, settings: Any, company: Any, fmt_: str, *, actor: str, today: dt.date
) -> tuple[Doc, bytes]:
    """One download: the document built and rendered, kept as a `bm_export` row (its id, the
    version and run, what each entry said, the file's hash) and its event. Never the content in
    the event, only ids, counts and the hash."""
    from othor.bm_document.build import build
    from othor.core.events import record_event
    from othor.ontology.models import BmExport

    if fmt_ not in FORMATS:
        raise ValueError(fmt_)
    doc = build(s, settings, company, today)
    data = render(doc, fmt_)
    row = BmExport(
        doc_id=doc.doc_id,
        version=doc.version,
        run_id=doc.run_id,
        format=fmt_,
        entries=doc.snapshot(),
        file_sha256=hashlib.sha256(data).hexdigest(),
        created_by=actor,
    )
    s.add(row)
    s.flush()
    record_event(
        s,
        actor=actor,
        action="ontology.document_exported",
        object_type="bm_export",
        object_id=row.id,
        after={
            "format": fmt_,
            "version": doc.version,
            "run": str(doc.run_id) if doc.run_id else None,
            "entries": len(doc.entries()),
            "document": doc.doc_id,
        },
    )
    return doc, data
