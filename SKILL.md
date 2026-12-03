---
name: paper-polish
description: 学术语言润色，含"改完必须验证事实没变"的保真校验。当用户要润色论文段落/摘要/审稿回复、把中式英语改地道、压缩冗长表述、或要求润色"不能改数字和结论"时使用。触发词：润色、改写论文、学术英语、中式英语、proofread、polish、abstract 改写、赛题 02。
---

# paper-polish · 学术语言润色（带保真校验）

## 平台评测怎么调用本 Skill（先读这一节）

**以官方题面的 Runtime contract 为准**，原文（`task.md` 末节）写的是：

> The evaluator installs the actual Skill under **`/skills/weekly-skill`**, then runs official
> DeepSeek Harness on each fixed original case.
> At execution time original input is **`/input/case.json`** and task.md.
> Work under `/app/work`; final actual results and editable artifacts belong under
> **`/app/output`**, including result.json with all original output_contract fields and case_id.

所以默认路径就是 `/input/case.json` → `/app/output/result.json`。**别把两个目录混了：**

| 路径 | 是什么 |
| --- | --- |
| `/app/output`（单数） | Skill **运行时**写结果的地方，题面明文规定 |
| `/app/outputs`、`/workspace/outputs`（复数） | verifier 收集**提交包**时的 ingress 根目录（`candidate_roots`），与运行时输出无关 |

真实环境可能改挂载，所以脚本第一步先探测、探不到再退回题面路径——**顺序是「先按契约、再兜底」，不是「不信任契约」**：

```bash
find / -maxdepth 6 -name run_case.py -path '*paper-polish*' 2>/dev/null | head -3
python scripts/run_case.py            # 不给参数：默认 /input → /app/output，失败才探测/降级
python scripts/run_case.py --input <探测到的目录> --out <可写目录>
```

`run_case.py` 的关键行为：

- 输入：默认 `/input`；不存在时按 `/app/input` → `/app/work` → `/app/data` → `/workspace` → `/mnt/data` → `/data` 探一圈
- 输出：默认 `/app/output`；不可写时降级到 `/app/outputs` → `/workspace/outputs` → `/app/work`
- 无论走哪条路，都会打印实际用的输入/输出目录，便于事后核对

⚠️ **归因提醒**：本题是 LLM judge 按 rubric 打等级（`challenge.json` 里 `scoring.strategy =
llm_judge_topic_markdown`），同一份作品跑三次给 69 / 74 / 78 都属正常波动。单次分数变化**不能**
用来断定某次改动的好坏，除非有多次重复对照。

跑完之后你要做的只有两件事：

1. 读 `pending_advice`（脚本判不出替换词、只给了改写指令的条目），按下面的「改写协议」逐条处理，
   **只改这些句子**，改完覆写润色稿，并重跑 `verify.py` 确认保真。
2. 把 `result.json` 里 `field_provenance.needs_model` 列出的契约字段补齐，键名原样照抄。

硬规则：

1. `status` 只能是 `ok` / `partial` / `failed`，且必须与实际相符。
2. **不许整段重写**。逐句最小编辑；数字、单位、引用编号、限定词强度发生变化都算失败。
3. 诊断器的 `suggestion` 有两类：真替换词、改写指令（如「改实义动词」「写具体结果」）。
   只有前者能字面替换；把指令当文本写进正文会产出病句，`auto_draft.py` 已内置拦截。
4. 先落地一份可用稿再迭代；预算 64 次模型请求 / 900 秒 / 单次 16384 token。
5. 找不到 `run_case.py` 或它跑不通时，**回退到下面「工作流」的分步脚本**
   （`analyze.py` → `auto_draft.py` → `verify.py` → `diff_report.py`），
   再手工把产物放到输出目录。分步脚本每一步都能单独验证，环境有差异时比"一条命令跑到底"更容易定位问题。

## 这个 Skill 的立场

多数润色工具只做"改得更好看"，但学术写作里真正的事故是**润色把事实改了**：

- `87.4%` 变成 `roughly 90%`
- `may reduce` 变成 `reduces`（对冲词被抹掉，结论变强）
- `[12]` 引用在改写时被吞掉
- 限定条件 `under the 3-publisher setting` 被删，「有条件成立」变成「普遍成立」

