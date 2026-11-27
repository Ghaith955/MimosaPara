"""Imprime les guides HTML de docs/guides en PDF (Edge headless) et remplit les numéros de page du sommaire.

    python portable/imprimer_guides.py        (nécessite : pip install pypdfium2)

Deux passes : la 1re impression sert à trouver la page de chaque chapitre, qui est écrite dans le sommaire
du fichier HTML ; la 2e impression produit le PDF final.
"""
import html
import os
import re
import subprocess
import tempfile
from pathlib import Path

import pypdfium2

GUIDES = Path(__file__).resolve().parent.parent / "docs" / "guides"
EDGE = next(p for p in (
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft/Edge/Application/msedge.exe",
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft/Edge/Application/msedge.exe",
) if p.exists())
TOC_LINE = re.compile(r'(<li><span class="num">\d+</span><a href="#(\w+)">([^<]*)</a><span class="pg">)\d*(</span></li>)')


def squash(text):
    return " ".join(text.replace("\u2019", "'").split())


def print_pdf(source, pdf, profile):
    pdf.unlink(missing_ok=True)
    subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", f"--user-data-dir={profile}",
                    "--no-pdf-header-footer", "--virtual-time-budget=5000",
                    f"--print-to-pdf={pdf}", source.as_uri()], check=True, capture_output=True)


def chapter_pages(pdf, source_html):
    pages = [squash(page.get_textpage().get_text_range()) for page in pypdfium2.PdfDocument(pdf)]
    found, start = {}, 2  # le sommaire est en page 2 : on cherche à partir de la page 3
    for anchor, title in ((m.group(2), squash(html.unescape(m.group(3)))) for m in TOC_LINE.finditer(source_html)):
        for i in range(start, len(pages)):
            if title in pages[i]:
                found[anchor] = i + 1
                start = i
                break
        else:
            raise SystemExit(f"Chapitre introuvable dans {pdf.name} : {title}")
    return found, len(pages)


with tempfile.TemporaryDirectory() as profile:
    for name in ("Guide_Vendeuse", "Guide_Admin"):
        source, pdf = GUIDES / f"{name}.html", GUIDES / f"{name}.pdf"
        print_pdf(source, pdf, profile)
        text = source.read_text(encoding="utf-8")
        pages, _ = chapter_pages(pdf, text)
        source.write_text(TOC_LINE.sub(lambda m: f"{m.group(1)}{pages[m.group(2)]}{m.group(4)}", text), encoding="utf-8")
        print_pdf(source, pdf, profile)
        check, total = chapter_pages(pdf, source.read_text(encoding="utf-8"))
        assert check == pages, f"la pagination a changé entre les deux passes : {pages} / {check}"
        print(f"{pdf}  {total} pages, {pdf.stat().st_size / 1024 / 1024:.1f} Mo  sommaire : {pages}")
