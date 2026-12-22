#!/usr/bin/env python3
from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DICTIONARY = ROOT / "dictionary.md"
H2_RE = re.compile(r"^## \[([0-9A-Z]+)\]$")
H3_RE = re.compile(r"^### (.+)$")
ANCHOR_RE = re.compile(r'<a id="([^"]+)"></a>')
LINK_RE = re.compile(r"\[([^\]]+)\]\(#([^)]+)\)")
CHINESE_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
SENSE_RE = re.compile(r"^\s*(\d+)\.\s+")
ABBREVIATION_TITLE_RE = re.compile(r"[A-Z]{2,}(?:[ /+.-][A-Z]{2,})*")
ENGLISH_ABBREVIATION = r"(?:\[[A-Za-z][A-Za-z0-9./+-]*\]\([^)\s]+\)|[A-Za-z][A-Za-z0-9./+-]*)"
EXPLICIT_ABBREVIATION_RE = re.compile(rf"简称\s*[“\"'`]?(?:{ENGLISH_ABBREVIATION})")
ABBREVIATION_FORMAT_RE = re.compile(
    rf"^[^，,。！？\n]+[，,]\s*简称\s*[“\"'`]?"
    rf"{ENGLISH_ABBREVIATION}[”\"'`]?$"
)
# 英文全称括注：内容只能按英文名称形态解释——以拉丁字母开头，其后为字母、数字、
# 空格、点、逗号、&、撇号、斜杠、加号、连字符，不含中文与其它标点。
ENGLISH_NAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9 .,&'’/+-]*")

# 全称括注必须紧贴句末标点之前，即“中文翻译(英文全称)。”的句末位置。
TERMINAL_PARENTHETICAL_RE = re.compile(r"([（(])([^()（）]*)([）)])$")

# 任意位置的括注，仅用于判断句中是否已给出英文全称。
PARENTHETICAL_RE = re.compile(r"([（(])([^()（）]*)([）)])")

# 通则4列举的跳转字样：“比较”、“参见”、“参看”、“见”、“又见”。
REFERENCE_MARKERS = ("比较", "参见", "参看", "见", "又见")


@dataclass
class Entry:
    title: str
    line: int
    section: str
    body_lines: list[tuple[int, str]] = field(default_factory=list)
    anchors: list[str] = field(default_factory=list)

    @property
    def body(self) -> str:
        return "\n".join(line for _, line in self.body_lines).strip()

    @property
    def definition_lines(self) -> list[tuple[int, str]]:
        return [(n, line) for n, line in self.body_lines if line.strip()]


def parse_document(text: str) -> tuple[list[Entry], list[tuple[int, str]], dict[str, int]]:
    entries: list[Entry] = []
    sections: list[tuple[int, str]] = []
    anchor_lines: dict[str, int] = {}
    section = ""
    current: Entry | None = None
    pending_anchors: list[str] = []

    def save() -> None:
        if current is not None:
            entries.append(current)

    for line_number, line in enumerate(text.splitlines(), start=1):
        if line.startswith("## "):
            save()
            current = None
            match = H2_RE.fullmatch(line)
            if match:
                section = match.group(1)
                sections.append((line_number, section))
            else:
                section = ""
            continue

        h3 = H3_RE.fullmatch(line)
        if h3:
            save()
            current = Entry(
                title=h3.group(1).strip(),
                line=line_number,
                section=section,
                anchors=pending_anchors,
            )
            pending_anchors = []
            continue

        anchor = ANCHOR_RE.fullmatch(line)
        if anchor:
            anchor_id = anchor.group(1)
            anchor_lines[anchor_id] = line_number
            pending_anchors.append(anchor_id)
            continue

        if current is not None:
            current.body_lines.append((line_number, line))

    save()
    return entries, sections, anchor_lines