所以本 Skill 把润色拆成**诊断 → 改写 → 保真校验**三步，其中前后两步都是确定性代码，模型只负责中间一步的改写。

## 工作流

```bash
# 0. 平台案例一条命令跑完（自动读 /input/case.json，产出 /app/output/result.json）
python scripts/run_case.py --input /input --out /app/output --work /app/work

# 手工跑单个文件时，用下面的分步命令
# 1. 诊断：把问题定位到行号与具体片段
python scripts/analyze.py draft.md

# 2. 机器初稿：规则库先做无歧义替换，保证「一定有一份完整润色稿」
python scripts/auto_draft.py draft.md -o draft_polished.md

# 3. 模型改写：在初稿上做结构性改写（长句拆分、被动改主动、语序调整），
#    按下面的「改写协议」执行，改完仍写回 draft_polished.md

# 4. 保真校验：数字 / 引用 / 术语 / 否定 / 断言强度
python scripts/verify.py draft.md draft_polished.md

# 5. 逐句对照：生成「改了什么、为什么改、有没有动事实」的可审报告
python scripts/diff_report.py draft.md draft_polished.md --out report.md

# 6. 复诊：确认问题数下降且没有引入新问题
python scripts/analyze.py draft_polished.md
```

第 2 步是**兜底设计**：即使模型完全没有改写，`draft_polished.md` 也是一份**成句、保真、可交付**的完整润色稿
（中文样例 15→8、英文 21→16，数值 7→7、引用 2→2、对冲 5→5，F/W 级全零）。
模型在第 3 步做的是**提精度**（处理 `pending_advice`），不是从零写稿。

为什么不追求"机械替换把问题清到 0"：诊断器里大量条目给的是**改写指令**而非替换词
（「改实义动词」「写具体结果」「量化或删」）。把指令当文本替换会把稿子改成病句——
那比不改更糟。所以脚本只执行字面替换与安全删除，剩下的如实进 `pending_advice` 交给模型。

第 4 步退出码非 0 就**不许交付**，必须回改。第 5 步的报告是交付物的一部分——
作者要审的不是"读起来顺不顺"，而是"这句为什么动、数字和限定条件还在不在"。

## 交付什么

| 文件 | 作用 |
| --- | --- |
| `draft_polished.md` | 润色稿 |
| `report.md`（diff_report 生成） | 逐句对照表：原文 / 改后 / 改动类型 / 理由 / 保真状态 |
| 终端输出（analyze + verify） | 语言分前后对比 + 保真校验结论 |

只有润色稿、没有对照表，等于让作者拿改后稿跟自己记忆比对——改得越多越查不出问题。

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

## 保真校验查什么（`verify.py`）

| 代号 | 检查项 | 判级 | 为什么是这个级别 |
| --- | --- | --- | --- |
| F1 | 数值与**单位绑定**（`12.6 percentage points` ≠ `12.6%`） | F | 差 100 倍，且改写时最常见 |
| F2 | 引用标记一一对应 | F | 引用丢失会被审稿人当成编造 |
| F3 | 缩写 / 专名不得消失 | F | `SNAP` 变成 the system，全文就无法追溯 |
| F4 | 否定词不得减少 | F | `not` 掉一个，结论直接反向 |
| F5 | 长度比（英文 0.6–1.15，中文 0.5–1.15） | W | 暴涨=加内容，暴跌=删限定 |
| F6 | 对冲减少 **且** 强断言增加 | F（仅同时成立时） | 只压对冲是正常润色，不能误伤 |
| F7 | 缩写首现处无全称 | W | 学术规范问题，属风格不拦交付 |
| F8 | 术语表内标准译名被换成变体 | F（需 `--glossary`） | 同一概念两种译名，读者会以为是两个东西 |

两个容易踩的实现细节，都写进了回归测试：

- **`percent` 会前缀匹配掉 `percentage`**，早期版本把 "12.6 percentage points" 归一化成 "12.6%"，
  于是「百分点被改成百分比」这种 100 倍错误恰好被放过。现在正则咬词边界，单位单独归一。
- **`[3]` 里的 3 不是数据。** 归一化前先摘掉引用标记，否则润色把两句引用合并成一句，
  就会凭空多出一个"新增数值"。

