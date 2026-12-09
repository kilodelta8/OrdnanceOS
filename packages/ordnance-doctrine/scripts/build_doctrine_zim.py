#!/usr/bin/env python3
#==========================================
# @author: John S. Durham
# @date: 2026-12-09
# @file: build_doctrine_zim.py
# @description: Pure-stdlib offline HTML site generator and Kiwix ZIM archive compiler (`ordnance-doctrine.zim`) for OrdnanceOS Field Doctrine.
# @andMore: Package ordnance-doctrine (repo kilodelta8/OrdnanceOS); enforces strict zero-CDN offline invariant, renders Markdown/TXT/HTML/PDF sources into dark tactical HTML with inline JS search, emits SHA-256 manifests, and invokes zimwriterfs; GPLv3.
#==========================================
"""Build OrdnanceOS Field Doctrine offline HTML tree and Kiwix ZIM archive (`ordnance-doctrine.zim`).

@brief Compiles curated public-release emergency communications, FEMA ICS/NIMS,
       AUXCOMM/NIFOG, U.S. Army FMs/TCs, and Civil Defense reference documents into
       a self-contained dark-mode HTML tree and optional Kiwix `.zim` archive.
@note Zero external CDN dependencies: CSS, inline search JavaScript, and the 48x48
      PNG favicon are generated purely with Python 3 stdlib so pages render identically
      in air-gapped field environments via `ordnance-kiwix.service` (`127.0.0.1:8088`).
@note License: GPLv3
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

## Ordered doctrine taxonomy tuples `(directory_slug, display_label, summary_description)`.
CATEGORIES: list[tuple[str, str, str]] = [
    ("fema_ics_nims", "FEMA ICS / NIMS", "Incident Command System forms, ICS-205/213, and NIMS structure"),
    ("auxcomm", "CISA AUXCOMM / NIFOG", "Auxiliary communications interoperability channels and procedures"),
    ("army_manuals", "U.S. Army FMs / TCs", "Public-release land navigation, HF NVIS comms, survival, and first aid"),
    ("civil_defense", "Civil Defense & SDF", "EAS/SAME codes, fallout shelter SOPs, and emergency net protocols"),
]

## Self-contained low-glare dark stylesheet written to `style.css` (zero external font/CDN imports).
DARK_CSS = """\
:root {
  --bg: #121b28;
  --surface: #1a2638;
  --border: #2f435e;
  --crimson: #8b1e24;
  --gold: #c9a227;
  --text: #eae6df;
  --muted: #a6b2c2;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.6;
}
header {
  background: #0e1621;
  border-bottom: 3px solid var(--crimson);
  padding: 1rem 1.5rem;
}
header h1 {
  margin: 0;
  font-size: 1.4rem;
  color: var(--gold);
  letter-spacing: 0.04em;
}
header p { margin: 0.25rem 0 0; color: var(--muted); font-size: 0.92rem; }
nav {
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  padding: 0.75rem 1.5rem;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}
nav a {
  color: var(--text);
  text-decoration: none;
  padding: 0.3rem 0.65rem;
  border-radius: 4px;
  border: 1px solid var(--border);
  font-size: 0.9rem;
}
nav a:hover { border-color: var(--gold); color: var(--gold); }
main { max-width: 960px; margin: 1.5rem auto; padding: 0 1.25rem 3rem; }
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 1rem;
}
.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-top: 3px solid var(--gold);
  border-radius: 6px;
  padding: 1rem 1.15rem;
}
.card h2 { margin-top: 0; font-size: 1.15rem; color: var(--gold); }
.card a { color: var(--text); text-decoration: none; }
.card a:hover { color: var(--gold); text-decoration: underline; }
.search-box {
  width: 100%;
  padding: 0.65rem 0.9rem;
  margin-bottom: 1.25rem;
  border-radius: 6px;
  border: 1px solid var(--border);
  background: #0e1621;
  color: var(--text);
  font-size: 1rem;
}
article {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 6px;
  padding: 1.5rem;
}
article h1, article h2, article h3 { color: var(--gold); }
code {
  background: #0e1621;
  border: 1px solid var(--border);
  padding: 0.1rem 0.35rem;
  border-radius: 4px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
pre {
  background: #0e1621;
  border: 1px solid var(--border);
  padding: 0.9rem;
  border-radius: 6px;
  overflow-x: auto;
}
iframe.pdf-frame {
  width: 100%;
  height: 78vh;
  border: 1px solid var(--border);
  border-radius: 6px;
  background: #0e1621;
}
footer {
  text-align: center;
  color: var(--muted);
  font-size: 0.85rem;
  padding: 1.5rem;
  border-top: 1px solid var(--border);
}
"""


def write_minimal_png_favicon(path: Path) -> None:
    """Write a valid 48x48 RGBA 1776 crimson/navy/gold `favicon.png` with zero external deps.

    @brief Encodes raw PNG `IHDR`, zlib-compressed `IDAT`, and `IEND` chunks directly
           via `struct` and `zlib` so `zimwriterfs --illustration=favicon.png` never
           depends on Pillow or ImageMagick during offline builds.
    @param path Destination path for the generated `favicon.png`.
    """
    w, h = 48, 48
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            border = x < 4 or x >= w - 4 or y < 4 or y >= h - 4
            if border:
                r, g, b, a = 0xC9, 0xA2, 0x27, 255
            elif y < h // 2:
                r, g, b, a = 0x16, 0x22, 0x33, 255
            else:
                r, g, b, a = 0x8B, 0x1E, 0x24, 255
            raw.extend((r, g, b, a))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b"")
    path.write_bytes(png)


def inline_md(text: str) -> str:
    """Escape HTML entities and format inline Markdown (`code`, **bold**, *italic*).

    @param text Raw single-line Markdown text.
    @return Escaped HTML fragment with inline markup rendered.
    """
    escaped = html.escape(text)
    escaped = re.sub(r"`([^`]+)`", r"<code>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", escaped)
    return escaped


def markdown_to_html(md: str) -> tuple[str, str]:
    """Convert subset Markdown (headings, paragraphs, lists, code fences) to offline HTML.

    @brief Pure-stdlib Markdown parser supporting `#`/`##`/`###` headings, unordered and
           ordered lists, fenced code blocks, and inline formatting without third-party libs.
    @param md Raw UTF-8 Markdown document text.
    @return Tuple `(document_title, body_html)` where `document_title` comes from the
            document's `# ` heading (defaulting to `'Field Reference'`).
    """
    lines = md.splitlines()
    title = "Field Reference"
    out: list[str] = []
    in_ul = False
    in_ol = False
    in_code = False
    code_buf: list[str] = []

    def close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    for raw in lines:
        if raw.strip().startswith("```"):
            if in_code:
                out.append("<pre><code>" + html.escape("\n".join(code_buf)) + "</code></pre>")
                code_buf.clear()
                in_code = False
            else:
                close_lists()
                in_code = True
            continue
        if in_code:
            code_buf.append(raw)
            continue

        s = raw.strip()
        if not s:
            close_lists()
            continue

        if s.startswith("# "):
            close_lists()
            title = s[2:].strip()
            out.append(f"<h1>{inline_md(title)}</h1>")
        elif s.startswith("## "):
            close_lists()
            out.append(f"<h2>{inline_md(s[3:].strip())}</h2>")
        elif s.startswith("### "):
            close_lists()
            out.append(f"<h3>{inline_md(s[4:].strip())}</h3>")
        elif s.startswith("- ") or s.startswith("* "):
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{inline_md(s[2:].strip())}</li>")
        elif re.match(r"^\d+\.\s+", s):
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            item = re.sub(r"^\d+\.\s+", "", s)
            out.append(f"<li>{inline_md(item)}</li>")
        else:
            close_lists()
            out.append(f"<p>{inline_md(s)}</p>")

    close_lists()
    if in_code:
        out.append("<pre><code>" + html.escape("\n".join(code_buf)) + "</code></pre>")
    return title, "\n".join(out)


def render_page(title: str, body: str, *, rel_root: str = "") -> str:
    """Wrap an HTML body fragment in the full zero-CDN OrdnanceOS Field Doctrine page chrome.

    @param title Page title inserted into `<title>`.
    @param body Inner HTML inserted inside `<main>`.
    @param rel_root Relative path prefix (`""` for root index, `"../"` for category subdirs).
    @return Complete HTML5 document string with relative local stylesheet and favicon links.
    """
    nav_links = [f'<a href="{rel_root}index.html">Home</a>']
    for slug, label, _ in CATEGORIES:
        nav_links.append(f'<a href="{rel_root}{slug}/index.html">{html.escape(label)}</a>')
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8" />\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1" />\n'
        f"  <title>{html.escape(title)} — OrdnanceOS Field Doctrine</title>\n"
        f'  <link rel="icon" type="image/png" href="{rel_root}favicon.png" />\n'
        f'  <link rel="stylesheet" href="{rel_root}style.css" />\n'
        "</head>\n"
        "<body>\n"
        "  <header>\n"
        "    <h1>ORDNANCEOS FIELD DOCTRINE</h1>\n"
        "    <p>100% Offline Emergency Communications, Incident Command &amp; Survival Library</p>\n"
        "  </header>\n"
        f"  <nav>{''.join(nav_links)}</nav>\n"
        f"  <main>{body}</main>\n"
        "  <footer>OrdnanceOS Offline Doctrine &bull; Zero External Dependencies &bull; GPLv3</footer>\n"
        "</body>\n"
        "</html>\n"
    )


def compute_sha256(path: Path) -> str:
    """Stream a file in 1 MiB chunks and return its lowercase hexadecimal SHA-256 digest.

    @param path File to hash.
    @return 64-character hex SHA-256 digest string.
    """
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def build_html_tree(sources_dir: Path, build_dir: Path) -> list[dict[str, str]]:
    """Generate the complete offline HTML tree from categorized source documents.

    @brief Recreates `build_dir`, writes local `style.css` and `favicon.png`, converts
           `.md`, `.txt`, `.html`/`.htm`, and `.pdf` files under each `CATEGORIES` folder,
           renders per-category index pages, and emits a root `index.html` with zero-dependency
           client-side search over `DOCS`.
    @param sources_dir Root input directory containing category subdirectories.
    @param build_dir Clean output staging directory for the static HTML tree.
    @return List of document index entries (`category`, `title`, `href`).
    @note Enforces the zero-CDN invariant: every asset link is strictly relative and local.
    """
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    (build_dir / "style.css").write_text(DARK_CSS, encoding="utf-8")
    write_minimal_png_favicon(build_dir / "favicon.png")

    all_docs: list[dict[str, str]] = []
    category_cards: list[str] = []

    for slug, label, desc in CATEGORIES:
        src_cat = sources_dir / slug
        out_cat = build_dir / slug
        out_cat.mkdir(parents=True, exist_ok=True)
        cat_items: list[str] = []

        if src_cat.is_dir():
            for src_file in sorted(src_cat.iterdir()):
                if not src_file.is_file() or src_file.name.startswith("."):
                    continue
                ext = src_file.suffix.lower()
                page_name = f"{src_file.stem}.html"
                out_page = out_cat / page_name

                if ext == ".md":
                    doc_title, body_html = markdown_to_html(src_file.read_text(encoding="utf-8"))
                    out_page.write_text(
                        render_page(doc_title, f"<article>{body_html}</article>", rel_root="../"),
                        encoding="utf-8",
                    )
                elif ext == ".txt":
                    doc_title = src_file.stem.replace("-", " ").replace("_", " ").title()
                    txt_html = f"<article><h1>{html.escape(doc_title)}</h1><pre>{html.escape(src_file.read_text(encoding='utf-8'))}</pre></article>"
                    out_page.write_text(render_page(doc_title, txt_html, rel_root="../"), encoding="utf-8")
                elif ext in (".html", ".htm"):
                    doc_title = src_file.stem.replace("-", " ").replace("_", " ").title()
                    shutil.copy2(src_file, out_page)
                elif ext == ".pdf":
                    doc_title = src_file.stem.replace("-", " ").replace("_", " ").title()
                    shutil.copy2(src_file, out_cat / src_file.name)
                    pdf_body = (
                        f"<article><h1>{html.escape(doc_title)}</h1>"
                        f'<p><a href="{html.escape(src_file.name)}">Open / Download PDF ({html.escape(src_file.name)})</a></p>'
                        f'<iframe class="pdf-frame" src="{html.escape(src_file.name)}" title="{html.escape(doc_title)}"></iframe>'
                        "</article>"
                    )
                    out_page.write_text(render_page(doc_title, pdf_body, rel_root="../"), encoding="utf-8")
                else:
                    continue

                rel_href = f"{slug}/{page_name}"
                all_docs.append({"category": label, "title": doc_title, "href": rel_href})
                cat_items.append(f'<li><a href="{html.escape(page_name)}">{html.escape(doc_title)}</a></li>')

        list_html = "<ul>" + "".join(cat_items) + "</ul>" if cat_items else "<p>No documents staged yet.</p>"
        cat_body = f"<article><h1>{html.escape(label)}</h1><p>{html.escape(desc)}</p>{list_html}</article>"
        (out_cat / "index.html").write_text(render_page(label, cat_body, rel_root="../"), encoding="utf-8")

        category_cards.append(
            f'<section class="card"><h2><a href="{slug}/index.html">{html.escape(label)}</a></h2>'
            f"<p>{html.escape(desc)}</p>"
            f"<p><strong>{len(cat_items)}</strong> document(s)</p></section>"
        )

    docs_json = json.dumps(all_docs)
    index_body = (
        '<input id="q" class="search-box" type="search" placeholder="Filter offline doctrine documents..." />'
        '<div id="results"></div>'
        f'<div class="grid">{"".join(category_cards)}</div>'
        "<script>"
        f"const DOCS={docs_json};"
        "const q=document.getElementById('q'),res=document.getElementById('results');"
        "q.addEventListener('input',()=>{"
        "const v=q.value.trim().toLowerCase();"
        "if(!v){res.innerHTML='';return;}"
        "const m=DOCS.filter(d=>(d.title+' '+d.category).toLowerCase().includes(v));"
        "res.innerHTML='<article><h3>Matches ('+m.length+')</h3><ul>'+m.map(d=>'<li><a href=\"'+d.href+'\">'+d.title+'</a> ('+d.category+')</li>').join('')+'</ul></article>';"
        "});"
        "</script>"
    )
    (build_dir / "index.html").write_text(render_page("Home", index_body, rel_root=""), encoding="utf-8")
    return all_docs


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint building the offline HTML tree and optionally compiling the `.zim` archive.

    @brief Parses `--sources`, `--build-dir`, `--output`, and `--dry-run`; generates the
           HTML tree; writes `html-tree.sha256` when `--dry-run` is active or `zimwriterfs`
           is absent; otherwise compiles `<output>.zim` and its `.sha256` sidecar.
    @param argv Optional argument list (defaults to `sys.argv[1:]`).
    @return Exit code `0` on success.
    """
    pkg_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Build OrdnanceOS Field Doctrine ZIM archive")
    parser.add_argument("--sources", default=str(pkg_root / "sources"), help="Input doctrine sources directory")
    parser.add_argument("--build-dir", default=str(pkg_root / "build/html"), help="Staging HTML output directory")
    parser.add_argument(
        "--output",
        default=str(pkg_root / "build/ordnance-doctrine.zim"),
        help="Output .zim file path",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Build and validate the offline HTML tree without invoking zimwriterfs",
    )
    args = parser.parse_args(argv)

    sources_dir = Path(args.sources)
    build_dir = Path(args.build_dir)
    out_zim = Path(args.output)

    docs = build_html_tree(sources_dir, build_dir)
    print(f"[ordnance-doctrine] Generated offline HTML tree ({len(docs)} documents) at {build_dir}")

    zimwriter = shutil.which("zimwriterfs")
    if args.dry_run or zimwriter is None:
        reason = "--dry-run specified" if args.dry_run else "zimwriterfs not installed"
        manifest = build_dir / "html-tree.sha256"
        lines = []
        for f in sorted(build_dir.rglob("*")):
            if f.is_file() and f != manifest:
                lines.append(f"{compute_sha256(f)}  {f.relative_to(build_dir)}")
        manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"[ordnance-doctrine] Skipped ZIM compilation ({reason}); wrote {manifest}")
        return 0

    out_zim.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        zimwriter,
        "--welcome=index.html",
        "--illustration=favicon.png",
        "--language=eng",
        "--title=OrdnanceOS Field Doctrine",
        "--description=Offline FEMA ICS/NIMS, AUXCOMM/NIFOG, U.S. Army FMs, and Civil Defense library",
        "--creator=OrdnanceOS",
        "--publisher=OrdnanceOS",
        str(build_dir),
        str(out_zim),
    ]
    subprocess.run(cmd, check=True)
    digest = compute_sha256(out_zim)
    sha_file = Path(f"{out_zim}.sha256")
    sha_file.write_text(f"{digest}  {out_zim.name}\n", encoding="utf-8")
    print(f"[ordnance-doctrine] Compiled {out_zim} (SHA-256: {digest})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