def section_sort_key(section: str) -> tuple[int, int | str] | None:
    """合法节名 `[0]`-`[9]`、`[A]`-`[Z]` 的排序键；非法节名返回 None。

    只定义合法性与先后次序，不要求各节齐全（通则5）。
    """
    if len(section) != 1:
        return None
    if section in "0123456789":
        return (0, int(section))
    if "A" <= section <= "Z":
        return (1, section)
    return None


def character_order(char: str) -> tuple[int, object]:
    if char.isspace():
        return (0, "")
    if char == "-":
        return (1, "")
    if char.isdigit():
        return (2, int(char))
    if char.isascii() and char.isalpha():
        return (3, char.casefold())
    if CHINESE_RE.fullmatch(char):
        return (5, ord(char))
    return (4, ord(char))


def term_sort_key(title: str) -> tuple[tuple[int, object], ...]:
    return tuple(character_order(char) for char in title.strip())


def looks_like_abbreviation(title: str) -> bool:
    """标题是否为疑似英文缩写。

    专则2 只约束“简称”条目的写法，但脚本无从核实某个记号是否真为缩写，
    因此把范围收窄到可以确定的字形：全部由大写拉丁字母构成（可用空格、
    `/`、`+`、`.`、`-` 分段，每段至少两个字母），且**不含数字**。

    含数字的记号（`GML4J`、`DB2`、`PROJ.4`、`ISO 8211`、`NAD83`、`1NF` 等）
    是项目名、产品名、标准编号或版本名，本身没有“英文全称”，不属于简称条目，
    不参与专则2 的全称判定。
    """
    return bool(ABBREVIATION_TITLE_RE.fullmatch(title.strip()))


def is_english_name(text: str) -> bool:
    """括注内容是否为英文名称形态（不含中文、非空、以字母开头）。"""
    text = text.strip()
    return bool(text) and not CHINESE_RE.search(text) and bool(ENGLISH_NAME_RE.fullmatch(text))


def extract_english_full_name(sentence: str) -> tuple[str, str, str] | None:
    """从释义句中精确提取“全称位”上的英文全称括注。

    返回 `(全称, 左括号, 右括号)`；不属于英文全称位时返回 `None`。

    全称位须同时满足：
    1. 括注紧贴句末标点之前——专则2 规定的格式是“中文翻译(英文全称)。”，
       所以全称括注落在首句句末，句中其它括注不占全称位；
    2. 剥离 Markdown 链接语法后，内容为非空英文名称：以拉丁字母开头，
       其后只含字母、数字、空格、点、逗号、`&`、撇号、斜杠、加号、连字符；
    3. 内容不含中文——中文括注是注释，不是英文全称。
    """
    # 链接目标 `(#anchor)` 自带成对括号，先还原为纯文本，避免与括注边界混淆。
    text = LINK_RE.sub(r"\1", sentence).rstrip()
    match = TERMINAL_PARENTHETICAL_RE.search(text)
    if not match:
        return None
    opener, inner, closer = match.groups()
    plain = inner.strip()
    if not is_english_name(plain):
        return None
    return plain, opener, closer


def has_latin_parenthetical(sentence: str) -> bool:
    """句中是否出现含拉丁字母的括注。

    只用于判断“是否已给出英文名称”，以免对已补全称的词条再提示格式；
    括注是否就是全称、写法是否合规，由 `extract_english_full_name()` 负责。
    """
    text = LINK_RE.sub(r"\1", sentence)
    return any(
        re.search(r"[A-Za-z]", match.group(2))
        for match in PARENTHETICAL_RE.finditer(text)
    )


def first_sense_lines(entry: Entry) -> list[tuple[int, str]]:
    definitions = []
    in_math_block = False
    for line_number, line in entry.definition_lines:
        if line.strip() == "$$":
            in_math_block = not in_math_block
            continue
        if not in_math_block:
            definitions.append((line_number, line))

    if definitions and SENSE_RE.match(definitions[0][1]):
        return [
            (line_number, SENSE_RE.sub("", line, count=1))
            for line_number, line in definitions
            if SENSE_RE.match(line)
        ]
    return definitions


