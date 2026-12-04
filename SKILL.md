---
name: paper-polish
description: 学术语言润色，含"改完必须验证事实没变"的保真校验。当用户要润色论文段落/摘要/审稿回复、把中式英语改地道、压缩冗长表述、或要求润色"不能改数字和结论"时使用。触发词：润色、改写论文、学术英语、中式英语、proofread、polish、abstract 改写、赛题 06。
---

# paper-polish · 学术语言润色（带保真校验）

## 这个 Skill 的立场

多数润色工具只做"改得更好看"，但学术写作里真正的事故是**润色把事实改了**：

- `87.4%` 变成 `roughly 90%`
- `may reduce` 变成 `reduces`（对冲词被抹掉，结论变强）
- `[12]` 引用在改写时被吞掉
- 限定条件 `under the 3-publisher setting` 被删，「有条件成立」变成「普遍成立」

所以本 Skill 把润色拆成**诊断 → 改写 → 保真校验**三步，其中前后两步都是确定性代码，模型只负责中间一步的改写。

## 工作流

```bash
# 1. 诊断：把问题定位到行号与具体片段
python scripts/analyze.py draft.md

# 2. 改写（模型按 SKILL 里的改写协议执行，写入 draft_polished.md）

# 3. 保真校验：数字 / 引用 / 术语 / 否定 / 长度
python scripts/verify.py draft.md draft_polished.md

# 4. 复诊：确认问题数下降且没有引入新问题
python scripts/analyze.py draft_polished.md
```

第 3 步退出码非 0 就**不许交付**，必须回改。

## 诊断的八类问题（中英双语规则库）

| 代号 | 类别 | 英文例子 | 中文例子 |
| --- | --- | --- | --- |
| W | 冗余表达 | `in order to` → `to`；`due to the fact that` → `because` | `众所周知`、`在一定程度上`、`通过…的方式`、`基于…的基础上` |
| N | 名词化 | `the utilization of` → `using`；`conducted an investigation of` → `investigated` | `对 X 进行了系统的分析` → `分析 X`；`进行了研究` → `研究` |
| H | 对冲堆叠 | `may possibly`、`could potentially` | `似乎可以`、`或许能够`、`有可能`、`在某种程度上` |
| V | 模糊量化 | `significantly`、`substantially`（同句无数字时才算问题） | `显著提升`、`大幅提高`、`大量实验`（附近无数字时才算问题） |
| C | 中式表达 / 口语 | `according to … we can see`、`plays an important role in` | `越来越多的`、`本文主要介绍了`、`在…方面` |
| Y | 套话空话 | — | `具有重要的理论意义`、`取得了一定的成果`、`起到了关键作用`、`为…提供了新的思路` |
| L | 长句 | 单句 > 35 词 | 单句 > 60 字 |
| P | 被动密集 | 同一句 ≥2 处被动 | 同一句 ≥2 个「被」 |
| R | 重复 | 同一实词 60 词窗口内 ≥3 次 | 不做（中文分词不可靠，误报率高） |

**度量单位**：英文按词、中文按字、混合文本相加。这个细节不是小事——早期版本按英文词数统计，
中文稿长度恒为 0，语言分永远 100/100，等于对中文完全失效。

诊断输出带 `语言分`（0–100，按严重度加权、按度量单位归一），可直接作为"改前 / 改后"的量化对比。

中文样例（`tests/zh_draft.md` → `tests/zh_polished.md`）：

```
282 字 / 8 句 · 问题 15 处（密度 5.32/100 字）· 语言分 66/100
  [套话]     随着深度学习技术的快速发展      → （删或改成事实）
  [冗余]     众所周知，                    → （删）
  [冗余]     基于构建的中文医学语料库的基础上  → 基于…/在…基础上
  [名词化]   进行了系统的分析                → 改实义动词
  [套话]     具有重要的理论意义              → （删）
  [被动]     被…被…                       → 改主动
→ 润色后：169 字，问题 0 处，语言分 100/100，数值 5→5 一致，保真校验通过
```

## 改写协议（给模型）

1. **只改诊断出来的位置 + 明显语法错误。** 不要整段重写，不要换句式炫技。
2. **数字、单位、引用标记、专有名词、术语一个不动。** 需要换算就单独加注，不要替换原数字。
3. **对冲词可以减，但只能减到"结论强度不变"为止。** `may reduce` 不许变 `reduces`；除非原文有统计显著性的直接证据。
4. **限定条件必须保留。** `on this dataset`、`under the 3-publisher setting`、`in our experiments` 这类范围限定，删掉就等于扩大结论。
5. **不增内容。** 不许补原文没有的机制解释、相关工作、展望。需要补的建议写在单独一节"建议作者补充"，不混进正文。
6. **中文稿润色时**保留学科术语原样，不要为了通顺换成本土化说法。
7. 改完自己先跑一遍 `verify.py`，有 F 级差异先自己修。

## 输入输出

| | 说明 |
| --- | --- |
| 输入 | `.md` / `.txt` 纯文本段落（从 Word/PDF 里粘出来即可） |
| 输出 | 诊断报告（终端 / `--json`）；保真校验报告；改写稿由模型写入新文件 |
| 不做 | 不改 LaTeX 命令结构（`\cite{}` 会被当普通文本），不做翻译，不做查重 |

## 自测

```bash
python -m unittest discover -s tests -v                                                    # 19 项
python scripts/analyze.py tests/fixtures/draft_bad.md tests/fixtures/draft_polished.md   # 英文前后对比
python scripts/verify.py  tests/fixtures/draft_bad.md tests/fixtures/draft_polished.md   # 应通过
python scripts/analyze.py tests/zh_draft.md tests/zh_polished.md                          # 中文前后对比
python scripts/verify.py  tests/zh_draft.md tests/zh_polished.md                          # 应通过
```

## 已知边界

- 中文规则库是**规则型**的，覆盖「套话 / 动词虚化 / 模糊量化 / 被动 / 长句」这些可枚举的毛病；
  搭配不当、逻辑跳跃这类需要理解的判断仍然抓不到，得靠人读。
- `verify.py` 只保证**可机械校验**的保真（数字/引用/术语/否定/长度），不承诺语义等价——语义是否走样仍需人读一遍。
- 术语识别依赖大小写（缩写、驼峰），全小写术语（`transformer`）不做术语保真检查。
- 被动语态检测是正则近似，`is shown in Fig. 3` 这种合理的被动也会被计入，属提示不属错误。
- 中文做不了「重复词」检测（没有分词，n-gram 误报率太高），这一项对中文直接跳过。
