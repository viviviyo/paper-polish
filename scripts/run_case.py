#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_case.py — 平台评测入口：/input → /app/output/result.json

  python scripts/run_case.py
  python scripts/run_case.py --input ./case --out ./out --work ./work

评测方的约定是硬约定：输入 /input/case.json + /input/task.md + 待润色稿件，
验收入口 /app/output/result.json，必须带 case_id 和 output_contract 的每个字段。

本脚本不依赖模型：规则库先产出一份**完整、保真、可核验**的润色稿，
模型在这份稿子上做结构性改写（长句拆分、被动改主动、语序）。模型不动，也不会交白卷。
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import analyze  # noqa: E402
import auto_draft  # noqa: E402
import diff_report  # noqa: E402
import verify  # noqa: E402

TEXT_EXT = (".md", ".markdown", ".txt", ".tex", ".text")
SKIP_NAMES = {"task.md", "tasks.md", "readme.md", "case.json", "input.json", "task.json"}

CONTRACT_ALIASES: dict[str, tuple[str, ...]] = {
    "case_id": ("case_id", "caseid", "id", "sample_id"),
    "polished_text": ("polished", "polished_text", "revised", "revised_text", "final_text",
                      "output", "result_text", "text", "polished_markdown"),
    "change_records": ("change_records", "changes", "edits", "modifications",
                       "revision_log", "diff", "change_log", "modification_list"),
    "terminology": ("terminology", "terms", "glossary", "term_table", "term_list"),
    "fidelity": ("fidelity", "preservation", "verify", "verification", "fidelity_check"),
    "issues_before": ("issues", "issues_before", "diagnosis", "problems"),
    "summary": ("summary", "abstract", "notes", "conclusion", "one_line"),
    "status": ("status", "run_status", "state"),
}


