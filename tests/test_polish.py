#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_polish.py — paper-polish 回归测试

  python -m unittest discover -s tests -v
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import analyze  # noqa: E402
import diff_report  # noqa: E402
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


class T4FidelityGuards(unittest.TestCase):
    """后加的四道闸：单位绑定、引用里的数字、断言强度、术语表。"""

    def test_percent_points_are_not_percent(self):
        # 回归：`percent` 会前缀匹配掉 `percentage`，导致 12.6 个百分点 → 12.6% 被放过。
        # 这两者差 100 倍，是本 Skill 存在的主要理由之一。
        src = "The method reduces unsupported claims by 12.6 percentage points."
        dst = "The method reduces unsupported claims by 12.6%."
        rep = verify.verify(src, dst)
        self.assertFalse(rep["passed"])
        self.assertTrue(any(i["code"] == "F1" for i in rep["issues"]))

    def test_citation_digits_are_not_numbers(self):
        # `[3]` 里的 3 不是样本量；否则合并两句引用就会凭空多出一个数值
        rep = verify.verify("We follow [2], [3].", "We follow [2] and [3].")
        self.assertTrue(rep["passed"], rep["issues"])

    def test_hedge_to_assertion_caught(self):
        src = "The check may possibly reduce unsupported claims, but it could hurt recall."
        dst = "The check demonstrably confirms that it reduces unsupported claims."
        rep = verify.verify(src, dst)
        self.assertFalse(rep["passed"])
        self.assertTrue(any(i["code"] == "F6" for i in rep["issues"]))

    def test_plain_hedge_compression_allowed(self):
        # may possibly → may 属正常压缩，不该判 F 级
        rep = verify.verify("This may possibly fail on long pages.",
                            "This may fail on long pages.")
        self.assertTrue(rep["passed"], rep["issues"])

    def test_acronym_without_definition_warns(self):
        rep = verify.verify("We build a system.", "We build TARS, a parser.")
        self.assertTrue(rep["passed"])          # 风格问题不拦提交
        self.assertTrue(any(i["code"] == "F7" for i in rep["issues"]))

    def test_glossary_variant_swap_caught(self):
        g = [("数据集", ["语料库"])]
        rep = verify.verify("我们在数据集上比较了 4 种策略。", "我们在语料库上比较了 4 种策略。", g)
        self.assertFalse(rep["passed"])
        self.assertTrue(any(i["code"] == "F8" for i in rep["issues"]))

    def test_tampered_fixture_blocked(self):
        tampered = (FX / "draft_tampered.md").read_text(encoding="utf-8")
        rep = verify.verify(BAD, tampered)
        self.assertFalse(rep["passed"])
        codes = {i["code"] for i in rep["issues"] if i["level"] == "F"}
        self.assertIn("F1", codes)      # 12.6 个百分点 → 12.6%
        self.assertIn("F2", codes)      # [2], [3] 被吞掉


class T5DiffReport(unittest.TestCase):
    def test_every_change_has_a_reason(self):
        rows = diff_report.build(BAD, GOOD)
        mods = [r for r in rows if r["kind"] == "mod"]
        self.assertGreaterEqual(len(mods), 3)
        for r in mods:
            self.assertTrue(r["type"])
            self.assertTrue(r["why"])
            self.assertIn(r["fidelity"][0], "✓↔✗")

    def test_unchanged_sentences_are_kept_quiet(self):
        rows = diff_report.build("A. B.", "A. B.")
        self.assertEqual([r["kind"] for r in rows], ["keep", "keep"])

    def test_tampered_pair_marked_failed(self):
        tampered = (FX / "draft_tampered.md").read_text(encoding="utf-8")
        rows = diff_report.build(BAD, tampered)
        self.assertTrue(any(r["kind"] == "mod" and not r["ok"] for r in rows))

    def test_markdown_has_tables(self):
        md = diff_report.render(diff_report.build(BAD, GOOD), BAD, GOOD)
        self.assertIn("## 逐句对照", md)
        self.assertIn("改动理由分布", md)
        self.assertIn("保真", md)


class T9RunCase(unittest.TestCase):
    """平台评测入口：不许把改写指令当文本塞进稿子，契约字段必须落位。"""

    def test_instruction_never_substituted(self):
        import auto_draft
        src = "本文主要介绍了我们对 4 种策略进行了系统的分析。"
        draft, done, adv = auto_draft.build_full(src)
        for marker in ("改实义动词", "写具体结果", "量化或删", "（删"):
            self.assertNotIn(marker, draft, f"指令「{marker}」被写进正文")
        self.assertIn("4 种", draft, "数字丢了")
        self.assertTrue(done)

    def test_guard_falls_back_to_source(self):
        import auto_draft
        self.assertTrue(auto_draft.is_corrupted("这句改实义动词了"))
        self.assertFalse(auto_draft.is_corrupted("这句是正常中文。"))

    def test_drift_ignores_substring(self):
        import run_case
        self.assertEqual(run_case._drift("命名实体识别与命名实体识别"), [])
        got = run_case._drift("模型鲁棒性重要，健壮性也重要。")
        self.assertEqual(len(got), 1)
        self.assertIn("鲁棒性", got[0]["variants"])

    def test_contract_keys_all_present(self):
        import run_case
        contract = {"polished_text": "", "change_records": "", "status": ""}
        canon = {"case_id": "c1", "polished_text": "x", "change_records": [{"a": 1}],
                 "status": "ok", "terminology": [], "fidelity": {}, "issues_before": {},
                 "summary": "s"}
        out, unmapped = run_case._fill_contract(contract, canon)
        self.assertEqual(unmapped, [])
        for k in contract:
            self.assertIsNotNone(out[k], k)

    def test_missing_source_reports_failed(self):
        import run_case
        with tempfile.TemporaryDirectory() as d:
            inp, out, wk = Path(d, "in"), Path(d, "out"), Path(d, "wk")
            inp.mkdir()
            (inp / "case.json").write_text('{"case_id":"c7"}', encoding="utf-8")
            res = run_case.run(inp, out, wk)
            self.assertEqual(res["status"], "failed")
            self.assertEqual(res["case_id"], "c7")
            self.assertTrue(res["uncertainty"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
