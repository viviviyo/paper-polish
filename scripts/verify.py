#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
verify.py — 润色保真校验：改语言可以，改事实不行。

润色最大的风险不是改得不好看，而是**悄悄改掉了数字、引用或术语**，而作者没发现。
本脚本只做机器能确定判断的事，不做"语义等价"的过度承诺：

  F1 数值   数字、百分比、小数、单位（含千分位归一化）必须完全一致。
            「12.6 percentage points」与「12.6%」是两个东西，归一化时严格区分：
            前者是相对基线的百分点，后者是绝对比例，混用等于把结论放大 100 倍。
  F2 引用   [12]、(Smith et al., 2020) 等引用标记必须一一对应
  F3 术语   缩写与首字母大写专名（SNAP、LaTeX、Transformer）不得消失或新增
  F4 否定   否定词（not / no / never / 无 / 未 / 不）数量不得无故减少（否定被抹掉是致命的）
  F5 长度   润色稿长度应在原文 0.6–1.15 倍之间（中文稿放宽到 0.5，套话密度更高）；
            暴涨=加了原文没有的内容，暴跌=删掉了限定条件
  F6 断言   对冲词（may / might / suggest / 似乎 / 在一定程度上）显著减少、而强断言
            （demonstrate / confirm / 证明）同时增加 → 结论强度被抬高，F 级
  F7 缩写   缩写首次出现处没有全称定义（"… (SNAP)" 或 "called SNAP"）→ W 级提示
  F8 术语表 给了 --glossary 时，术语被换成变体（同一概念两种译名）→ F 级

度量单位：英文按词、中文按字。中文若只按英文词数统计会恒为 0，F5 会永远误报。

退出码 0 = 可提交；1 = 存在 F 级差异。

用法：
  python verify.py draft.md polished.md
  python verify.py draft.md polished.md --json
  python verify.py draft.md polished.md --glossary glossary.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter
from pathlib import Path

# 单位必须咬住词边界：「percentage points」不能被 `percent` 的前缀吃掉，
# 否则 「12.6 percentage points → 12.6%」这种 100 倍错误会被归一化成同一个 token 而放过。
NUM = re.compile(
    r"\d+(?:[.,]\d+)*\s*(?:%|％|percent\b|(?:percentage\s+points?)\b|points?\b|个百分点|倍)?"
)
CITE = re.compile(r"\[\d+(?:\s*[,\-–]\s*\d+)*\]|\([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?,\s*\d{4}\)")
ACRONYM = re.compile(r"\b[A-Z][A-Z0-9]{2,}s?\b")   # 允许复数：PDF / PDFs
CAMEL = re.compile(r"\b(?:[A-Z][a-z]+[A-Z][A-Za-z]*|LaTeX|Transformer|BERT|ResNet)\b")
NEG = re.compile(r"\b(?:not|no|never|none|neither|nor|cannot|can't|doesn't|isn't|aren't|without)\b|不|未|无|没", re.I)
WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*|\d+(?:[.,]\d+)*")
CJK = re.compile(r"[\u4e00-\u9fff]")

HEDGE = re.compile(
    r"\b(?:may|might|could|possibly|potentially|seems?|appears?|suggests?|arguably|likely|"
    r"presumably|tends? to|to some extent)\b|可能|或许|似乎|也许|在一定程度上|在某种程度上",
    re.I,
)
STRONG = re.compile(
    r"\b(?:demonstrat(?:e|es|ed|ing)|prove[sd]?|confirm(?:s|ed)?|establish(?:es|ed)?|"
    r"reveals?|clearly\s+show)\b|证明|证实|充分说明",
    re.I,
)
# 通用缩写不必定义，报出来只会淹没真正的问题（首轮实测 4 条告警里 3 条是这类噪声）。
KNOWN_ACRONYM = {
    "PDF", "PDFS", "AI", "NLP", "API", "JSON", "GPU", "CPU", "HTTP", "HTTPS",
    "URL", "LLM", "LLMS", "XML", "HTML", "CSV", "DOI", "ISBN", "OCR", "SQL",
}
# 缩写定义模式：pipeline called SNAP / Xxx Yyy (SNAP) / 中文全称（SNAP）
DEF_PAT = re.compile(
    r"(?:called|named|termed|dubbed)\s+([A-Z][A-Z0-9]{1,})|"
    r"(?:[A-Z][a-z]+(?:\s+[A-Za-z\-]+){0,4})\s*\(([A-Z][A-Z0-9]{1,})\)|"
    r"[\u4e00-\u9fff]{2,10}\s*[（(]\s*([A-Z][A-Z0-9]{1,})\s*[）)]"
)


