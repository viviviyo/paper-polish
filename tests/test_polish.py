#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_polish.py — paper-polish 回归测试

  python -m unittest discover -s tests -v
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import analyze  # noqa: E402
import verify  # noqa: E402

FX = Path(__file__).parent / "fixtures"
BAD = (FX / "draft_bad.md").read_text(encoding="utf-8")
GOOD = (FX / "draft_polished.md").read_text(encoding="utf-8")
ZH_BAD = (Path(__file__).parent / "zh_draft.md").read_text(encoding="utf-8")
ZH_GOOD = (Path(__file__).parent / "zh_polished.md").read_text(encoding="utf-8")


class T1Diagnose(unittest.TestCase):
    def test_bad_draft_has_many_issues(self):
        rep = analyze.diagnose(BAD)
        self.assertGreaterEqual(rep["n_issues"], 15)
        self.assertLess(rep["score"], 60)
        cats = rep["by_category"]
        for c in ("W", "N", "H", "C", "L"):
            self.assertIn(c, cats, f"漏检类别 {c}")

    def test_polished_draft_is_clean(self):
        rep = analyze.diagnose(GOOD)
        self.assertEqual(rep["n_issues"], 0, rep["issues"][:3])
        self.assertEqual(rep["score"], 100)

    def test_issue_has_location(self):
        rep = analyze.diagnose(BAD)
        for i in rep["issues"]:
            self.assertGreater(i["line"], 0)
            self.assertIn("suggestion", i)

    def test_vague_quantifier_ignored_when_number_nearby(self):
        # "substantially reduced by 87.4%" 有数字，不该报模糊量化
        rep = analyze.diagnose("The cost was substantially reduced by 87.4% on all runs.")
        self.assertNotIn("V", rep["by_category"])


class T2Verify(unittest.TestCase):
    def test_good_pair_passes(self):
        rep = verify.verify(BAD, GOOD)
        self.assertTrue(rep["passed"], rep["issues"])
        self.assertEqual(rep["numbers"]["src"], rep["numbers"]["dst"])
        self.assertEqual(rep["citations"]["src"], rep["citations"]["dst"])

    def test_tampered_number_caught(self):
        tampered = GOOD.replace("87.4%", "97.4%").replace("1,204", "2,000")
        rep = verify.verify(BAD, tampered)
        self.assertFalse(rep["passed"])
        msgs = " ".join(i["msg"] for i in rep["issues"])
        self.assertIn("2000", msgs)
        self.assertIn("97.4%", msgs)

    def test_lost_citation_caught(self):
        rep = verify.verify(BAD, GOOD.replace("[2], [3]", "[2]"))
        self.assertFalse(rep["passed"])
        self.assertTrue(any(i["code"] == "F2" for i in rep["issues"]))

    def test_lost_negation_caught(self):
        src = "The method does not require annotation and no GPU is needed."
        dst = "The method requires annotation and a GPU is needed."
        rep = verify.verify(src, dst)
        self.assertFalse(rep["passed"])
        self.assertTrue(any(i["code"] == "F4" for i in rep["issues"]))

    def test_lost_terminology_caught(self):
        rep = verify.verify(BAD, GOOD.replace("SNAP", "the system"))
        self.assertFalse(rep["passed"])
        self.assertIn("SNAP", rep["terms_lost"])

    def test_plural_terminology_not_false_positive(self):
        # PDF → PDFs 属正常改写，不算术语丢失
        rep = verify.verify("We parse PDF documents.", "We parse PDFs.")
        self.assertTrue(rep["passed"], rep["issues"])

    def test_length_explosion_warns(self):
        rep = verify.verify("Short text.", "Short text. " + "Extra clause. " * 20)
        self.assertTrue(any(i["code"] == "F5" for i in rep["issues"]))


class T3Chinese(unittest.TestCase):
    """中文规则库。核心是「度量单位」不能再按英文词数算。"""

    def test_chinese_units_not_zero(self):
        # 回归：按英文词数统计时中文 n_words 恒为 0，语言分永远 100
        rep = analyze.diagnose(ZH_BAD)
        self.assertEqual(rep["lang"], "zh")
        self.assertGreater(rep["n_units"], 200)
        self.assertLess(rep["score"], 85)

    def test_chinese_categories_covered(self):
        cats = analyze.diagnose(ZH_BAD)["by_category"]
        for c in ("W", "N", "V", "C", "Y", "P"):
            self.assertIn(c, cats, f"中文漏检类别 {c}")

    def test_chinese_taohua_detected(self):
        spans = " ".join(i["span"] for i in analyze.diagnose(ZH_BAD)["issues"])
        for kw in ("众所周知", "在一定程度上", "基于构建的中文医学语料库的基础上",
                   "具有重要的理论意义", "随着深度学习技术的快速发展"):
            self.assertIn(kw, spans, f"漏检套话/冗余：{kw}")

    def test_chinese_no_space_sentence_split(self):
        # 中文句末标点后不带空格，按 "\s+" 切会把整段算成一句
        self.assertEqual(len(analyze.sentences("第一句。第二句。第三句！")), 3)

    def test_chinese_polished_is_clean(self):
        rep = analyze.diagnose(ZH_GOOD)
        self.assertEqual(rep["n_issues"], 0, rep["issues"][:3])
        self.assertGreaterEqual(rep["score"], 95)

    def test_chinese_verify_passes(self):
        rep = verify.verify(ZH_BAD, ZH_GOOD)
        self.assertTrue(rep["passed"], rep["issues"])
        self.assertEqual(rep["numbers"]["src"], rep["numbers"]["dst"])
        # 长度比不能因为「中文词数=0」而算成 0%
        self.assertGreater(rep["words"]["ratio"], 0.5)
        self.assertLess(rep["words"]["ratio"], 1.15)

    def test_chinese_tampered_number_caught(self):
        rep = verify.verify(ZH_BAD, ZH_GOOD.replace("3.2 个百分点", "5.2 个百分点"))
        self.assertFalse(rep["passed"])
        self.assertTrue(any(i["code"] == "F1" for i in rep["issues"]))

    def test_chinese_vague_quantifier_ignored_with_number(self):
        rep = analyze.diagnose("F1 值显著提升了 12.4 个百分点。")
        self.assertNotIn("V", rep["by_category"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
