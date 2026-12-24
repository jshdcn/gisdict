#!/usr/bin/env python3
"""Build the static GIS dictionary site from dictionary.md.

Outputs three kinds of pages:
  /                 index: every term grouped by letter section, no definitions
  /h/<section>/     one page per letter section, all its terms with definitions
  /t/<slug>/        one page per term

The Markdown source stays the single file that is edited; this script only reads it.
"""

from __future__ import annotations

import argparse
import html
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

import latex2mathml.converter as tex2mathml
import markdown

DISPLAY_MATH_RE = re.compile(r"\$\$(.+?)\$\$", re.S)
INLINE_MATH_RE = re.compile(r"(?<!\$)\$([^$\n]+?)\$(?!\$)")

SECTION_RE = re.compile(r"^## \[(.+?)\]\s*$")
TERM_RE = re.compile(r"^### (.+?)\s*$")
ANCHOR_RE = re.compile(r'^<a id="([^"]+)"></a>\s*$')
LINK_RE = re.compile(r"\]\(#([^)]+)\)")

REPO = "https://github.com/jshdcn/gisdict"
SITE_TITLE = "GIS词典"


def slugify(title: str) -> str:
    s = title.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


@dataclass
class Term:
    title: str
    slug: str
    section: str
    body: list[str] = field(default_factory=list)
    section_slug: str = ""


@dataclass
class Section:
    label: str
    terms: list[Term] = field(default_factory=list)

    @property
    def slug(self) -> str:
        return slugify(self.label)


def parse(source: Path) -> list[Section]:
    sections: list[Section] = []
    by_label: dict[str, Section] = {}
    current_section: Section | None = None
    current_term: Term | None = None
    pending_anchors: list[str] = []
    anchors: dict[str, str] = {}

    for raw in source.read_text(encoding="utf-8").splitlines():
        line = raw.rstrip()

        anchor = ANCHOR_RE.match(line.strip())
        if anchor:
            pending_anchors.append(anchor.group(1))
            continue

        m = SECTION_RE.match(line)
        if m:
            label = m.group(1).strip()
            current_section = by_label.get(label)
            if current_section is None:
                current_section = Section(label)
                by_label[label] = current_section
                sections.append(current_section)
            current_term = None
            continue

        if line.startswith("## "):
            current_section = None
            current_term = None
            continue

        m = TERM_RE.match(line)
        if m:
            title = m.group(1).strip()
            slug = slugify(title)
            if not slug:
                raise SystemExit(f"无法为标题生成 slug: {title!r}")
            term = Term(title=title, slug=slug, section=current_section.label if current_section else "")
            if current_section is None:
                raise SystemExit(f"词条不属于任何字母分节: {title!r}")
            current_section.terms.append(term)
            for a in pending_anchors:
                anchors[a] = slug
            pending_anchors = []
            current_term = term
            continue

        if current_term is not None:
            current_term.body.append(line)

    slugs = [t.slug for s in sections for t in s.terms]
    dupes = {s for s in slugs if slugs.count(s) > 1}
    if dupes:
        raise SystemExit(f"slug 冲突: {sorted(dupes)}")
    if pending_anchors:
        raise SystemExit(f"文件末尾有未归属的锚点: {pending_anchors}")

    # Store anchors on the module-level map via return of a private attribute.
    parse.anchors = anchors  # type: ignore[attr-defined]
    return sections


def render_math(expr: str, display: bool) -> str:
    """LaTeX -> MathML, so the pages stay script-free and render natively."""
    try:
        mathml = tex2mathml.convert(expr.strip())
    except Exception:  # noqa: BLE001 - keep the source readable if conversion fails
        return ""
    if display and 'display="block"' not in mathml:
        mathml = mathml.replace("<math ", '<math display="block" ', 1)
    cls = "math-block" if display else "math-inline"
    return f'<span class="{cls}">{mathml}</span>'


def render_body(term: Term, anchors: dict[str, str], slug_section: dict[str, str], base: str) -> str:
    text = "\n".join(term.body).strip()
    if not text:
        return ""

    stash: list[str] = []

    def keep(expr: str, display: bool) -> str:
        rendered = render_math(expr, display)
        if not rendered:
            return expr
        stash.append(rendered)
        return f"@@MATH{len(stash) - 1}@@"

    text = DISPLAY_MATH_RE.sub(lambda m: keep(m.group(1), True), text)
    text = INLINE_MATH_RE.sub(lambda m: keep(m.group(1), False), text)

    def repl(m: re.Match[str]) -> str:
        target = m.group(1)
        slug = target if target not in anchors else anchors[target]
        return f"]({base}/{slug_section[slug]}/{slug}/)"

    text = LINK_RE.sub(repl, text)
    text = text.replace("\\&", "&")
    md = markdown.Markdown(extensions=[])
    out = md.convert(text)
    for i, rendered in enumerate(stash):
        out = out.replace(f"@@MATH{i}@@", rendered)
    return out


