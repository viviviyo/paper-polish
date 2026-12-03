# paper-polish · 学术语言润色（带保真校验）

> 玻尔高校挑战赛 · 郑大分站赛（第一期）赛题 02 参赛作品
> 润色稿改得再好，只要改掉了一个数字或一句对冲词，就是学术事故。本作品让"没改事实"变成可执行的检查。

---

## 一、解决了什么问题

学术润色的真实风险不在文笔，在于**改动的副作用无人发现**：

| 副作用 | 后果 |
| --- | --- |
| `87.4%` 被写成 `roughly 90%` | 数字失真，审稿人一查就挂 |
| `12.6 percentage points` 被写成 `12.6%` | 差 100 倍，且读起来毫无异样 |
| `may reduce` 被改成 `reduces` | 结论强度被偷偷放大 |
| `[12]` 引用在重写句子时被吞 | 学术不端嫌疑 |
| 删掉 `on this dataset` | 「有条件成立」变成「普遍成立」 |

现有做法（把段落丢给模型说"帮我润色"）有两个结构性缺陷：**改了什么说不清**（没有 diff 依据）、**改坏了看不出**（没有校验）。本作品把润色拆成四步，三步是确定性代码：

```
诊断（可枚举、定位到行） → 改写（模型，只动被诊断的位置） → 保真校验（8 项） → 逐句对照报告
```

## 二、带来多大改善（可复现）

样本 `tests/fixtures/draft_bad.md`：一段 218 词、塞满中式表达与冗余的论文摘要。

| 指标 | 改前 | 改后 |
| --- | --- | --- |
| 问题数 | **21 处**（密度 9.63/100 词） | **0 处** |
| 语言分 | 30 / 100 | **100 / 100** |
| 长度 | 218 词 | 141 词（**−35%**） |
| 数值保真 | — | 7 → 7，零漂移 |
| 引用保真 | — | 2 → 2，零漂移 |

诊断命中的典型问题（节选）：

```
L1 [冗余]     In order to                   → to
L1 [冗余]     due to the fact that          → because
L1 [名词化]   conducted an investigation of → investigate
L1 [中式表达] this paper mainly introduces  → presents
L1 [对冲]     may possibly / could potentially / it seems that
L1 [长句]     50 words                      → 拆成 2–3 句
```

### 校验器真的能拦住事故（负例实测）

`tests/fixtures/draft_tampered.md` 是故意做坏的润色稿：数字改一位、百分点写成百分比、引用吞掉、
"at a measurable cost" 改成 "with no cost"。它**比原稿更顺、更自信**，而四类事实全错：

```
$ python scripts/verify.py tests/fixtures/draft_bad.md tests/fixtures/draft_tampered.md
✗ 保真校验：F 级 6 项，W 级 3 项
  词数 218 → 136（62%）｜ 数值 7 → 7 ｜ 引用 2 → 0 ｜ 对冲 5→0
  [F] F1 数值 `0.81` 消失（原 1 次）
  [F] F1 数值 `12.6pct-pt` 消失（原 1 次）
  [F] F1 数值 `0.82` 是新增的（润色稿 1 次，原文 0 次）
  [F] F1 数值 `12.6%` 是新增的（润色稿 1 次，原文 0 次）
  [F] F2 引用 `[2]` 丢失
  [F] F2 引用 `[3]` 丢失
  [W] F4 否定词由 0 个增到 2 个，确认新增的否定不是新结论
  → 数值/引用/术语/断言有漂移，必须回改    （退出码 1）
```

注意「数值 7 → 7」：**总数没变，变的是哪几个数字**。只看计数会以为没问题——这正是需要逐项差异的原因。

同类负例（已锁进测试）：`does not require` → `requires` → F4；`SNAP` → `the system` → F3；
对冲减少同时强断言增加 → F6；术语表里的标准译名被换成变体 → F8。

## 三、改了什么、为什么改（可审）

只交一份改后的稿子，作者只能拿它跟自己记忆比对，改得越多越查不出问题。所以第 4 步产出
`diff_report.py` 的逐句对照表：

```bash
python scripts/diff_report.py draft.md draft_polished.md --out report.md
```

| # | 原文 | 润色后 | 改动类型 | 理由 | 保真 |
| --- | --- | --- | --- | --- | --- |
| 2 | It is worth noting that a large number of … | Academic PDFs break reading order: … | 删冗余 | due to the fact that→because；It is worth noting→（删） | ✓ |
| 4 | The score of section boundary F1 is improved from 0.63 … | On 1,204 papers from 3 publishers, SNAP raises … | 结构/语法改写 | 未命中规则，属句式与语法层面的调整 | ↔ 1204 跨句移动 |
| 6 | … which could potentially reduce … | The traceability check reduces … | 并对冲 | may possibly→may/might；could potentially→could/may | ✓ |