def is_disambiguation_entry(
    entry: Entry, sense_lines: list[tuple[int, str]]
) -> bool:
    definitions = entry.definition_lines
    if (
        len(sense_lines) < 2
        or len(definitions) != len(sense_lines)
        or not all(SENSE_RE.match(line) for _, line in definitions)
    ):
        return False

    return all(
        len(LINK_RE.findall(definition)) == 1
        and re.fullmatch(
            r"[\u3400-\u9fff，、\s（）()]*LINKTARGET[）)]?[。！？]?",
            LINK_RE.sub("LINKTARGET", definition),
        )
        for _, definition in sense_lines
    )


def markdown_heading_slug(title: str) -> str:
    slug = re.sub(r"[^\w -]", "", title.casefold())
    return re.sub(r"\s+", "-", slug.strip())


def markdown_heading_anchors(
    sections: list[tuple[int, str]], entries: list[Entry]
) -> tuple[dict[str, int], dict[str, Entry], dict[str, int]]:
    headings = [
        (line, markdown_heading_slug(f"[{section}]"), "section", None)
        for line, section in sections
    ]
    headings.extend(
        (entry.line, markdown_heading_slug(entry.title), "entry", entry)
        for entry in entries
    )
    used: set[str] = set()
    section_anchors: dict[str, int] = {}
    entry_anchors: dict[str, Entry] = {}
    anchor_lines: dict[str, int] = {}

    for line, base_slug, kind, entry in sorted(headings, key=lambda heading: heading[0]):
        slug = base_slug
        suffix = 0
        while slug in used:
            suffix += 1
            slug = f"{base_slug}-{suffix}"
        used.add(slug)
        anchor_lines[slug] = line
        if kind == "section":
            section_anchors[slug] = line
        elif entry is not None:
            entry_anchors[slug] = entry

    return section_anchors, entry_anchors, anchor_lines