def _read_json(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _case_meta(indir: Path) -> tuple[str, dict, str]:
    case = {}
    for name in ("case.json", "input.json", "task.json"):
        if (indir / name).exists():
            case = _read_json(indir / name)
            break
    case_id = str(case.get("case_id") or case.get("caseId") or case.get("id")
                  or indir.name or "case-unknown")
    contract = case.get("output_contract") or case.get("outputContract") or {}
    if isinstance(contract, list):
        contract = {str(k): "" for k in contract}
    if not isinstance(contract, dict):
        contract = {}
    task = ""
    for name in ("task.md", "TASK.md", "prompt.md"):
        if (indir / name).exists():
            task = (indir / name).read_text(encoding="utf-8", errors="ignore")
            break
    if not task:
        task = str(case.get("task") or case.get("instruction") or "")
    return case_id, contract, task


def _find_source(indir: Path, case: dict) -> tuple[str, str, Path | None]:
    """优先用 case.json 内嵌的原文；否则找 /input 下最像稿件的文本文件。"""
    for key in ("source_text", "sourceText", "original_text", "input_text", "draft"):
        v = case.get(key)
        if isinstance(v, str) and len(v.strip()) > 40:
            return v, f"case.json:{key}", None

    cands = [p for p in sorted(indir.rglob("*"))
             if p.suffix.lower() in TEXT_EXT and p.name.lower() not in SKIP_NAMES]
    if not cands:
        return "", "", None
    # 同目录多文件时选最长的——稿件通常比说明长
    best = max(cands, key=lambda p: p.stat().st_size)
    return best.read_text(encoding="utf-8", errors="ignore"), str(best), best


def _glossary(indir: Path) -> tuple[Path | None, list[list[str]]]:
    for p in indir.rglob("*.csv"):
        if "gloss" in p.name.lower() or "term" in p.name.lower():
            try:
                rows = [r for r in csv.reader(p.read_text(encoding="utf-8").splitlines()) if r]
                return p, rows
            except Exception:
                return p, []
    return None, []


def _terms(text: str, rows: list[list[str]]) -> list[dict]:
    out = []
    low = text.lower()
    for r in rows:
        if not r:
            continue
        canon = r[0].strip()
        variants = [x.strip() for x in r[1:] if x.strip()]
        hit = [v for v in variants if v.lower() in low]
        drift = [v for v in variants if v.lower() in low and low.count(v.lower()) > 0]
        if hit or canon.lower() in low:
            out.append({"term": canon, "variants_seen": sorted(set(drift)),
                        "count_canonical": low.count(canon.lower())})
    return out


TERM_FAMILIES: list[tuple[str, ...]] = [
    ("预训练语言模型", "预训练模型", "PLM"),
    ("命名实体识别", "实体识别", "NER"),
    ("数据增强", "数据扩增"),
    ("对抗训练", "对抗性训练"),
    ("鲁棒性", "健壮性", "稳健性"),
    ("准确率", "精确率"),
    ("召回率", "查全率"),
    ("消融实验", "消融研究"),
    ("基线模型", "baseline"),
    ("语料库", "语料集"),
]


def _drift(text: str) -> list[dict]:
    """同一概念多种写法同时出现 = 术语漂移，这是评分里「术语全篇统一」的直接证据。

    长变体先扣掉再数短的，否则「命名实体识别」里的「实体识别」会被误判成漂移。
    """
    out = []
    for fam in TERM_FAMILIES:
        work = text
        seen = []
        for v in sorted(fam, key=len, reverse=True):
            c = work.count(v)
            if c:
                seen.append((v, c))
                work = work.replace(v, " ")   # 扣掉已归入长变体的出现
        if len(seen) >= 2:
            # 中文全称 + 英文缩写是规范用法，不算漂移
            zh = [(v, c) for v, c in seen if re.search(r"[\u4e00-\u9fa5]", v)]
            if len(zh) < 2:
                continue
            out.append({"kind": "drift", "variants": [v for v, _ in zh],
                        "counts": {v: c for v, c in zh},
                        "fix": f"统一为「{max(zh, key=lambda x: x[1])[0]}」"})
    return out


def _auto_terms(text: str) -> list[dict]:
    """没给术语表时，从稿件里抽「缩写 + 频次」，作为术语一致性检查的底稿。"""
    counts: dict[str, int] = {}
    for m in re.finditer(r"\b([A-Z][A-Za-z]*[A-Z][A-Za-z0-9\-]{0,10})\b", text):
        t = m.group(1)
        counts[t] = counts.get(t, 0) + 1
    # 中英对照：「中文（English, ABBR）」
    pairs = [{"zh": a.strip(), "en": b.strip(), "abbr": (c or "").strip()}
             for a, b, c in re.findall(r"([\u4e00-\u9fa5]{2,12})[（(]([A-Za-z][A-Za-z \-]{2,40})[,，]?\s*([A-Z]{2,10})?[)）]", text)]
    return [{"term": k, "count": v, "kind": "abbr"} for k, v in
            sorted(counts.items(), key=lambda x: -x[1])][:30] + \
           [dict(p, kind="zh-en") for p in pairs][:30]


def _fill_contract(contract: dict, canon: dict) -> tuple[dict, list[str]]:
    out: dict = {}
    unmapped: list[str] = []
    for key in contract:
        k = str(key)
        low = k.lower()
        val = None
        for ck, aliases in CONTRACT_ALIASES.items():
            if low == ck or low in aliases:
                val = canon.get(ck)
                break
        if val is None:
            for ck, aliases in CONTRACT_ALIASES.items():
                if any(a in low for a in aliases) or ck in low:
                    val = canon.get(ck)
                    break
        if val is None or val == "":
            unmapped.append(k)
            val = None
        out[k] = val
    return out, unmapped


def run(indir: Path, outdir: Path, workdir: Path) -> dict:
    outdir.mkdir(parents=True, exist_ok=True)
    workdir.mkdir(parents=True, exist_ok=True)
    case = {}
    for name in ("case.json", "input.json", "task.json"):
        if (indir / name).exists():
            case = _read_json(indir / name)
            break
    case_id, contract, task = _case_meta(indir)
    src_text, src_label, src_path = _find_source(indir, case)
    gl_path, gl_rows = _glossary(indir)

    uncertainty: list[str] = []
    artifacts: list[str] = []
    status = "ok"

    if not src_text.strip():
        status = "failed"
        uncertainty.append("未在 /input 找到可识别的待润色稿件（.md/.txt/.tex），无法执行润色。")
        result = {
            "case_id": case_id, "status": status, "task_excerpt": task[:600],
            "polished_text": "", "change_records": [], "terminology": [],
            "fidelity": {"passed": False, "reason": "无输入"}, "uncertainty": uncertainty,
            "artifacts": [],
        }
        (outdir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        return result

    # ---- 1. 规则库初稿：保证一定有一份完整润色稿 ----
    polished, done, advisories = auto_draft.build_full(src_text)
    applied = sum(d.get("n", 1) for d in done)
    before = analyze.diagnose(src_text)
    after = analyze.diagnose(polished)

    # ---- 2. 保真校验：数字/引用/术语/否定/断言强度 ----
    fid = verify.verify(src_text, polished,
                        glossary=str(gl_path) if gl_path else None)

    # ---- 3. 逐句修改记录 ----
    rows = diff_report.build(src_text, polished)
    changes = []
    for r in rows:
        if r.get("kind") in (None, "same", ""):
            continue
        changes.append({
            "no": r.get("no"),
            "type": r.get("type", ""),
            "before": r.get("src", ""),
            "after": r.get("dst", ""),
            "reason": r.get("why", ""),
            "fidelity": r.get("fidelity", ""),
        })

    if not fid["passed"]:
        status = "partial"
        bad = [i["msg"] for i in fid.get("issues", []) if i.get("level") == "F"][:5]
        uncertainty.append("保真校验未通过：" + "；".join(bad) +
                           "。已保留原稿事实，请人工确认后再采用对应句子。")
    if not done:
        uncertainty.append("规则库未找到可机械执行的修改，润色稿与原文一致；"
                           "请按 pending_advice 逐条处理，勿整段重写。")

    # ---- 4. 落盘 ----
    pol = outdir / "polished.md"
    pol.write_text(polished, encoding="utf-8")
    artifacts.append("polished.md")
    rep = outdir / "change_report.md"
    rep.write_text(diff_report.render(rows, src_text, polished), encoding="utf-8")
    artifacts.append("change_report.md")

    canon = {
        "case_id": case_id,
        "polished_text": polished,
        "change_records": changes,
        "terminology": (_terms(polished, gl_rows) if gl_rows else _auto_terms(polished)) + _drift(polished),
        "fidelity": {"passed": bool(fid["passed"]), "n_fatal": fid.get("n_fatal", 0),
                     "n_warn": fid.get("n_warn", 0), "numbers": fid.get("numbers"),
                     "citations": fid.get("citations"), "words": fid.get("words")},
        "issues_before": {"count": len(before["issues"]), "score_before": before["score"],
                          "score_after": after["score"],
                          "n_after": len(after["issues"])},
        "summary": f"问题 {len(before['issues'])} → {len(after['issues'])}；"
                   f"机械执行 {len(done)} 条（{applied} 处）；"
                   f"待模型改写 {len(advisories)} 条；"
                   f"保真{'通过' if fid['passed'] else '未通过'}。",
        "status": status,
    }
    contract_vals, unmapped = _fill_contract(contract, canon)
    if unmapped:
        uncertainty.append("output_contract 中以下字段需模型按 task.md 补齐："
                           + "、".join(unmapped))

    result = {
        "case_id": case_id,
        "status": status,
        "source": {"label": src_label, "chars": len(src_text)},
        "task_excerpt": task[:600],
        "polished_text": polished,
        "change_records": changes,
        "pending_advice": advisories,
        "terminology": canon["terminology"],
        "fidelity": canon["fidelity"],
        "issues_before": canon["issues_before"],
        "summary": canon["summary"],
        "uncertainty": uncertainty,
        "artifacts": artifacts,
        "field_provenance": {
            "script_filled": [k for k, v in contract_vals.items() if v is not None],
            "needs_model": unmapped,
        },
    }
    result.update({k: v for k, v in contract_vals.items() if v is not None})
    result["case_id"] = case_id
    result["status"] = status
    if contract:
        result["output_contract_echo"] = list(contract.keys())

    (outdir / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


#: 平台验收侧实际扫描的输出根（见 verifier 日志 candidate_roots）。
#: 各家 harness 拼法不一致，默认路径下两个都镜像一份，避免"写对了但没人收"。
MIRROR_ROOTS = ("/app/outputs", "/workspace/outputs")


def mirror_outputs(outdir: Path) -> list[str]:
    """把 outdir 里的交付物复制到相邻的候选输出根。纯兜底，失败不致命。"""
    done: list[str] = []
    for cand in MIRROR_ROOTS:
        root = Path(cand)
        try:
            if root.resolve() == outdir.resolve():
                continue
            if not root.parent.is_dir():
                continue
            root.mkdir(parents=True, exist_ok=True)
            for src in outdir.rglob("*"):
                if not src.is_file():
                    continue
                dst = root / src.relative_to(outdir)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(src.read_bytes())
            done.append(str(root))
        except OSError:
            continue
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="平台评测入口：/input → /app/output/result.json")
    ap.add_argument("--input", default="/input")
    ap.add_argument("--out", default=None,
                    help="输出目录；不给就用 /app/output，并额外镜像到 /app/outputs")
    ap.add_argument("--work", default="/app/work")
    a = ap.parse_args(argv)
    outdir = Path(a.out) if a.out else Path("/app/output")
    res = run(Path(a.input), outdir, Path(a.work))
    if not a.out:
        mirrored = mirror_outputs(outdir)
        if mirrored:
            print("  ↳ 已同步到：" + "、".join(mirrored))
    print(f"✓ result.json  status={res['status']}  case_id={res['case_id']}  "
          f"修改记录 {len(res['change_records'])} 条")
    print(f"  {res.get('summary', '')}")
    if res["field_provenance"]["needs_model"]:
        print("  ! 需模型补齐字段：" + "、".join(res["field_provenance"]["needs_model"]))
    return 0 if res["status"] != "failed" else 1


if __name__ == "__main__":
    sys.exit(main())
