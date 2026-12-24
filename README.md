# GIS Dictionary

This project maintains the Chinese-English GIS dictionary and its editorial rules.

## Web version

The dictionary is also published as a static site: <https://jshdcn.github.io/gisdict/>

- `/` - index of all sections, terms only
- `/a` - one page per letter/number section, every term with its definition
- `/a/ansi` - one page per term

The site is generated from `dictionary.md` by `scripts/build_site.py` and deployed by `.github/workflows/pages.yml` on every push to `main`. Edit `dictionary.md` or `site/style.css`; do not edit the generated HTML.

## Files

- `dictionary.md` - dictionary content
- `docs/editorial-guidelines.md` - GIS dictionary editorial rules
- `scripts/check_editorial_rules.py` - editorial-rule validator
- `tests/test_editorial_rules.py` - validator tests
- `site/style.css` - stylesheet for the web version
- `scripts/build_site.py` - static-site generator

## Validate

Run the full-dictionary validation:

```bash
python3 scripts/check_editorial_rules.py
```

Run tests:

```bash
python3 -m unittest discover -s tests -v
```

## Editing

Add or change entries with `###` headings. Each H3 term heading must be followed immediately by the Chinese definition. Use `## [A]`, `## [B]`, and similar H2 headings for letter/number sections.

CI checks the complete dictionary on every push and pull request, including unchanged entries. It validates markup, section/term ordering, nonblank Chinese definitions, sense numbering, explicit abbreviation formats, bookmarks, and link targets. Display-math blocks are treated as part of their surrounding definition, not as separate Chinese senses. An abbreviation-format error requires an English abbreviation explicitly following `简称` in the first sentence; Markdown-linked abbreviations are recognized, while Chinese aliases are not treated as English abbreviations. English full names in abbreviation entries must use paired half-width parentheses. Multi-sense disambiguation entries consisting only of translated labels linked to their full-name entries are exempt from the abbreviation-format check. Markdown H2/H3 headings provide anchors; explicit `<a>` tags are not required for section or term headings. Findings and summary counts are labeled separately as `通则N` or `专则N`; formatting-only checks are labeled separately.

Semantic checks are warnings, not CI failures: exact-title mentions that may need links, possible acronym-format issues inferred from uppercase headings, and identical definitions that may duplicate an explanation. Review these to decide whether the rules actually apply. The checker cannot determine whether a translation/full form is correct, whether two terms share a referent, or whether differently worded explanations repeat the same idea. It also cannot reliably identify every unlinked reference whose target is not an exact dictionary title.