def full_editorial_issues(text: str) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    lines = text.splitlines()
    entries, sections, anchor_lines = parse_document(text)

    # 通则5只要求成段词条以 `[X]` 标出；没有词条的字母不设小标题。
    # 这里只校验节名合法性与先后次序，不要求各节齐全。
    previous_key: tuple[int, int | str] | None = None
    for line_number, section in sections:
        key = section_sort_key(section)
        if key is None:
            errors.append(
                f"line {line_number}: [通则5] unknown section `[{section}]`; "
                "sections must be `[0]` through `[9]` or `[A]` through `[Z]`"
            )
            continue
        if previous_key is not None and key == previous_key:
            errors.append(
                f"line {line_number}: [通则5] duplicate section `[{section}]`"
            )
        elif previous_key is not None and key < previous_key:
            errors.append(
                f"line {line_number}: [通则5] section `[{section}]` is out of order; "
                "sections must follow `[0]` through `[9]`, then `[A]` through `[Z]`"
            )
        previous_key = key

    for line_number, line in enumerate(lines, start=1):
        if line.startswith("## ") and not H2_RE.fullmatch(line):
            errors.append(
                f"line {line_number}: [通则5] section heading must use `## [A]` form"
            )
        if line.startswith("####"):
            errors.append(
                f"line {line_number}: [结构检查] unexpected heading level; terms must use H3"
            )

    title_lines: dict[str, int] = {}
    entries_by_section: dict[str, list[Entry]] = defaultdict(list)
    anchor_to_entry: dict[str, Entry] = {}
    definitions: dict[str, tuple[int, str]] = {}

    for entry in entries:
        if section_sort_key(entry.section) is not None:
            first_char = entry.title[:1]
            if first_char.isascii() and first_char.isalpha():
                expected_section = first_char.upper()
            elif first_char.isdigit():
                expected_section = first_char
            else:
                expected_section = ""
            if expected_section and expected_section != entry.section:
                errors.append(
                    f"line {entry.line}: [通则5] term `{entry.title}` starts "
                    f"with `{expected_section}` but is filed under `[{entry.section}]`"
                )

        normalized = entry.title.casefold()
        if normalized in title_lines:
            errors.append(
                f"line {entry.line}: [通则3] duplicate term `{entry.title}` "
                f"(case-insensitive; first at line {title_lines[normalized]})"
            )
        else:
            title_lines[normalized] = entry.line

        entries_by_section[entry.section].append(entry)
        for anchor in entry.anchors:
            if anchor in anchor_to_entry:
                errors.append(
                    f"line {anchor_lines[anchor]}: [通则5] duplicate anchor id `{anchor}`"
                )
            anchor_to_entry[anchor] = entry

        previous_line = lines[entry.line - 2] if entry.line >= 2 else ""
        if previous_line and previous_line.startswith("## ["):
            pass
        elif previous_line and not previous_line.strip():
            pass
        elif previous_line and not ANCHOR_RE.fullmatch(previous_line):
            errors.append(
                f"line {entry.line}: [格式检查] term heading `{entry.title}` must be separated "
                "from the previous entry"
            )

        definition_lines = entry.definition_lines
        if not definition_lines:
            errors.append(
                f"line {entry.line}: [通则1] `{entry.title}` has no Chinese definition"
            )
            continue

        immediate = lines[entry.line] if entry.line < len(lines) else ""
        if not immediate.strip() or ANCHOR_RE.fullmatch(immediate):
            errors.append(
                f"line {entry.line}: [通则2] definition for `{entry.title}` "
                "must follow the H3 immediately"
            )
        elif immediate[:1].isspace():
            errors.append(
                f"line {entry.line + 1}: [通则2] definition for `{entry.title}` "
                "must be top-aligned"
            )

        blank_definitions = [
            line_number
            for line_number, definition in definition_lines
            if SENSE_RE.sub("", definition, count=1).strip().casefold() == "(blank)"
        ]
        if blank_definitions:
            for line_number in blank_definitions:
                errors.append(
                    f"line {line_number}: [通则1] `{entry.title}` has `(blank)` definition"
                )
            continue

        sense_lines = first_sense_lines(entry)
        first_definition = sense_lines[0][1].strip() if sense_lines else ""
        for line_number, definition in sense_lines:
            if not CHINESE_RE.search(definition):
                errors.append(
                    f"line {line_number}: [通则1] English term `{entry.title}` "
                    "must have a Chinese definition for every sense"
                )

        if not first_definition.startswith(REFERENCE_MARKERS):
            first_sentence = re.split(r"[。！？]", first_definition, maxsplit=1)[0]
            if (
                not first_sentence
                or not CHINESE_RE.search(first_sentence)
                or not re.search(r"[。！？]", first_definition)
            ):
                errors.append(
                    f"line {entry.line}: [专则1] `{entry.title}` must give its Chinese "
                    "translation as a complete first sentence"
                )

        is_reference_entry = first_definition.startswith(REFERENCE_MARKERS)
        if (
            looks_like_abbreviation(entry.title)
            and not is_reference_entry
            and not is_disambiguation_entry(entry, sense_lines)
        ):
            # 先逐义项精确提取英文全称，再只对提取到的全称判格式；
            # 没提取到全称就只提示，不因句中其它括注报错。
            full_names = []
            hinted = False
            for line_number, definition in sense_lines:
                sentence = re.split(r"[。！？]", definition.strip(), maxsplit=1)[0]
                if sentence.startswith(REFERENCE_MARKERS):
                    continue
                extracted = extract_english_full_name(sentence)
                if extracted is None:
                    hinted = hinted or has_latin_parenthetical(sentence)
                    continue
                full_name, opener, closer = extracted
                full_names.append(full_name)
                if opener != "(" or closer != ")":
                    errors.append(
                        f"line {line_number}: [专则2] English full name for "
                        f"`{entry.title}` must use paired half-width parentheses"
                    )
            if not full_names and not hinted:
                warnings.append(
                    f"line {entry.line}: [WARNING][专则2] `{entry.title}` appears "
                    "to be an abbreviation; verify its Chinese translation and English "
                    "full-name format"
                )

        first_sentence = re.split(r"[。！？]", first_definition, maxsplit=1)[0].strip()
        if (
            EXPLICIT_ABBREVIATION_RE.search(first_sentence)
            and not ABBREVIATION_FORMAT_RE.fullmatch(first_sentence)
        ):
            errors.append(
                f"line {entry.line}: [专则2] `{entry.title}` gives an abbreviation "
                "without `Chinese translation，简称 English abbreviation` format"
            )

        sense_numbers = [int(match.group(1)) for _, line in entry.body_lines if (match := SENSE_RE.match(line))]
        if sense_numbers and sense_numbers != list(range(1, len(sense_numbers) + 1)):
            errors.append(
                f"line {entry.line}: [专则3] numbered senses for `{entry.title}` "
                f"must be consecutive from 1; found {sense_numbers}"
            )

        definition_key = re.sub(r"\s+", "", first_definition).casefold()
        if len(definition_key) >= 12:
            if definition_key in definitions:
                first_line, first_title = definitions[definition_key]
                warnings.append(
                    f"line {entry.line}: [WARNING][专则5] `{entry.title}` has an "
                    f"identical first-sense definition to `{first_title}` (line {first_line}); "
                    "review whether the explanations are duplicated"
                )
            else:
                definitions[definition_key] = (entry.line, entry.title)

    for section, section_entries in entries_by_section.items():
        for previous, current in zip(section_entries, section_entries[1:]):
            if term_sort_key(previous.title) > term_sort_key(current.title):
                errors.append(
                    f"line {current.line}: [通则3] `{current.title}` is out of order "
                    f"after `{previous.title}` in section `{section}`"
                )

    anchor_ids = list(ANCHOR_RE.findall(text))
    section_anchors, heading_anchor_to_entry, generated_heading_lines = (
        markdown_heading_anchors(sections, entries)
    )

    seen_anchors: set[str] = set()
    for anchor_id in anchor_ids:
        if anchor_id in seen_anchors:
            errors.append(f"[通则5] duplicate anchor id `{anchor_id}`")
        seen_anchors.add(anchor_id)
    for anchor_id, line_number in generated_heading_lines.items():
        if anchor_id in seen_anchors:
            errors.append(
                f"line {line_number}: [通则5] Markdown heading anchor "
                f"`#{anchor_id}` conflicts with an explicit anchor"
            )
        seen_anchors.add(anchor_id)

    links_by_entry: dict[int, list[tuple[str, str, int]]] = defaultdict(list)
    anchor_to_entry.update(heading_anchor_to_entry)
    title_to_entry = {entry.title.casefold(): entry for entry in entries}
    for entry in entries:
        for line_number, line in entry.body_lines:
            for label, target in LINK_RE.findall(line):
                links_by_entry[entry.line].append((label, target, line_number))
                reference_rule = (
                    "通则4"
                    if re.search(r"(?:比较|参见|参看|又见|见)(?!于)", line)
                    else "通则6"
                )
                if target not in seen_anchors:
                    errors.append(
                        f"line {line_number}: [{reference_rule}] `{entry.title}` links to missing "
                        f"bookmark `#{target}`"
                    )
                elif target in section_anchors and re.search(
                    r"(?:比较|参见|参看|又见|见)(?!于)", line
                ):
                    errors.append(
                        f"line {line_number}: [通则4] reference to `#{target}` "
                        "points to a section heading, not an independent H3 term"
                    )
                elif target not in anchor_to_entry and target not in section_anchors:
                    errors.append(
                        f"line {line_number}: [{reference_rule}] bookmark `#{target}` "
                        "is not attached to an independent H3 term"
                    )
                elif target in anchor_to_entry and anchor_to_entry[target] is entry:
                    errors.append(
                        f"line {line_number}: [通则6] `{entry.title}` links to itself "
                        f"through `#{target}`"
                    )

    # Rule 6 is inherently semantic. The CI uses a conservative exact-title policy:
    # unlinked occurrences are reported for human review, not treated as violations.
    searchable_entries = [
        entry
        for entry in entries
        if len(entry.title) >= 3 and re.search(r"[A-Za-z]", entry.title)
    ]
    alternatives = sorted(
        {entry.title for entry in searchable_entries},
        key=lambda title: (-len(title), title.casefold()),
    )
    mention_re = (
        re.compile(
            r"(?<![A-Za-z0-9])(?:"
            + "|".join(re.escape(title) for title in alternatives)
            + r")(?![A-Za-z0-9])",
            re.IGNORECASE,
        )
        if alternatives
        else None
    )
    for source in entries:
        for line_number, line in source.body_lines:
            without_links = LINK_RE.sub(lambda match: " " * len(match.group(0)), line)
            if mention_re is None:
                continue
            for match in mention_re.finditer(without_links):
                target_entry = title_to_entry.get(match.group(0).casefold())
                if target_entry is None or target_entry is source:
                    continue
                linked_targets = {
                    anchor_to_entry[target].line
                    for _, target, _ in links_by_entry[source.line]
                    if target in anchor_to_entry
                }
                if target_entry.line not in linked_targets:
                    warnings.append(
                        f"line {line_number}: [WARNING][通则6] possible mention of "
                        f"`{target_entry.title}` in `{source.title}` is unlinked; "
                        "link it if both terms have the same referent"
                    )

    def sort_key(issue: str) -> tuple[int, str]:
        match = re.match(r"line (\d+):", issue)
        return (int(match.group(1)), issue) if match else (0, issue)

    return sorted(set(errors), key=sort_key), sorted(set(warnings), key=sort_key)


