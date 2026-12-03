#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
diff_report.py — 逐句对照 + 修改理由表：把"我改了什么、为什么改、有没有动事实"摊开给人看。

为什么需要它：润色稿交出去以后，作者真正要审的不是"读起来顺不顺"，而是
「这句为什么动」「数字和限定条件还在不在」。只给一份改后的稿子，作者只能通读一遍，
改动越多越难发现悄悄溜走的信息。所以这里做三件事：

  1. 句子对齐  用 difflib 在句子级别对齐，未改的句子不占版面
  2. 改动归因  复用 analyze.py 的规则库，命中的类别直接成为"修改理由"；
               没命中规则的，按相似度分为「结构重写 / 语法微调」
  3. 逐句保真  每一对句子单独跑一遍 verify.py，数字/引用丢没丢当场标出来

输出是 Markdown，可以直接作为交付附件，也可以贴进 PR 说明。

用法：
  python diff_report.py draft.md polished.md
  python diff_report.py draft.md polished.md --out report.md
  python diff_report.py draft.md polished.md --max-chars 120
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import analyze  # noqa: E402
import verify  # noqa: E402

CAT_LABEL = {
    "W": "删冗余", "N": "去名词化", "H": "并对冲", "V": "量化模糊表述",
    "C": "改中式/口语", "Y": "删套话", "L": "拆长句", "P": "改主动",
    "R": "去重复",
}
PUNCT = re.compile(r"[\s，。；：、！？（）()\[\]“”\"'’,.;:!?\-—…]+")


def norm(s: str) -> str:
    """只留内容字符，用于算相似度。保留大小写差异没有意义，统一小写。"""
    return PUNCT.sub("", s).lower()


