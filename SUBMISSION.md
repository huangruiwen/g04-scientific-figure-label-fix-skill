# SUBMISSION.md｜科研绘图·文字修正与中英双语排版（G04）

## 好任务

**面向的任务类型**：科研图片中「给定正确文本的目标标签局部修正与中英双语排版」。

- **适用对象与场景**：论文中的机制图、流程图、技术路线图、RA 图、柱状/折线图等栅格图片；典型输入为 `/input/original.png`、`/input/task.md`、`/input/case.json`、`/input/capability_scope.json`、`/input/font_rules.json`，部分案例另有 `/input/terms.json` 已确认术语对照表。任务变化包括：错字修正、科学符号/单位补正或规范化、短标签换长标签、按确认词表转中文、制作中英双语标签、删除明确点名的阈值或限定语。
- **期望产出**：`/app/output/figure.png`（仅含要求语言版本的更新图）、`/app/output/labels_check.json`（逐标签文字核对与排版记录）、`/app/output/result.json`（满足案例 `output_contract`）。
- **明确不处理的情况**：不自行决定科学术语翻译（仅使用给定文本与 `terms.json`）；不擅自删减科学限定语以缩短文字；不把要求保持英文的图因提示词为中文而改成中文；不额外生成未要求的语言版本；不重绘或重排非目标图形、坐标轴、箭头、色标、图例。
- **为什么值得做**：科研图的文字错误与双语排版是最常见、也最容易被「整图重绘」破坏的痛点。借助确定性的局部擦除与字体重绘，可以在保证文字逐字符准确、语言版本合规的同时，逐像素保留非目标图形与指示关系，比生成式整图重绘更可靠、可复用。

## 好作品

**包结构与分工**（入口 `SKILL.md`，共 7 个文本文件，均为 UTF-8 纯文本，无凭证）：

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 有效 `name`/`description` frontmatter；给出不可违反的四条原则、依赖检查、5 步标准工作流与结果生成命令 |
| `tools/inspect_input.py` | 审计 `/input` 全部文件、校验 sha256、打印规则原文，并生成带 100 px 坐标网格的 `grid_preview.png` 供精确框选 |
| `tools/edit_labels.py` | 核心引擎：局部背景判别与字形擦除（`fill_box` / `mask_inpaint`）、3 倍超采样文字渲染、自动换行与字号求解、双语堆叠、锚点定位、保护区域还原与像素差异校验，输出 `figure.png` + `labels_check.json` |
| `tools/result_builder.py` | 从 `/input/case.json` 的 `output_contract` 自动生成 `result.json`，含 `case_id` 并校验必需文件存在 |
| `references/layout_rules.md` | `box`/`safe_box`/`preserve` 选法、锚点策略、字号与换行决策顺序、中英双语排版与长标题处理 |
| `references/symbol_units.md` | 科学符号、上下标、单位的逐字符核对表与易错点 |
| `references/verification.md` | 交付前清单、报错对照表、生图模型使用边界 |

**主要步骤与判断规则**：
1. 审计输入并建立「文字契约表」，以 `task.md` / `terms.json` 为唯一真值；
2. 借助坐标网格为每个目标标签填写 `plan.json`：`box`（紧包旧字形）、`safe_box`（仅空白背景）、`preserve`（箭头/连线/边框/其他标签）、`expected_text`、`secondary_text`（双语时）、字号/颜色/对齐；
3. 擦除策略按背景自动判别：纯色用 `fill_box`，渐变/纹理用字形掩码 + 扩散修复 `mask_inpaint`，`preserve` 区域绝不擦写；
4. 排版求解按「最大可读字号 → 语义断点换行 → 最少行数 → 不孤字成行」搜索，默认 `anchor: box_center` 以旧标签中心定位、保持指示关系，并断言渲染各行拼回后与 `expected_text` 完全一致；
5. 视觉复核后由 `result_builder.py` 生成 `result.json`，确保 `labels_check.json` 的 `status=pass` 且 `outside_target_changed_pixels=0`。

**复用到新案例**：只需替换 `/input` 与 `plan.json`（按新案例的错字、对照表、语言版本、标签位置重写 `edits` 数组），三个脚本与规则文档无需改动。

## 好效果

**实际做过的验证**（均为本地自备合成样例，未运行平台公开案例的原始图片——公开数据集仅提供 `case.json` 元数据，不含原图）：

1. 合成 1200×700 科研图，含白底错字 `MAPs`、浅蓝圆角框内短英文标签、渐变背景上的 `p < 0.05`，以及红线曲线、蓝色箭头、边框、`Control group` 等非目标元素；按 `font_rules.json` 与 `plan.json` 运行完整三步流程：
   - `MAPs → MMPs` 准确替换，字号 28，位置保持原标签中心；
   - 短标签改为中英双语「基质金属蛋白酶活性 / Matrix metalloproteinase activity」，字号 24/21，两行完整落入圆角框内、未触碰边框；
   - 渐变背景上 `p < 0.05 → p ≤ 0.01` 采用 `mask_inpaint`，无残影且背景渐变连续；
   - `labels_check.json` 三条 `exact_match=true`、`status=pass`、`outside_target_changed_pixels=0`；`result.json` 正确输出 `case_id` + `figure` + `labels_check`；放大目视复核红线、箭头、边框与 `Control group` 均未变化。
2. 长标签压力测试：将双语标签加长至「基质金属蛋白酶活性测定与调控机制 / Matrix metalloproteinase activity assay and regulatory mechanism」并收窄 `safe_box`，脚本自动降到字号 17/15 并在英文语义断点换行，全部字符保留、`exact_match=true`、`collision_free=true`。

**已知限制与可能失败的情况**：
- 运行依赖 Pillow 与 NumPy；若运行镜像缺失 CJK 字体，中文会退化为方框，需 `font_rules.json` 或 `plan.json` 指定可用 CJK 字体绝对路径（脚本支持常见路径与目录扫描）。
- 标签框选依赖 Agent 的坐标判断；若 `box` 过松导致包进线条，或 `safe_box` 侵入图形，需要按 `references/verification.md` 调整后重跑。
- 极复杂纹理背景或半透明重叠文字下，扩散修复可能留下轻微痕迹；此时需人工微调 `erase_mode` / `background_color` 或 `preserve`。
- 未使用生成式整图重绘，因此不适用于「重排整张图版式」类需求；这是为保证非目标图形不变而有意设定的边界。