def full_editorial_errors(text: str) -> list[str]:
    return full_editorial_issues(text)[0]


def full_editorial_warnings(text: str) -> list[str]:
    return full_editorial_issues(text)[1]


def print_category_counts(issues: list[str]) -> None:
    categories = Counter(
        match.group(1)
        for issue in issues
        if (
            match := re.search(
                r"(?:\[WARNING\])?\[((?:通则|专则)\d+|结构检查|格式检查)\]",
                issue,
            )
        )
    )
    report_order = [
        *(f"通则{number}" for number in range(1, 7)),
        *(f"专则{number}" for number in range(1, 6)),
        "结构检查",
        "格式检查",
    ]
    for category in report_order:
        print(f"- {category}: {categories.get(category, 0)}")
    uncategorized = len(issues) - sum(categories.values())
    if uncategorized:
        print(f"- Other: {uncategorized}")


def main() -> int:
    if not DICTIONARY.exists():
        print(f"error: missing {DICTIONARY}", file=sys.stderr)
        return 2

    text = DICTIONARY.read_text(encoding="utf-8")
    errors, warnings = full_editorial_issues(text)
    if errors or warnings:
        print(
            f"Editorial validation: {len(errors)} error(s), "
            f"{len(warnings)} warning(s)"
        )
        if errors:
            print("Errors by guideline:")
            print_category_counts(errors)
            print("Errors:")
            for error in errors:
                print(f"- {error}")
        if warnings:
            print("Warnings by guideline:")
            print_category_counts(warnings)
            print("Warnings (manual review; do not fail CI):")
            for warning in warnings:
                print(f"- {warning}")
        if not errors:
            print("Validation passed; warnings require manual review.")
            return 0
        return 1

    print("All machine-checkable editorial rules passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