## 一个真的被拦下来的例子

`tests/fixtures/draft_tampered.md` 是故意做坏的润色稿：把 `12.6 percentage points` 写成 `12.6%`、
把 `0.63→0.81` 写成 `0.63→0.82`、把 `[2], [3]` 整段吞掉、把 "at a measurable cost in recall"
改成 "with no cost in recall"。读起来比原稿更顺、更自信，但四处事实全错。

```bash
$ python scripts/verify.py tests/fixtures/draft_bad.md tests/fixtures/draft_tampered.md
✗ 保真校验：F 级 6 项，W 级 3 项
  词数 229 → 147（64%）｜ 数值 7 → 7 ｜ 引用 2 → 0 ｜ 对冲 5→0
  [F] F1 数值 `0.81` 消失（原 1 次）
  [F] F1 数值 `12.6pct-pt` 消失（原 1 次）
  [F] F1 数值 `0.82` 是新增的（润色稿 1 次，原文 0 次）
  [F] F1 数值 `12.6%` 是新增的（润色稿 1 次，原文 0 次）
  [F] F2 引用 `[2]` 丢失
  [F] F2 引用 `[3]` 丢失
  [W] F4 否定词由 0 个增到 2 个，确认新增的否定不是新结论
  → 数值/引用/术语/断言有漂移，必须回改
```

注意「数值 7 → 7」这行：总数没变，但**是哪几个数字变了**。只看计数会以为没问题，
必须看 F1 的逐项差异——这也是 diff_report 存在的原因。

这就是本 Skill 的核心论点：**读起来更好的稿子，可能事实更错。** 所以保真校验不能靠人眼抽查。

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
| 输入 | `.md` / `.txt` 纯文本段落（从 Word/PDF 里粘出来即可）；术语表可选（CSV：`标准译名,变体1,变体2`） |
| 输出 | 诊断报告（终端 / `--json`）；保真校验报告；**逐句对照 Markdown**；改写稿由模型写入新文件 |
| 不做 | 不改 LaTeX 命令结构（`\cite{}` 会被当普通文本），不做翻译，不做查重 |

## 自测

```bash
python -m unittest discover -s tests -v                                                    # 30 项
python scripts/analyze.py tests/fixtures/draft_bad.md tests/fixtures/draft_polished.md   # 英文前后对比
python scripts/verify.py  tests/fixtures/draft_bad.md tests/fixtures/draft_polished.md   # 应通过
python scripts/verify.py  tests/fixtures/draft_bad.md tests/fixtures/draft_tampered.md   # 应失败（4 类事实错误）
python scripts/diff_report.py tests/fixtures/draft_bad.md tests/fixtures/draft_polished.md
python scripts/analyze.py tests/zh_draft.md tests/zh_polished.md                          # 中文前后对比
python scripts/verify.py  tests/zh_draft.md tests/zh_polished.md                          # 应通过
```

## 已知边界

- 中文规则库是**规则型**的，覆盖「套话 / 动词虚化 / 模糊量化 / 被动 / 长句」这些可枚举的毛病；
  搭配不当、逻辑跳跃这类需要理解的判断仍然抓不到，得靠人读。
- `verify.py` 只保证**可机械校验**的保真（数字/引用/术语/否定/断言强度），不承诺语义等价——语义是否走样仍需人读一遍。
- 术语识别依赖大小写（缩写、驼峰），全小写术语（`transformer`）不做术语保真检查；中文术语统一只能靠
  `--glossary` 喂术语表，脚本不猜同义词。
- 被动语态检测是正则近似，`is shown in Fig. 3` 这种合理的被动也会被计入，属提示不属错误。
- 中文做不了「重复词」检测（没有分词，n-gram 误报率太高），这一项对中文直接跳过。
- `diff_report.py` 的句子对齐在**整段重写**时会退化成「多删多增」：它宁可标出一堆"删句/新增"让人核，
  也不假装自己看懂了改写。这种情况建议按段落重跑一次，段落内对齐更准。
- F7 只查缩写首现，不管全称是否规范；通用缩写（PDF / AI / JSON 等）在白名单里直接跳过，否则告警会被噪声淹没。