def page(title: str, body: str, base: str, sections: list[Section], active: str = "") -> str:
    nav = "\n".join(
        f'<a class="nav-item{" is-active" if s.label == active else ""}" href="{base}/{s.slug}/">[{html.escape(s.label)}]</a>'
        for s in sections
    )
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<link rel="stylesheet" href="{base}/style.css">
</head>
<body>
<header class="bar">
<button class="burger" id="burger" aria-label="目录" aria-expanded="false">
<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M3 6h18M3 12h18M3 18h18"/></svg>
</button>
<a class="brand" href="{base}/">{SITE_TITLE}</a>
</header>
<nav class="drawer" id="drawer">
<div class="drawer-inner">
<a class="nav-item{" is-active" if active == "" else ""}" href="{base}/">目录</a>
{nav}
</div>
</nav>
<div class="content">
<main>
{body}
<footer class="site-foot"><a href="{base}/license/">This site is open source</a>. <a href="{REPO}/edit/main/dictionary.md">Improve this page</a>.</footer>
</main>
</div>
<script>
(function () {{
  var body = document.body;
  var burger = document.getElementById('burger');
  if (window.matchMedia('(max-width: 900px)').matches) {{
    body.classList.add('collapsed');
  }}
  burger.setAttribute('aria-expanded', body.classList.contains('collapsed') ? 'false' : 'true');
  burger.addEventListener('click', function () {{
    body.classList.toggle('collapsed');
    burger.setAttribute('aria-expanded', body.classList.contains('collapsed') ? 'false' : 'true');
  }});
}})();
</script>
</body>
</html>
"""


def build(source: Path, out: Path, base: str) -> None:
    sections = parse(source)
    anchors: dict[str, str] = parse.anchors  # type: ignore[attr-defined]
    terms = [t for s in sections for t in s.terms]
    slug_section = {t.slug: s.slug for s in sections for t in s.terms}
    for s in sections:
        for t in s.terms:
            t.section_slug = s.slug  # type: ignore[attr-defined]

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    # index
    blocks = []
    for s in sections:
        links = "".join(
            f'<span class="ti"><a href="{base}/{s.slug}/{t.slug}/">{html.escape(t.title)}</a></span>'
            for t in s.terms
        )
        blocks.append(
            f'<section class="group">\n<h2><a href="{base}/{s.slug}/">[{html.escape(s.label)}]</a></h2>\n'
            f'<p class="terms">{links}</p>\n</section>'
        )
    body = (
        f'<h1 class="center">目录</h1>\n<hr class="rule">\n'
        + "\n".join(blocks)
        + f'\n<p class="colophon">共 {len(terms)} 条，按首字母分 {len(sections)} 节。</p>'
    )
    (out / "index.html").write_text(page(SITE_TITLE, body, base, sections), encoding="utf-8")

    # section pages
    for s in sections:
        parts = []
        for t in s.terms:
            parts.append(
                f'<div class="entry">\n<h3><a href="{base}/{s.slug}/{t.slug}/">{html.escape(t.title)}</a></h3>\n'
                f'<div class="def">{render_body(t, anchors, slug_section, base)}</div>\n</div>'
            )
        body = f'<h1 class="center">[{html.escape(s.label)}]</h1>\n<hr class="rule">\n<article>\n' + "\n".join(parts) + "\n</article>"
        d = out / s.slug
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(
            page(f"[{s.label}] · {SITE_TITLE}", body, base, sections, active=s.label), encoding="utf-8"
        )

    # term pages
    for t in terms:
        body = (
            f'<h1 class="center">{html.escape(t.title)}</h1>\n<hr class="rule">\n'
            f'<article class="single"><div class="def">{render_body(t, anchors, slug_section, base)}</div></article>'
        )
        d = out / t.section_slug / t.slug
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(
            page(f"{t.title} · {SITE_TITLE}", body, base, sections, active=t.section), encoding="utf-8"
        )

    # license page
    lic_path = Path(__file__).resolve().parent.parent / "LICENSE"
    if lic_path.exists():
        paras = [x.strip() for x in lic_path.read_text(encoding="utf-8").split("\n\n") if x.strip()]
        head = paras[0]
        rest = paras[1:]
        html_parts = []
        for i, para in enumerate(rest):
            cls = ' class="license-sub"' if i == 0 and para.startswith("（") else ""
            html_parts.append(f"<p{cls}>{html.escape(para)}</p>")
        body = (
            f'<h1 class="center">{html.escape(head)}</h1>\n<hr class="rule">\n'
            f'<article class="license">\n' + "\n".join(html_parts) + "\n</article>"
        )
        d = out / "license"
        d.mkdir(parents=True, exist_ok=True)
        (d / "index.html").write_text(page(f"{head} · {SITE_TITLE}", body, base, sections), encoding="utf-8")

    # stylesheet
    css = Path(__file__).resolve().parent.parent / "site" / "style.css"
    shutil.copyfile(css, out / "style.css")

    print(f"生成 {len(terms)} 个词条页、{len(sections)} 个词头页、1 个索引页、1 个 license 页 -> {out}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default="dictionary.md")
    ap.add_argument("--out", default="_site")
    ap.add_argument("--baseurl", default="/gisdict", help="站点部署路径，末尾不带斜杠")
    args = ap.parse_args()

    source = Path(args.source)
    if not source.exists():
        print(f"找不到源文件: {source}", file=sys.stderr)
        return 1
    build(source, Path(args.out), args.baseurl.rstrip("/"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