def n_units(text: str) -> int:
    """长度单位：汉字按字、英文按词。中文若只按词数统计会恒为 0，
    F5「长度比」就会算成 0%，对中文稿永远是假告警。"""
    return len(CJK.findall(text)) + len(WORD.findall(text))


def norm_num(tok: str) -> str:
    t = re.sub(r"[,\s％]", "", tok)
    t = re.sub(r"percentage\s*points?", "pct-pt", t)
    t = re.sub(r"points?", "pt", t)
    t = t.replace("percent", "%").replace("PERCENT", "%")
    return t


def nums(text: str) -> Counter:
    # 先摘掉引用标记：`[2]` 里的 2 不是数据，`(Smith et al., 2020)` 里的 2020 也不是。
    # 不摘的话，润色合并两句引用就会凭空多出一个「数值」。
    return Counter(norm_num(m.group(0)) for m in NUM.finditer(CITE.sub(" ", text)))


def cites(text: str) -> Counter:
    return Counter(re.sub(r"\s+", "", m.group(0)) for m in CITE.finditer(text))


def terms(text: str) -> set[str]:
    """术语用集合比较：同一术语多提一次不算问题，消失才算。"""
    toks: set[str] = set()
    for m in ACRONYM.finditer(text):
        t = m.group(0)
        if t.endswith("s") and t[:-1].isupper():
            t = t[:-1]          # PDFs → PDF
        if t.isupper():
            toks.add(t)
    toks |= {m.group(0) for m in CAMEL.finditer(text)}
    return toks


def undefined_acronyms(text: str) -> list[str]:
    """F7：缩写第一次出现的地方，前后 60 字内没有全称定义，就提一句。
    只对「首次」判定——第二次起再用缩写本来就是对的。"""
    defined = {g for m in DEF_PAT.finditer(text) for g in m.groups() if g}
    seen: set[str] = set()
    out: list[str] = []
    for m in ACRONYM.finditer(text):
        t = m.group(0).rstrip("s") if m.group(0).endswith("s") else m.group(0)
        if len(t) < 2 or t in seen or t in KNOWN_ACRONYM:
            continue
        seen.add(t)
        if t in defined:
            continue
        out.append(t)
    return out


def load_glossary(path: str) -> list[tuple[str, list[str]]]:
    """术语表：每行 `标准译名,变体1,变体2`（或 `English,中文,变体`）。
    只用来查「同一概念被写成了两种样子」，不替你决定用哪个译名。"""
    rows: list[tuple[str, list[str]]] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            cells = [c.strip() for c in re.split(r"[,\t]", line) if c.strip()]
            if len(cells) >= 2:
                rows.append((cells[0], cells[1:]))
    return rows


