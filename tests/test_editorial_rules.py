import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scripts.check_editorial_rules as checker
from scripts.check_editorial_rules import full_editorial_errors, full_editorial_warnings


class EditorialRuleTests(unittest.TestCase):
    def test_rejects_case_insensitive_duplicate_terms(self):
        errors = full_editorial_errors(
            "## [A]\n\n### Alpha\n阿尔法。\n\n### alpha\n阿尔法。\n"
        )
        self.assertTrue(any("duplicate term `alpha`" in error for error in errors))

    def test_requires_bracketed_section_headings(self):
        errors = full_editorial_errors("## A\n\n### Alpha\n阿尔法。\n")
        self.assertTrue(any("section heading must use `## [A]` form" in error for error in errors))

    def test_distinguishes_general_rules_from_special_rules(self):
        errors = full_editorial_errors(
            "## [A]\n\n### Alpha\n(blank)\n\n### Beta\nEnglish definition.\n"
        )
        self.assertTrue(any("[通则第1条]" in error for error in errors))
        self.assertTrue(any("[专则第1条]" in error for error in errors))

    def test_rejects_blank_definitions(self):
        errors = full_editorial_errors("## [A]\n\n### Alpha\n(blank)\n")
        self.assertTrue(any("has `(blank)` definition" in error for error in errors))

    def test_rejects_blank_later_sense(self):
        errors = full_editorial_errors(
            "## [A]\n\n### Alpha\n1. 阿尔法。\n2. (blank)\n"
        )
        self.assertTrue(any("has `(blank)` definition" in error for error in errors))

    def test_requires_chinese_definition_and_complete_translation_sentence(self):
        errors = full_editorial_errors("## [A]\n\n### Alpha\nA Greek letter.\n")
        self.assertTrue(any("must have a Chinese definition" in error for error in errors))

    def test_display_math_is_not_checked_as_a_separate_chinese_sense(self):
        errors = full_editorial_errors(
            "## [A]\n\n### Alpha\n阿尔法。公式如下：\n\n"
            "$$\nx=1\n$$\n"
        )
        self.assertFalse(
            any("must have a Chinese definition for every sense" in error for error in errors)
        )

    def test_requires_definition_immediately_below_and_top_aligned(self):
        separated = full_editorial_errors("## [A]\n\n### Alpha\n\n阿尔法。\n")
        self.assertTrue(any("must follow the H3 immediately" in error for error in separated))

        indented = full_editorial_errors("## [A]\n\n### Alpha\n 阿尔法。\n")
        self.assertTrue(any("must be top-aligned" in error for error in indented))

    def test_rejects_terms_out_of_order(self):
        errors = full_editorial_errors(
            "## [A]\n\n### Beta\n贝塔。\n\n### Alpha\n阿尔法。\n"
        )
        self.assertTrue(any("`Alpha` is out of order after `Beta`" in error for error in errors))

    def test_requires_consecutive_sense_numbers(self):
        errors = full_editorial_errors(
            "## [A]\n\n### Alpha\n1. 阿尔法。\n3. 希腊字母。\n"
        )
        self.assertTrue(any("must be consecutive from 1" in error for error in errors))

    def test_requires_abbreviation_expansion(self):
        text = "## [A]\n\n### GIS\n地理信息系统。\n"
        errors = full_editorial_errors(text)
        warnings = full_editorial_warnings(text)
        self.assertFalse(any("appears to be an abbreviation" in error for error in errors))
        self.assertTrue(any("appears to be an abbreviation" in warning for warning in warnings))

    def test_accepts_linked_abbreviation_in_required_format(self):
        errors = full_editorial_errors(
            "## [G]\n\n### Geographical Information System\n"
            "地理信息系统，简称[GIS](#gis)。\n"
        )
        self.assertFalse(any("[专则第2条]" in error for error in errors))

    def test_requires_half_width_parentheses_for_abbreviation_expansion(self):
        mismatched = full_editorial_errors(
            "## [A]\n\n### ASPRS\n"
            "美国摄影测量与遥感协会（American Society for Photogrammetry and Remote Sensing)。\n"
        )
        self.assertTrue(
            any("must use paired half-width parentheses" in error for error in mismatched)
        )

        full_width = full_editorial_errors(
            "## [A]\n\n### ASPRS\n"
            "美国摄影测量与遥感协会（American Society for Photogrammetry and Remote Sensing）。\n"
        )
        self.assertTrue(
            any("must use paired half-width parentheses" in error for error in full_width)
        )

        half_width = full_editorial_errors(
            "## [A]\n\n### ASPRS\n"
            "美国摄影测量与遥感协会(American Society for Photogrammetry and Remote Sensing)。\n"
        )
        self.assertFalse(any("must use paired half-width parentheses" in error for error in half_width))

    def test_checks_parentheses_around_markdown_linked_english_name(self):
        errors = full_editorial_errors(
            "## [G]\n\n### GMT\n"
            "格林尼治标准时间（[Greenwich Mean Time](#greenwich-mean-time)）。\n\n"
            "### Greenwich Mean Time\n格林尼治标准时间。\n"
        )
        self.assertTrue(
            any("must use paired half-width parentheses" in error for error in errors)
        )

    def test_exempts_link_only_disambiguation_entries_from_abbreviation_format(self):
        errors = full_editorial_errors(
            "## [G]\n\n"
            "### Generic Mapping Tools\n通用制图工具。\n\n"
            "### GMT\n"
            "1. 格林尼治标准时间（[Greenwich Mean Time](#greenwich-mean-time)）。\n"
            "2. 通用制图工具（[Generic Mapping Tools](#generic-mapping-tools)）。\n\n"
            "### Greenwich Mean Time\n格林尼治标准时间。\n"
        )
        self.assertFalse(
            any("English full name for `GMT`" in error for error in errors)
        )

    def test_does_not_treat_chinese_alias_as_english_abbreviation(self):
        errors = full_editorial_errors(
            "## [A]\n\n### aerial photograph\n航空像片。简称航片。是航空摄影得到的像片。\n"
        )
        self.assertFalse(any("[专则第2条]" in error for error in errors))

    def test_rejects_explicit_english_abbreviation_without_translation_prefix(self):
        errors = full_editorial_errors(
            "## [Q]\n\n### Quantum GIS\n简称QGIS，是一个地理信息系统。\n"
        )
        self.assertTrue(any("[专则第2条]" in error for error in errors))

    def test_rejects_missing_or_non_entry_link_targets(self):
        missing = full_editorial_errors(
            "## [A]\n\n### Alpha\n阿尔法，参见 [Beta](#beta)。\n"
        )
        self.assertTrue(any("links to missing bookmark `#beta`" in error for error in missing))

        orphan = full_editorial_errors(
            "## [A]\n\n### Alpha\n阿尔法，参见 [Beta](#beta)。\n\n"
            "<a id=\"beta\"></a>\n"
        )
        self.assertTrue(any("is not attached to an independent H3 term" in error for error in orphan))

    def test_markdown_h3_slug_is_a_valid_entry_anchor(self):
        errors = full_editorial_errors(
            "## [A]\n\n### Alpha\n参见 [Beta](#beta)。\n\n### Beta\n贝塔。\n"
        )
        self.assertFalse(any("links to missing bookmark `#beta`" in error for error in errors))
        self.assertFalse(any("is not attached to an independent H3 term" in error for error in errors))

    def test_duplicate_markdown_heading_slug_gets_github_suffix(self):
        errors = full_editorial_errors(
            "## [R]\n\n### R\n字母。\n\n"
            "### RDBMS\n参见 [R](#r-1)。\n"
        )
        self.assertFalse(any("links to missing bookmark `#r-1`" in error for error in errors))
        self.assertFalse(any("links to itself" in error for error in errors))

    def test_rejects_duplicate_anchor_ids(self):
        errors = full_editorial_errors(
            "## [A]\n\n<a id=\"alpha\"></a>\n### Alpha\n阿尔法。\n\n"
            "<a id=\"alpha\"></a>\n### Beta\n贝塔。\n"
        )
        self.assertTrue(any("duplicate anchor id `alpha`" in error for error in errors))

    def test_rejects_links_back_to_same_entry(self):
        errors = full_editorial_errors(
            "## [A]\n\n<a id=\"alpha\"></a>\n### Alpha\n阿尔法，参见 [Alpha](#alpha)。\n"
        )
        self.assertTrue(any("links to itself" in error for error in errors))

    def test_reports_exact_entry_mentions_as_warnings(self):
        text = "## [A]\n\n### Alpha\n阿尔法，使用 Beta。\n\n### Beta\n贝塔。\n"
        errors = full_editorial_errors(text)
        warnings = full_editorial_warnings(text)
        self.assertFalse(any("possible mention of `Beta`" in error for error in errors))
        self.assertTrue(any("possible mention of `Beta`" in warning for warning in warnings))

    def test_reports_plain_text_cross_references_as_warnings(self):
        text = "## [A]\n\n### Alpha\n阿尔法，参见 Beta。\n\n### Beta\n贝塔。\n"
        warnings = full_editorial_warnings(text)
        self.assertTrue(any("possible mention of `Beta`" in warning for warning in warnings))

    def test_warnings_do_not_fail_validation(self):
        text = (
            "## [A]\n\n"
            "### Alpha\n阿尔法，使用 Beta。[A section](#a)\n\n"
            "## [B]\n\n"
            "### Beta\n贝塔。\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            dictionary = Path(directory) / "dictionary.md"
            dictionary.write_text(text, encoding="utf-8")
            output = io.StringIO()
            with (
                patch.object(checker, "DICTIONARY", dictionary),
                contextlib.redirect_stdout(output),
            ):
                self.assertEqual(checker.main(), 0)
            self.assertIn("0 error(s), 1 warning(s)", output.getvalue())

    def test_accepts_linked_exact_entry_mentions(self):
        errors = full_editorial_errors(
            "## [A]\n\n<a id=\"alpha\"></a>\n### Alpha\n"
            "阿尔法，使用 [Beta](#beta)。\n\n"
            "<a id=\"beta\"></a>\n### Beta\n贝塔。\n"
        )
        warnings = full_editorial_warnings(
            "## [A]\n\n<a id=\"alpha\"></a>\n### Alpha\n"
            "阿尔法，使用 [Beta](#beta)。\n\n"
            "<a id=\"beta\"></a>\n### Beta\n贝塔。\n"
        )
        self.assertFalse(any("possible mention of `Beta`" in warning for warning in warnings))

    def test_ignores_english_full_names_in_half_width_parentheses(self):
        text = (
            "## [A]\n\n### Alpha\n"
            "阿尔法协会(Alpha Beta Society)。\n\n"
            "### Beta\n贝塔。\n"
        )
        warnings = full_editorial_warnings(text)
        self.assertFalse(any("possible mention of `Beta`" in warning for warning in warnings))

    def test_ignores_full_names_followed_by_a_comma(self):
        text = (
            "## [A]\n\n### Alpha\n"
            "阿尔法(Alpha Beta Society)，又称甲。\n\n"
            "### Beta\n贝塔。\n"
        )
        warnings = full_editorial_warnings(text)
        self.assertFalse(any("possible mention of `Beta`" in warning for warning in warnings))

    def test_ignores_single_word_parenthetical_mentions(self):
        text = "## [A]\n\n### Alpha\n阿尔法，即(Beta)。\n\n### Beta\n贝塔。\n"
        warnings = full_editorial_warnings(text)
        self.assertFalse(any("possible mention of `Beta`" in warning for warning in warnings))

    def test_ignores_full_width_parenthetical_mentions(self):
        text = "## [A]\n\n### Alpha\n阿尔法（Beta Gamma）。\n\n### Beta\n贝塔。\n"
        warnings = full_editorial_warnings(text)
        self.assertFalse(any("possible mention of `Beta`" in warning for warning in warnings))

    def test_letter_section_heading_provides_its_bookmark(self):
        errors = full_editorial_errors(
            "## [A]\n\n### Alpha\n参见 [A section](#a)。\n"
        )
        self.assertFalse(any("must have a bookmark on its first term" in error for error in errors))
        self.assertFalse(any("links to missing bookmark `#a`" in error for error in errors))

    def test_allows_missing_letter_sections(self):
        errors = full_editorial_errors("## [C]\n\n### Clip\n裁剪。\n")
        self.assertEqual(errors, [])

    def test_reports_out_of_order_sections(self):
        errors = full_editorial_errors(
            "## [B]\n\n### Buffer\n缓冲区。\n\n## [A]\n\n### Alpha\n阿尔法。\n"
        )
        self.assertTrue(any("section `[A]` is out of order" in error for error in errors))

    def test_reports_unknown_section(self):
        errors = full_editorial_errors("## [AB]\n\n### Alpha\n阿尔法。\n")
        self.assertTrue(any("unknown section `[AB]`" in error for error in errors))

    def test_reports_duplicate_section(self):
        errors = full_editorial_errors(
            "## [A]\n\n### Alpha\n阿尔法。\n\n## [A]\n\n### Amber\n琥珀。\n"
        )
        self.assertTrue(any("duplicate section `[A]`" in error for error in errors))

    def test_reports_term_in_wrong_section(self):
        errors = full_editorial_errors("## [C]\n\n### Zoo\n动物园。\n")
        self.assertTrue(
            any(
                "term `Zoo` starts with `Z` but is filed under `[C]`" in error
                for error in errors
            )
        )

    def test_allows_digits_zero_through_nine(self):
        errors = full_editorial_errors(
            "## [7]\n\n### 7-cell\n七号单元。\n\n## [A]\n\n### Alpha\n阿尔法。\n"
        )
        self.assertEqual(errors, [])

    def test_reports_repeated_explanations_as_warnings(self):
        text = (
            "## [A]\n\n### Alpha\n用于描述地理空间数据的特殊信息。\n\n"
            "### Beta\n用于描述地理空间数据的特殊信息。\n"
        )
        errors = full_editorial_errors(text)
        warnings = full_editorial_warnings(text)
        self.assertFalse(any("identical first-sense definition" in error for error in errors))
        self.assertTrue(any("identical first-sense definition" in warning for warning in warnings))


    def test_abbreviation_warning_ignores_link_parentheses(self):
        text = (
            "## [A]\n\n### AAT\n弧段属性表，用于 [Alpha](#alpha)。\n\n"
            "### Alpha\n阿尔法。\n"
        )
        warnings = full_editorial_warnings(text)
        self.assertTrue(
            any("`AAT` appears to be an abbreviation" in warning for warning in warnings)
        )

    def test_reference_markers_follow_guideline_wording(self):
        for marker in ("比较", "参见", "参看", "见", "又见"):
            text = (
                f"## [A]\n\n### AAT\n{marker} [Alpha](#alpha)。\n\n"
                "### Alpha\n阿尔法。\n"
            )
            warnings = full_editorial_warnings(text)
            self.assertFalse(
                any("`AAT` appears to be an abbreviation" in w for w in warnings),
                f"跳转字样“{marker}”应豁免缩写全称检查",
            )

if __name__ == "__main__":
    unittest.main()
