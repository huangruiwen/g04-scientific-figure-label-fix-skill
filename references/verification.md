# 验证清单与失败处理

## 交付前必查清单

- [ ] `/app/output/figure.png` 存在且尺寸与 `/input/original.png` 相同
- [ ] `/app/output/labels_check.json` 存在，`status == "pass"`，`all_labels_exact == true`，`outside_target_changed_pixels == 0`
- [ ] `/app/output/result.json` 存在，包含 `case_id` 及 `output_contract` 中全部必填字段，且指向的文件真实存在
- [ ] 每个目标标签的文字与 `task.md` 逐字符一致（含上下标、单位、符号、标点）
- [ ] 语言版本与 `task.md` 一致，未生成未要求的语言版本
- [ ] 没有重叠、截断、遮挡关键图形，字号与同类标签协调
- [ ] 非目标图形、颜色、箭头指向与原图一致

## 脚本报错与处理

| 报错/现象 | 原因 | 处理 |
|---|---|---|
| `cannot fit text ... into safe_box` | 新文字比可用空白区大 | 扩大 `safe_box` 至空白区；增加 `max_lines`；适度降低 `min_font_size`；禁止删字 |
| `placed text collides with a protected region` | 排版与 `preserve` 冲突 | 调整 `align` / `valign`，缩小字号，或重新划分 `safe_box` |
| `changed_outside_target > 0` | 擦除框或保护框坐标不准 | 收紧 `box`、`safe_box`，把受影响的线条加入 `preserve` 后重跑 |
| 旧文字有残影 | 背景不均匀或字形色差阈值偏小 | 显式设 `"erase_mode": "mask_inpaint"`，或略收紧 `box` 后重跑 |
| 擦除时误伤背景/线条 | `box` 过大或 `mask_inpaint` 阈值偏大 | 收紧 `box`、把线条加入 `preserve`，或显式设 `"erase_mode": "fill_box"`（仅限纯色背景） |
| 中文显示为方框 | 字体不支持 CJK | 在 `font_rules.json` 或 edit 的 `font` 中指定 CJK 字体绝对路径（Noto Sans CJK / 文泉驿 / msyh / simhei） |
| 上下标/希腊字母缺字 | 字体缺字形 | 换用 DejaVu Sans / Noto Sans，或将上下标拆成独立 edit 定位 |

## 关于生图模型的使用边界

本任务评分同时要求「文字逐字符准确」与「非目标图形逐像素不变」。整图重绘或生成式局部重绘通常会产生错字、改变线条走向和颜色，因此：

- 默认只用本 Skill 的确定性脚本完成擦除与重绘；
- 仅当原图背景纹理复杂到扩散修复失败时，才考虑用图像编辑模型**只修复背景**，且随后必须用本脚本以字体重绘文字，并做 `outside_target_changed_pixels == 0` 校验；
- 不得为了让文字放下而让模型重排整张图的版面。
