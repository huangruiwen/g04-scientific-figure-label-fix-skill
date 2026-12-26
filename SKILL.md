---
name: scientific-figure-label-fix-and-bilingual-layout
description: 科研图片文字修正与中英双语排版。按给定正确文本/中英对照表，对原图中的目标标签做局部擦除与精确重绘，修正错字、科学符号与单位，安排换行、字号和双语位置，同时逐像素保留所有非目标图形、颜色与指示关系。适用于 image label correction、bilingual figure relabeling、scientific plot text editing 等任务。
---

# 科研绘图｜文字修正与中英双语排版 Skill

## 核心原则（不可违反）

1. **给定文本即唯一真值**：`task.md` / `terms.json` / `capability_scope.json` 给出的替换文字、中英对照、语言版本必须逐字符照搬。不得自行翻译术语、不得自行改写或润色、不得删掉任何科学限定语（如 `at 298 K`、`under N2`、`± SD`、`p < 0.05`）。
2. **语言版本严格匹配**：要求英文就只输出英文（专有名词、单位、符号按给定），要求中文就只输出中文，要求双语就按给定对照完整呈现两行/两栏。不得因为提示词是中文而把要求保持英文的图改成中文。
3. **只改目标文字区域**：除目标标签的字形及其紧邻抗锯齿边缘外，原图的线条、箭头、色块、边框、图例、坐标轴、色标、其他标签必须保持原样。这是主要评分维度之一，因此**首选确定性局部重绘（Pillow/NumPy），不要用整图重绘的生图模型**；只有局部背景复杂到无法修复时，才可用图像编辑模型辅助修复背景，且仍须自行用字体重绘文字并做像素差异校验。
4. **交付真实产物**：必须实际生成 `/app/output/figure.png`、`/app/output/labels_check.json` 和 `/app/output/result.json`，不能只给建议或文字说明。

## 运行环境准备

输入在 `/input`，工作目录 `/app/work`，输出目录 `/app/output`，本 Skill 挂载在 `/skills/weekly-skill`（本地测试时替换为 Skill 根目录）。

先执行依赖检查（脚本只需 Pillow + NumPy）：

```bash
python -c "import PIL, numpy; print('deps ok')" || pip install --quiet pillow numpy
```

若中文/英文标签渲染为方框或缺字，检查 `/input/font_rules.json` 指定的字体；脚本会依次尝试规则字体、系统 Noto Sans CJK / 文泉驿 / 微软雅黑 / 黑体 / DejaVu 等字体。

## 标准工作流

### 第 1 步：审计输入，建立「文字契约表」

```bash
python /skills/weekly-skill/tools/inspect_input.py --input-dir /input --work-dir /app/work
```

逐字阅读该命令打印的 `task.md`、`case.json`、`capability_scope.json`、`font_rules.json`（如有 `terms.json` 必须全部读完），建立下表并在心里逐项核对：

| 目标标签 ID | 对应对象/位置描述 | 原文字 | 必须替换成的准确文字 | 语言版本 | 字体/字号/颜色/对齐要求 |

同时确认 `output_contract` 规定的全部输出字段与 `case_id`。`sha256` 校验若显示 MISMATCH 需重新检查读取路径。

### 第 2 步：定位目标文字框，编写 `/app/work/plan.json`

打开 `/app/work/grid_preview.png`（带 100 px 坐标网格）和 `/input/original.png` 原图，逐个目标标签确定：