def similar(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def classify(src: str) -> tuple[str, str]:
    """返回 (改动类型, 理由)。优先用规则库命中，命中不了按相似度归到结构/语法。"""
    rep = analyze.diagnose(src)
    if rep["issues"]:
        by_cat: dict[str, list] = {}
        for i in rep["issues"]:
            by_cat.setdefault(i["cat"], []).append(i)
        cat = max(by_cat, key=lambda c: sum(i["severity"] for i in by_cat[c]))
        whys = []
        for i in by_cat[cat]:
            w = f"{i['span'][:18]}→{i['suggestion']}"
            if w not in whys:
                whys.append(w)
        return CAT_LABEL.get(cat, cat), "；".join(whys[:2])
    return "结构/语法改写", "未命中规则，属句式与语法层面的调整"


def local_verify(src: str, dst: str, doc_ok: bool = True) -> tuple[bool, str]:
    """单句级保真：这一对被改的句子里，数字/引用/术语有没有漂移。

    句对校验会误报一类情况：润色把两个短句合成一句，数字自然从 A 句跑到 B 句。
    所以整篇校验通过时，句对差异降级为「↔ 跨句移动」——仍然标出来让人核对，
    但不算事故；只有整篇校验也失败时才是真漂移。
    """
    rep = verify.verify(src, dst)
    fatal = [i for i in rep["issues"] if i["level"] == "F"]
    if not fatal:
        return True, "✓"
    if doc_ok:
        return True, "↔ " + fatal[0]["msg"].split("`")[1] + " 跨句移动"
    return False, "✗ " + fatal[0]["msg"]


def align(src_sents: list[str], dst_sents: list[str]) -> list[dict]:
    """句子级对齐。replace 块内长度不等时按相似度贪心配对，落单的记为删除/新增。"""
    sm = difflib.SequenceMatcher(None, [norm(s) for s in src_sents], [norm(s) for s in dst_sents])
    rows: list[dict] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for a, b in zip(src_sents[i1:i2], dst_sents[j1:j2]):
                rows.append({"kind": "keep", "src": a, "dst": b})
        elif tag == "delete":
            for a in src_sents[i1:i2]:
                rows.append({"kind": "del", "src": a, "dst": ""})
        elif tag == "insert":
            for b in dst_sents[j1:j2]:
                rows.append({"kind": "add", "src": "", "dst": b})
        else:  # replace
            left, right = src_sents[i1:i2], dst_sents[j1:j2]
            used: set[int] = set()
            for a in left:
                best, best_r = -1, 0.0
                for k, b in enumerate(right):
                    if k in used:
                        continue
                    r = similar(a, b)
                    if r > best_r:
                        best, best_r = k, r
                if best >= 0 and best_r >= 0.34:
                    used.add(best)
                    rows.append({"kind": "mod", "src": a, "dst": right[best], "sim": best_r})
                else:
                    rows.append({"kind": "del", "src": a, "dst": ""})
            for k, b in enumerate(right):
                if k not in used:
                    rows.append({"kind": "add", "src": "", "dst": b})
    return rows


def build(src_text: str, dst_text: str, max_chars: int = 150) -> list[dict]:
    src_sents = [s for _ln, s in analyze.sentences(src_text)]
    dst_sents = [s for _ln, s in analyze.sentences(dst_text)]
    rows = align(src_sents, dst_sents)
    doc_ok = verify.verify(src_text, dst_text)["passed"]
    dn, dc = verify.nums(dst_text), verify.cites(dst_text)
    for i, r in enumerate(rows, start=1):
        r["no"] = i
        if r["kind"] == "mod":
            r["type"], r["why"] = classify(r["src"])
            r["ok"], r["fidelity"] = local_verify(r["src"], r["dst"], doc_ok)
        elif r["kind"] == "del":
            # 先分清「真删」还是「并进别的句子」：对齐器看不出跨句重组，
            # 但事实（数字/引用）在润色稿里还在，就说明是合并改写，不是删信息。
            facts_kept = (verify.nums(r["src"]) <= dn) and (verify.cites(r["src"]) <= dc)
            has_issue = bool(analyze.diagnose(r["src"])["issues"])
            if facts_kept and (verify.nums(r["src"]) or verify.cites(r["src"])):
                r["type"] = "合并改写"
                r["why"] = "原句内容并入其他句，数字/引用在润色稿中仍存在"
                r["ok"], r["fidelity"] = True, "✓ 已并入"
            else:
                r["type"] = "删句" if has_issue else "删句 ⚠"
                r["why"] = "原文为套话/冗余整句" if has_issue else "原文无诊断问题，确认删掉的是冗余而非信息"
                # 整句删掉时最容易丢事实：原句里的数字/引用必须至少在这句之外被复述过一次
                n_fact = len(verify.NUM.findall(verify.CITE.sub(" ", r["src"]))) + len(verify.CITE.findall(r["src"]))
                r["fidelity"] = f"⚠ 原句含 {n_fact} 个数值/引用，确认已在他处复述" if n_fact else "—"
                r["ok"] = True
        elif r["kind"] == "add":
            r["type"], r["why"] = "新增 ⚠", "原文无对应句，确认没有补入原文没有的机制/展望"
            r["ok"], r["fidelity"] = True, "—"
        else:
            r["type"], r["why"], r["ok"], r["fidelity"] = "—", "", True, ""
    return rows


def cut(s: str, n: int) -> str:
    s = s.replace("|", "\\|").replace("\n", " ").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def render(rows: list[dict], src_text: str, dst_text: str, max_chars: int = 150) -> str:
    before, after = analyze.diagnose(src_text), analyze.diagnose(dst_text)
    vrep = verify.verify(src_text, dst_text)
    n_mod = sum(r["kind"] == "mod" for r in rows)
    n_del = sum(r["kind"] == "del" for r in rows)
    n_add = sum(r["kind"] == "add" for r in rows)
    n_keep = sum(r["kind"] == "keep" for r in rows)
    bad = [r for r in rows if r["kind"] == "mod" and not r["ok"]]

    lines = [
        "## 总览",
        "",
        "| 指标 | 原稿 | 润色稿 |",
        "| --- | --- | --- |",
        f"| 句数 | {before['n_sentences']} | {after['n_sentences']} |",
        f"| 长度（字/词） | {before['n_units']} | {after['n_units']}（{after['n_units']/max(before['n_units'],1):.0%}） |",
        f"| 语言分 | {before['score']}/100 | {after['score']}/100 |",
        "",
        f"改动 **{n_mod}** 句、删除 **{n_del}** 句、新增 **{n_add}** 句，未动 **{n_keep}** 句；"
        f"逐句保真 **{n_mod - len(bad)}/{n_mod}** 通过。",
        "",
    ]
    if bad:
        lines += ["> ✗ 有句子在润色中动了数字/引用/术语，见下表「保真」列，必须回改。", ""]

    lines += [
        "## 改动理由分布",
        "",
        "| 类型 | 处数 |",
        "| --- | --- |",
    ]
    dist: dict[str, int] = {}
    for r in rows:
        if r["kind"] in ("mod", "del", "add"):
            dist[r["type"]] = dist.get(r["type"], 0) + 1
    for k, v in sorted(dist.items(), key=lambda kv: -kv[1]):
        lines.append(f"| {k} | {v} |")
    lines.append("")

    lines += [
        "## 逐句对照",
        "",
        "| # | 原文 | 润色后 | 改动类型 | 理由 | 保真 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        if r["kind"] == "keep":
            continue
        lines.append(
            f"| {r['no']} | {cut(r['src'], max_chars)} | {cut(r['dst'], max_chars)} "
            f"| {r['type']} | {cut(r['why'], max_chars)} | {r['fidelity']} |"
        )
    if n_keep:
        lines += ["", f"其余 {n_keep} 句未改动，不再列出。"]
    lines += [
        "",
        "## 结论",
        "",
        f"- 语言分 {before['score']} → {after['score']}，问题数 {before['n_issues']} → {after['n_issues']}。",
        f"- 保真校验：数值 {vrep['numbers']['src']}→{vrep['numbers']['dst']}，"
        f"引用 {vrep['citations']['src']}→{vrep['citations']['dst']}，"
        f"对冲词 {vrep['claims']['hedge'][0]}→{vrep['claims']['hedge'][1]}。",
        "- 机器只保证可机械校验的部分；语义是否走样，仍需作者通读一遍改后稿。",
    ]
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="逐句 diff + 修改理由表（Markdown）")
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--out", help="写入文件，缺省打印到标准输出")
    ap.add_argument("--max-chars", type=int, default=150, help="单元格截断长度")
    a = ap.parse_args(argv)
    src_text = Path(a.src).read_text(encoding="utf-8")
    dst_text = Path(a.dst).read_text(encoding="utf-8")
    md = render(build(src_text, dst_text), src_text, dst_text, a.max_chars)
    if a.out:
        Path(a.out).write_text(md, encoding="utf-8")
        print(f"已写入 {a.out}")
    else:
        print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