def verify(src: str, dst: str, glossary: list[tuple[str, list[str]]] | None = None) -> dict:
    issues = []
    ns, nd = nums(src), nums(dst)
    for tok, c in (ns - nd).items():
        issues.append({"code": "F1", "level": "F", "msg": f"数值 `{tok}` 消失（原 {c} 次）"})
    for tok, c in (nd - ns).items():
        issues.append({"code": "F1", "level": "F", "msg": f"数值 `{tok}` 是新增的（润色稿 {c} 次，原文 0 次）"})

    cs, cd = cites(src), cites(dst)
    for tok in cs - cd:
        issues.append({"code": "F2", "level": "F", "msg": f"引用 `{tok}` 丢失"})
    for tok in cd - cs:
        issues.append({"code": "F2", "level": "F", "msg": f"引用 `{tok}` 是新增的"})

    ts, td = terms(src), terms(dst)
    for tok in sorted(ts - td):
        issues.append({"code": "F3", "level": "F", "msg": f"术语/缩写 `{tok}` 在润色稿中消失"})
    for tok in sorted(td - ts):
        issues.append({"code": "F3", "level": "W", "msg": f"术语/缩写 `{tok}` 是新增的"})

    neg_s, neg_d = len(NEG.findall(src)), len(NEG.findall(dst))
    if neg_d < neg_s:
        issues.append({"code": "F4", "level": "F",
                       "msg": f"否定词由 {neg_s} 个减到 {neg_d} 个，可能改变了论断强度"})
    elif neg_d > neg_s:
        # 反向也要提：把 "at a measurable cost" 写成 "with no cost" 只是加了个 no，
        # 但结论从"有代价"变成"没代价"。改写本身允许新增否定（"needs no trained weights"
        # 就是正常润色），所以只记 W，不拦交付。
        issues.append({"code": "F4", "level": "W",
                       "msg": f"否定词由 {neg_s} 个增到 {neg_d} 个，确认新增的否定不是新结论"})

    ws, wd = n_units(src), n_units(dst)
    ratio = wd / max(ws, 1)
    # 中文稿的套话/冗余密度普遍高于英文，正常润色压缩 40% 不算删内容；
    # 英文压到 60% 以下才可疑。
    zh_share = len(CJK.findall(src)) / max(ws, 1)
    lo = 0.5 if zh_share > 0.3 else 0.6
    if ratio > 1.15:
        issues.append({"code": "F5", "level": "W", "msg": f"长度增加 {ratio:.0%}，可能引入了原文没有的内容"})
    elif ratio < lo:
        issues.append({"code": "F5", "level": "W", "msg": f"长度压缩到 {ratio:.0%}，可能删掉了限定条件"})

    # F6 断言强度：只有「对冲减少 + 强断言增加」同时成立才判 F 级。
    # 单纯压缩对冲词（may possibly → may）不该报错，那是润色的正常动作。
    h_s, h_d = len(HEDGE.findall(src)), len(HEDGE.findall(dst))
    s_s, s_d = len(STRONG.findall(src)), len(STRONG.findall(dst))
    if h_d < h_s and s_d > s_s:
        issues.append({"code": "F6", "level": "F",
                       "msg": f"对冲词 {h_s}→{h_d} 减少，强断言 `{s_s}→{s_d}` 增加，结论可能被抬高"})
    elif h_d < h_s:
        issues.append({"code": "F6", "level": "I",
                       "msg": f"对冲词 {h_s}→{h_d}（断言动词未增加，属正常压缩）"})

    # F7 缩写首现未定义：学术写作硬规范，但属风格问题，不拦提交。
    for tok in undefined_acronyms(dst)[:5]:
        issues.append({"code": "F7", "level": "W", "msg": f"缩写 `{tok}` 首次出现处没有全称"})

    # F8 术语表：标准译名在原文里出现过，润色稿却换成了变体 → 同一概念两种译名。
    for canon, variants in (glossary or []):
        if canon not in src:
            continue
        if canon in dst:
            continue
        hit = [v for v in variants if v in dst]
        if hit:
            issues.append({"code": "F8", "level": "F",
                           "msg": f"术语 `{canon}` 被换成了变体 `{hit[0]}`（同一概念两种译名）"})

    fatal = [i for i in issues if i["level"] == "F"]
    return {
        "passed": not fatal,
        "n_fatal": len(fatal),
        "n_warn": len([i for i in issues if i["level"] == "W"]),
        "words": {"src": ws, "dst": wd, "ratio": round(ratio, 3)},
        "numbers": {"src": sum(ns.values()), "dst": sum(nd.values())},
        "citations": {"src": sum(cs.values()), "dst": sum(cd.values())},
        "claims": {"hedge": [h_s, h_d], "strong": [s_s, s_d]},
        "terms_lost": sorted({i["msg"].split("`")[1] for i in fatal if i["code"] == "F3"}),
        "terms_added": sorted({i["msg"].split("`")[1] for i in issues if i["code"] == "F3" and i["level"] == "W"}),
        "issues": issues,
    }


def render(rep: dict) -> str:
    icon = "✓" if rep["passed"] else "✗"
    lines = [
        f"{icon} 保真校验：F 级 {rep['n_fatal']} 项，W 级 {rep['n_warn']} 项",
        f"  词数 {rep['words']['src']} → {rep['words']['dst']}（{rep['words']['ratio']:.0%}）｜"
        f" 数值 {rep['numbers']['src']} → {rep['numbers']['dst']} ｜"
        f" 引用 {rep['citations']['src']} → {rep['citations']['dst']} ｜"
        f" 对冲 {rep['claims']['hedge'][0]}→{rep['claims']['hedge'][1]}",
    ]
    for i in rep["issues"]:
        lines.append(f"  [{i['level']}] {i['code']} {i['msg']}")
    lines.append("  → 可以提交" if rep["passed"] else "  → 数值/引用/术语/断言有漂移，必须回改")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="润色保真校验")
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--glossary", help="术语表 CSV：标准译名,变体1,变体2")
    a = ap.parse_args(argv)
    g = load_glossary(a.glossary) if a.glossary else None
    rep = verify(Path(a.src).read_text(encoding="utf-8"),
                 Path(a.dst).read_text(encoding="utf-8"), g)
    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print(render(rep))
    return 0 if rep["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
