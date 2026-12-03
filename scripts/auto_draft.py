#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
auto_draft.py — 用规则库生成「机器初稿」

目的：让交付物永远有一份**完整、成句、保真**的润色稿，哪怕模型一次都没改写。

关键约束：诊断器的 suggestion 有两种形态——
  1) 真实替换词：`越来越多的` → `日益增多的`
  2) 改写指令：`（删）`、`改实义动词`、`写具体结果`、`量化或删`
只有第 1 类和纯删除指令可以机械执行；把第 2 类当文本替换会把稿子改成病句。
所以本脚本只执行字面替换与安全删除，其余全部进 `advisories`（建议清单），不改正文。

用法：
  python scripts/auto_draft.py <原文.md> -o <输出.md>
  python scripts/auto_draft.py <原文.md>            # 打印到 stdout
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import analyze  # noqa: E402

# ---- 1. 固定字面替换：左右都能直接换，不改变信息 ----
EXACT: dict[str, str] = {
    "越来越多的": "日益增多的",
    "进行了系统的分析": "进行了系统分析",
    "进行了系统的研究": "进行了系统研究",
    "进行的研究": "的研究",
    "本文主要介绍了": "本文介绍了",
    "本文主要研究了": "本文研究了",
    "通过引入对抗训练的方式": "通过引入对抗训练",
    "通过使用数据增强的方式": "通过数据增强",
    "取得了较好的效果": "取得了较好效果",
    "in order to": "to",
    "due to the fact that": "because",
    "a large number of": "many",
    "it is worth noting that": "notably",
    "plays an important role in": "is central to",
    "in recent years": "recently",
}

# ---- 2. 结构可预测的句式规则：捕获组重组，不引入新信息 ----
RULES: list[tuple[str, str, str]] = [
    (r"基于(.{2,40}?)的基础上", r"在\1基础上", "赘余介词框架"),
    (r"对(.{2,30}?)进行了(.{2,12}?)的分析", r"对\1进行了\2分析", "名词化赘余"),
    (r"对(.{2,30}?)进行了(.{2,12}?)的研究", r"对\1进行了\2研究", "名词化赘余"),
    (r"随着(.{2,30}?)的快速发展", r"随着\1的发展", "套话降级"),
    (r"在(.{2,20}?)方面具有重要的(理论意义|实践价值)", r"在\1方面有\2", "空泛断言收敛"),
]

# 纯删除指令：只有这两个字符串才算「可以删」，其余含「删」的建议一律不动
DELETE_HINTS = {"（删）", "(删)", "（删除）", "(删除)"}

# 出现这些片段说明指令被误当文本写进正文 —— 兜底判定，宁可退回原文
META_MARKERS = ("改实义动词", "写具体结果", "给出数值", "直接给贡献", "量化或删",
                "用状语", "改主动", "具体化", "改成事实", "改被动", "（删", "(删")


def _has_fact(s: str) -> bool:
    """含数字或引用标记的片段不删：删掉就是丢事实。"""
    return bool(re.search(r"\d|\[\d+\]|\([A-Z][a-z]+ et al\.?,? \d{4}\)", s))


def apply_rules(text: str) -> tuple[str, list[dict]]:
    applied: list[dict] = []
    out = text
    for span, rep in EXACT.items():
        if span in out:
            n = out.count(span)
            out = out.replace(span, rep)
            applied.append({"before": span, "after": rep, "type": "字面替换", "n": n})
    for pat, rep, label in RULES:
        def _sub(m):
            applied.append({"before": m.group(0), "after": m.expand(rep),
                            "type": label, "n": 1})
            return m.expand(rep)
        out = re.sub(pat, _sub, out)
    return out, applied


def apply_deletions(text: str, issues: list[dict]) -> tuple[str, list[dict]]:
    """只执行 suggestion 明确为「（删）」且不含事实的删除。"""
    done: list[dict] = []
    lines = text.split("\n")
    for iss in issues:
        if (iss.get("suggestion") or "").strip() not in DELETE_HINTS:
            continue
        span = (iss.get("span") or "").strip()
        idx = int(iss.get("line") or 0) - 1
        if not span or not (0 <= idx < len(lines)) or span not in lines[idx]:
            continue
        if _has_fact(span):
            continue
        lines[idx] = lines[idx].replace(span, "", 1)
        done.append({"before": span, "after": "", "type": "删除冗余", "n": 1})
    return "\n".join(lines), done


def is_corrupted(text: str) -> bool:
    return any(m in text for m in META_MARKERS)


def advise(text: str) -> list[dict]:
    """无法机械执行的诊断项，如实列成建议，不写进正文。"""
    out = []
    for iss in analyze.diagnose(text)["issues"]:
        sug = (iss.get("suggestion") or "").strip()
        span = (iss.get("span") or "").strip()
        if not span:
            continue
        out.append({"line": iss.get("line"), "span": span, "advice": sug,
                    "kind": iss.get("kind") or iss.get("type") or ""})
    return out


def build_full(text: str) -> tuple[str, list[dict], list[dict]]:
    """返回 (润色稿, 已执行的修改, 未执行的建议)。"""
    issues = analyze.diagnose(text)["issues"]
    draft, done1 = apply_rules(text)
    draft, done2 = apply_deletions(draft, issues)
    done = done1 + done2

    if is_corrupted(draft):          # 兜底：宁可退回原文，也不交病句
        return text, [], advise(text)
    return draft, done, advise(draft)


def build(text: str) -> tuple[str, int, int]:
    """兼容旧接口：(润色稿, 替换处数, 原文问题数)。"""
    draft, done, _ = build_full(text)
    n_applied = sum(d.get("n", 1) for d in done)
    return draft, n_applied, len(analyze.diagnose(text)["issues"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="规则库生成润色初稿")
    ap.add_argument("src")
    ap.add_argument("-o", "--out", default=None)
    a = ap.parse_args(argv)

    text = Path(a.src).read_text(encoding="utf-8")
    draft, done, adv = build_full(text)
    after = analyze.diagnose(draft)

    if a.out:
        Path(a.out).write_text(draft, encoding="utf-8")
        print(f"初稿写入 {a.out}")
        print(f"问题数 {len(analyze.diagnose(text)['issues'])} → {len(after['issues'])}"
              f"（执行 {len(done)} 条，建议 {len(adv)} 条未自动改）")
        print("提示：建议清单里的结构性改写（长句拆分、被动改主动、补具体结果）"
              "仍需模型按 SKILL.md 处理；统计信息只打印终端，不写进文件。")
    else:
        print(draft)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