- `box`：紧包**旧文字字形**的矩形 `[x0, y0, x1, y1]`（尽量贴合，不要把边框、箭头包进去）。
- `safe_box`：新文字允许占据的矩形，只能向**已确认为空白的背景**扩展；不得压到线条、箭头、边框、图例或其他标签。
- `preserve`：不允许任何像素变化的保护矩形列表（箭头、连线、边框、色标、其他标签）。脚本会硬性保证这些区域与原图逐像素一致。
- `expected_text`：第 1 步确认的准确文字（一个字符都不能差）。
- 双语案例：主语言写 `expected_text`，另一语言写 `secondary_text`（上下两行堆叠），字号比例默认 0.88，可用 `secondary_size_ratio` 调整。
- `font_size` / `min_font_size` / `color` / `bold` / `align` / `valign` / `line_spacing`：优先取自 `font_rules.json`；规则未给时按原图同类标签的视觉风格估计，并在 `min_font_size` 保留可读下限（通常 >= 11 px）。
- `anchor` 默认 `"box_center"`：新文字以**旧标签框中心**为锚点定位（限制在 `safe_box` 内），因此箭头指向与相对位置不会被打乱；若面板需要整体左对齐/居中于面板，可显式设 `"anchor": "left" | "right" | "safe_center"`。

`plan.json` 格式：

```json
{
  "case_id": "G04-R01",
  "language_version": "en",
  "edits": [
    {
      "id": "label_1",
      "expected_text": "Matrix metalloproteinases (MMPs)",
      "box": [120, 300, 260, 326],
      "safe_box": [95, 285, 330, 345],
      "preserve": [[85, 270, 95, 360]],
      "font_size": 24,
      "min_font_size": 14,
      "color": "#000000",
      "align": "center",
      "valign": "center"
    }
  ]
}
```

选 `box` / `safe_box` 的具体方法与换行、双语、符号规则见 `references/layout_rules.md` 和 `references/symbol_units.md`。

### 第 3 步：执行局部擦除与精确重绘

```bash
python /skills/weekly-skill/tools/edit_labels.py \
  --input-dir /input --output-dir /app/output --plan /app/work/plan.json
```

脚本行为：
- 对 `box` 内像素自动判别背景：均匀纯色用 `fill_box`；渐变/纹理/邻近有图形时用 `mask_inpaint`（只擦字形及其抗锯齿边缘，按周围背景扩散修复），`preserve` 区域绝不擦除。
- 以 3 倍超采样 + Lanczos 缩放渲染文字，自动在「最大可读字号 → 合理换行 → 最少行数 → 不孤字成行」之间求解，保证**渲染出的所有行拼回后与 `expected_text` 完全一致**（差一个字符就报错）。
- 若某个 `safe_box` 放不下，脚本会报 `cannot fit text ...`；此时扩大 `safe_box` 到空白背景、增加 `max_lines` 或适当降低 `min_font_size` 后重跑，绝不允许删字来凑长度。
- 输出 `labels_check.json`，其中 `outside_target_changed_pixels` 必须为 `0`，`status` 必须为 `pass`。

### 第 4 步：视觉复核（必做）

用图像查看能力打开 `/app/output/figure.png`，与 `/input/original.png` 逐项比对：

1. 每个目标标签的文字、数字、单位、上下标、希腊字母、正负号、箭头符号是否与 `expected_text` **逐字符一致**；
2. 语言版本是否严格符合 `task.md`；长标签是否完整、无截断、无重叠、无遮挡图形或边框；字号与同类标签是否协调；
3. 非目标图形、颜色、箭头指向是否保持原样；
4. 如有任何问题，修改 `plan.json` 后重跑第 3 步，直到全部通过。

必要时可用 OCR 交叉核对（若环境有 tesseract），但 OCR 只作辅助，最终以逐字符核对为准。

### 第 5 步：生成结果元数据

```bash
python /skills/weekly-skill/tools/result_builder.py --input-dir /input --output-dir /app/output
```

它会从 `/input/case.json` 的 `output_contract` 自动生成 `/app/output/result.json`（含 `case_id` 与所有必填输出字段），并校验对应文件存在。提交前确认 `/app/output` 下至少有 `figure.png`、`labels_check.json`、`result.json`。

## 常见错误与兜底

见 `references/verification.md`。要点：宁可让文字换行或稍微缩小字号，也不删科学限定语；宁可只改指定语言版本，也不额外生成未要求的版本；每次修改后都要重新跑像素差异校验和视觉复核。
