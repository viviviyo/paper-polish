# paper-polish · 学术语言润色（带保真校验）

> 玻尔高校挑战赛 · 郑大分站赛（第一期）赛题 06 参赛作品
> 润色稿改得再好，只要改掉了一个数字或一句对冲词，就是学术事故。本作品让"没改事实"变成可执行的检查。

---

## 一、解决了什么问题

学术润色的真实风险不在文笔，在于**改动的副作用无人发现**：

| 副作用 | 后果 |
| --- | --- |
| `87.4%` 被写成 `roughly 90%` | 数字失真，审稿人一查就挂 |
| `may reduce` 被改成 `reduces` | 结论强度被偷偷放大 |
| `[12]` 引用在重写句子时被吞 | 学术不端嫌疑 |
| 删掉 `on this dataset` | 「有条件成立」变成「普遍成立」 |

而现有做法（把段落丢给模型说"帮我润色"）有两个结构性缺陷：**改了什么说不清**（没有 diff 依据）、**改坏了看不出**（没有校验）。本作品把润色拆成三步，前后两步都是确定性代码：

```
诊断（可枚举、定位到行）  →  改写（模型，只动被诊断的位置）  →  保真校验（数字/引用/术语/否定/长度）
```

## 二、带来多大改善（可复现）

样本 `tests/fixtures/draft_bad.md`：一段 209 词、塞满中式表达与冗余的论文摘要。

```
$ python scripts/analyze.py tests/fixtures/draft_bad.md tests/fixtures/draft_polished.md
```

| 指标 | 改前 | 改后 |
| --- | --- | --- |
| 问题数 | **20 处**（密度 9.57/100 词） | **0 处** |
| 语言分 | 31 / 100 | **100 / 100** |
| 词数 | 229 | 152（**−34%**） |
| 数值保真 | — | 9 → 9，**零漂移** |
| 引用保真 | — | 2 → 2，零漂移 |

诊断命中的典型问题（节选）：

```
L1 [冗余]     In order to                  → to
L1 [冗余]     due to the fact that         → because
L1 [冗余]     it is worth noting that      → （删）
L1 [名词化]   conducted an investigation of → investigate
L1 [名词化]   the utilization of           → using
L1 [中式表达] this paper mainly introduces → presents
L1 [中式表达] according to ... we can see  → 改为 The results show that…
L1 [对冲]     may possibly / could potentially / it seems that
L1 [长句]     50 words                     → 拆成 2–3 句
```

### 校验器真的能拦住事故（负例实测）

把润色稿里的 `87.4%` 改成 `97.4%`、`1,204` 改成 `2,000`，其他不动：

```
$ python scripts/verify.py draft_bad.md tampered.md
✗ 保真校验：F 级 5 项
  [F] F1 数值 `1204` 消失（原 1 次）
  [F] F1 数值 `87.4%` 消失（原 1 次）
  [F] F1 数值 `2000` 是新增的
  [F] F1 数值 `97.4%` 是新增的
→ 数值/引用/术语有漂移，必须回改    （退出码 1）
```

同类负例（已锁进测试）：删掉一个引用 `[3]` → F2；把 `does not require` 改成 `requires` → F4；把 `SNAP` 改成 `the system` → F3；长度暴涨 15% 以上 → F5。

## 三、别人能否受益

| 场景 | 用法 |
| --- | --- |
| 投稿前自查 | `analyze.py` 扫一遍，先把"显著提升""众所周知"这类无证据表述清掉 |
| 非母语作者 | 诊断给出的是**可解释的修改理由**，不是黑箱重写，能当学习材料 |
| 审稿回复 / 反驳信 | 保真校验特别重要：回应审稿意见时最不能动的就是数字 |
| 期刊/编辑部的格式审查 | `verify.py` 可直接进流水线，卡"润色后数字漂移" |
| 任何 LLM 改写文本的场景 | F1/F4（数字、否定）检查与方法无关，可单独复用 |

## 四、输入输出

**输入**：`.md` / `.txt` 段落文本（从 Word/PDF 粘出即可）。

**输出**：
- 诊断报告：行号 + 命中片段 + 类别 + 修改建议 + 语言分，支持 `--json`
- 保真报告：数值/引用/术语/否定/长度五维，`passed` 布尔 + F/W 分级，支持 `--json`
- 改写稿：由模型按 SKILL.md 的改写协议写入新文件（不覆盖原件）

## 五、如何验证

```bash
cd skills/paper-polish

python scripts/analyze.py tests/fixtures/draft_bad.md tests/fixtures/draft_polished.md  # 20 → 0
python scripts/verify.py  tests/fixtures/draft_bad.md tests/fixtures/draft_polished.md  # 通过，退出码 0
python -m unittest discover -s tests -v                                                # 19 项断言
```

无网络依赖，无第三方包（纯标准库）。

## 六、局限

- 规则库以**英文 + 中式英语**为主；中文稿只能抓名词化、长句、重复、模糊量化，抓不到中文特有问题（如搭配不当）。
- `verify.py` 只保证**可机械校验**的保真，不承诺语义等价——是否走样仍需人读一遍。
- 被动语态、长句阈值是启发式，`is shown in Fig. 3` 这类合理被动也会提示（提示 ≠ 错误）。
- 术语保真依赖大小写，全小写术语（`transformer`）不检查。
- 评测基于单一构造样本，**不构成**对真实投稿文本的泛化性能声明。

## 七、目录

```
paper-polish/
├── SKILL.md                 使用说明 + 改写协议（给模型）
├── README.md                本文件：提交说明
├── scripts/
│   ├── analyze.py           八类问题诊断 + 语言分（约 250 行）
│   └── verify.py            五维保真校验（约 160 行）
└── tests/
    ├── test_polish.py       19 项断言
    └── fixtures/            draft_bad.md · draft_polished.md
```
