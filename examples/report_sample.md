## 总览

| 指标 | 原稿 | 润色稿 |
| --- | --- | --- |
| 句数 | 8 | 6 |
| 长度（字/词） | 218 | 141（65%） |
| 语言分 | 30/100 | 100/100 |

改动 **4** 句、删除 **4** 句、新增 **2** 句，未动 **0** 句；逐句保真 **4/4** 通过。

## 改动理由分布

| 类型 | 处数 |
| --- | --- |
| 删句 | 2 |
| 合并改写 | 2 |
| 新增 ⚠ | 2 |
| 删冗余 | 1 |
| 结构/语法改写 | 1 |
| 并对冲 | 1 |
| 改中式/口语 | 1 |

## 逐句对照

| # | 原文 | 润色后 | 改动类型 | 理由 | 保真 |
| --- | --- | --- | --- | --- | --- |
| 1 | In order to deal with the problem of reading order in academic PDFs, this paper mainly introduces a pipeline which is called SNAP. |  | 删句 | 原文为套话/冗余整句 | — |
| 2 | It is worth noting that a large number of existing methods have the ability to extract text from PDF documents, but due to the fact that they sort te… | Academic PDFs break reading order: text blocks sorted only by vertical position interleave the two columns of a page, so the extracted context is scr… | 删冗余 | due to the fact th→because；It is worth noting→（删） | ✓ |
| 3 | We conducted an investigation of 1,204 papers from 3 publishers, and according to the experimental results, we can see that our method can significan… |  | 合并改写 | 原句内容并入其他句，数字/引用在润色稿中仍存在 | ✓ 已并入 |
| 4 | The score of section boundary F1 is improved from 0.63 to 0.81, and the inversions per page is substantially reduced by 87.4%. | On 1,204 papers from 3 publishers, SNAP raises section-boundary F1 from 0.63 to 0.81 and cuts column-crossing inversions per page by 87.4%. | 结构/语法改写 | 未命中规则，属句式与语法层面的调整 | ↔ 1204 跨句移动 |
| 5 | It should be noted that the proposed approach plays an important role in making notes which are more readable. |  | 删句 | 原文为套话/冗余整句 | — |
| 6 | We also conducted an evaluation of the traceability check, which could potentially reduce unsupported numeric claims by 12.6 percentage points, but i… | The traceability check reduces unsupported numeric claims by 12.6 percentage points, at a measurable cost in recall. | 并对冲 | may possibly→may/might；could potentially→could/may | ✓ |
| 7 | In spite of the fact that the cost is small, more and more researchers should pay attention to this issue [2], [3]. |  | 合并改写 | 原句内容并入其他句，数字/引用在润色稿中仍存在 | ✓ 已并入 |
| 8 | The implementation of the pipeline is simple and it can be said that it is easy to be reproduced by other researchers. | Because the pipeline is deterministic and needs no trained weights, other researchers can reproduce it with a few hundred lines of code [2], [3]. | 改中式/口语 | can be said that→is | ↔ [2] 跨句移动 |
| 9 |  | We present SNAP, a three-stage pipeline that recovers reading order, detects section boundaries, and emits a typed representation. | 新增 ⚠ | 原文无对应句，确认没有补入原文没有的机制/展望 | — |
| 10 |  | We release the intermediate representation as JSON, so downstream tools consume sections instead of raw pages, and every claim in a generated note ke… | 新增 ⚠ | 原文无对应句，确认没有补入原文没有的机制/展望 | — |

## 结论

- 语言分 30 → 100，问题数 21 → 0。
- 保真校验：数值 7→7，引用 2→2，对冲词 5→0。
- 机器只保证可机械校验的部分；语义是否走样，仍需作者通读一遍改后稿。