- **改动类型**复用诊断规则库，命中的类别就是理由，不是事后编的。
- **保真列**对每一对句子单独跑校验；数字跨句移动会标 `↔`（整篇校验通过时不算事故），
  整篇失败才标 `✗`。整句删掉且原句含数字/引用时，会提示"确认已在他处复述"。

## 四、别人能否受益

| 场景 | 用法 |
| --- | --- |
| 投稿前自查 | `analyze.py` 扫一遍，先清掉"显著提升""众所周知"这类无证据表述 |
| 非母语作者 | 诊断给的是**可解释的修改理由**，不是黑箱重写，能当学习材料 |
| 导师/合作者审稿 | `diff_report.py` 的对照表可以直接发过去，逐条确认 |
| 审稿回复 / 反驳信 | 保真校验最关键：回应审稿意见时最不能动的就是数字 |
| 期刊/编辑部格式审查 | `verify.py` 可进流水线，卡"润色后数字漂移" |
| 任何 LLM 改写文本的场景 | F1/F2/F4 检查与方法无关，可单独复用 |

## 五、如何验证

```bash
cd skills/paper-polish

python scripts/analyze.py     tests/fixtures/draft_bad.md tests/fixtures/draft_polished.md  # 21 → 0
python scripts/verify.py      tests/fixtures/draft_bad.md tests/fixtures/draft_polished.md  # 通过，退出码 0
python scripts/verify.py      tests/fixtures/draft_bad.md tests/fixtures/draft_tampered.md  # 失败，退出码 1
python scripts/diff_report.py tests/fixtures/draft_bad.md tests/fixtures/draft_polished.md  # 逐句对照表
python -m unittest discover -s tests -v                                                     # 35 项断言
```

无网络依赖、无第三方包（纯标准库，Python 3.9+）。

### 平台评测入口：`/input` → `/app/output/result.json`

```bash
python scripts/run_case.py --input /input --out /app/output --work /app/work
```

`result.json` 字段字典：

| 字段 | 类型 | 谁填 | 含义 |
| --- | --- | --- | --- |
| `case_id` | str | 脚本 | 从 `/input/case.json` 原样复制 |
| `status` | str | 脚本 | `ok` / `partial` / `failed`（保真不过即 `partial`） |
| `polished_text` | str | 脚本 | 润色全文；数值、引用、对冲词零漂移 |
| `change_records` | list | 脚本 | `[{no, type, before, after, reason, fidelity}]` 逐句可审 |
| `pending_advice` | list | 脚本 | 只给了改写指令、判不出替换词的条目，交模型处理 |
| `terminology` | list | 脚本 | 缩写、中英对照、**同义漂移**（同一概念多种写法） |
| `fidelity` | dict | 脚本 | 保真校验：F/W 级条数、数值与引用计数、词数比 |
| `issues_before` | dict | 脚本 | 诊断分与问题数（改前/改后） |
| `uncertainty` | list | 脚本 | 保真失败原因、无可用规则、契约字段缺料 |
| `field_provenance` | dict | 脚本 | `script_filled` / `needs_model` |
| `<output_contract 的键>` | 任意 | 脚本 | 键名原样照抄，按别名表映射，映射不上如实记 `needs_model` |

## 六、局限

- 规则库是**规则型**的：覆盖「冗余 / 名词化 / 对冲 / 模糊量化 / 套话 / 长句 / 被动」这些可枚举的毛病；
  搭配不当、逻辑跳跃这类需要理解的判断抓不到，得靠人读。
- `verify.py` 只保证**可机械校验**的保真，不承诺语义等价——是否走样仍需人读一遍。
- 中文术语统一只能靠 `--glossary` 喂术语表（`assets/glossary_zh.csv` 是示例），脚本不猜同义词。
- 被动语态、长句阈值是启发式，`is shown in Fig. 3` 这类合理被动也会提示（提示 ≠ 错误）。
- 整段重写时句子对齐会退化成"多删多增"，报告会如实标出来而不假装看懂改写。
- 评测基于构造样本，**不构成**对真实投稿文本的泛化性能声明。

## 七、目录

```
paper-polish/
├── SKILL.md                 使用说明 + 改写协议 + 保真检查清单（给模型）
├── README.md                本文件：提交说明
├── assets/
│   └── glossary_zh.csv      术语表示例（--glossary 用）
├── scripts/
│   ├── run_case.py          平台入口：/input → /app/output/result.json（约 300 行）
│   ├── auto_draft.py        规则库初稿：字面替换 + 安全删除 + 建议清单
│   ├── analyze.py           八类问题诊断 + 语言分（约 290 行）
│   ├── verify.py            八维保真校验（约 260 行）
│   └── diff_report.py       逐句对照 + 修改理由表（约 240 行）
└── tests/
    ├── test_polish.py       35 项断言
    └── fixtures/            draft_bad · draft_polished · draft_tampered
```
