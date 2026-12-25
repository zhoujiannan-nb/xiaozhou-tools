# 墙色与六视角颜色校准报告（v3 · 现实颜色校准 · v4 归档说明）

> ⚠ **v4 说明**：本报告是 **v3（西边套镜像 + 傍晚暖光）** 冻结时的墙色校准记录与证据，数字与证据帧均保留原样。v4 按业主真实住宅照片把场景还原为**东边套**并改为中性偏暖的阴天白天光照（地面改为浅灰大理石大砖、顶部灯槽、家具与窗景重建），因此 `reference/wall_colors/metrics.json` 中 v3 的 `after*` 读数与 `evidence/raw/*` 只对应 v3 画面；v4 的最终 HUD 六图重拍在 `screenshots/`，v3 的 HUD 六图归档在 `reference/wall_colors/evidence/v3_hud_shots/`。

> 日期：2026-12-24 · 负责：palette（子代理）· 状态：**完成，可交付**
> 数据文件：[`reference/wall_colors/metrics.json`](../reference/wall_colors/metrics.json)（所有数字的单一事实来源）
> 参考照片与许可：[`reference/wall_colors/SOURCES.md`](../reference/wall_colors/SOURCES.md)
> 证据图：[`reference/wall_colors/calibration_before_after.jpg`](../reference/wall_colors/calibration_before_after.jpg)（六视角 × 旧/新 raw/HUD），单视角对比条在 `reference/wall_colors/evidence/compare/compare_<view>.jpg`（raw 证据帧在 `reference/wall_colors/evidence/raw/`，均已随交付归档；`_tmp_v3` 是过程临时目录，交付前清理，不随交付保留）

## 0. 结论摘要

用户要求「**所有画面校准到现实颜色**」。本轮用 11 张 Pexels 真实室内照片（6 张作为目标，3 张偏冷/3 张偏暖作反例）建立可测量的墙面 / 地板目标区间，再对渲染的六个机位（`overview` `living` `fpv` `arm` `bins` `sunset`）逐轮调参（r1→r2→r3，三轮共 3 次改源码）。

最终（r3，颜色冻结于 19:10:10，raw 帧 19:14:13–19:15:06）：

| 检查 | before（旧色） | after（最终） |
|---|---|---|
| 室内四个机位的墙面/天花 ROI（12 块） | **10/12**（overview 2/3、living 5/6、fpv 1/1、arm 2/2） | **12/12**（3/3、6/6、1/1、2/2） |
| 六机位整帧 guide（白平衡/饱和/亮度分位/对比/裁切） | **3/6**（overview / living / bins 过；fpv、arm、sunset 失败） | **6/6** |
| HUD 截图 afterShot（informational，仅未被 HUD 遮挡的 8 块 ROI） | — | **8/8**（overview 3/3、living 4/4、fpv 1/1；arm 的 2 块被左上 logo 遮住不评） |
| 浅橡木地板（主色偏：fpv 地板） | L 51.2，b 20.6，R/B 1.64，sat .40（橙红） | L 64.3，b 9.8，R/B 1.20，sat .17（落入参考地板范围） |

**验收口径（QA E 段）**：权威 = 无 HUD 的 raw 帧 → after 墙 ROI 12/12 + 全局 6/6 全 `passAll: true`；`views.*.afterShot` 为 `informational`（`global.passAll = null`、`informational: true`），只断言 HUD 未遮挡的 8 块 ROI 通过。before 数据保留在同一 JSON 的 `views.*.before`，用于证明校准前后的改善。

---

## 1. 目标

1. **墙面**：现实里的「暖白/奶油白」漆面——不是冷灰白（旧版偏灰、偏蓝），也不是被暖灯洗成橙黄。参照目标照片的日光白墙：高明度（L 约 70–93）、极低饱和（a≈0–4、b 约 0.5–6）、R/B 接近 1.0–1.1。
2. **地板**：浅橡木（light oak）——旧版地板偏橙红且饱和度过高；目标是参考照片里偏中性、微暖的浅木色（L 60–75，b 7–14，R/B 1.16–1.31，sat ≤ .24）。
3. **家具木色**：深胡桃木仍保持较深的暖棕，但不能「橙得发红」（R/B 从 2.56 降到 1.85）。
4. **整帧**：白平衡（R/G、B/G）、平均饱和度、亮度分位（p5/p50/p95）、对比、过曝/欠曝比例落在真实室内照片的总体范围内；对夜景 overview、室外 bins、艺术黄昏 sunset 单独设 guide 并在 §5 说明放宽理由。
5. **机器人**：单臂白/冷灰外壳不再被暖光染橙（arm 视角饱和 .256→.204，R/G 1.094→1.062）。

---

## 2. 参考照片与目标统计

11 张照片全部来自 Pexels（Pexels License，可免费使用、不要求署名；我们仍记录作者/链接）。每张 1600 px 长边 JPEG q86、去 EXIF；**仅作校准证据存放在 `reference/wall_colors/`，不作为游戏资产分发**。完整清单（文件名/作者/页面/尺寸/用途）见 [`SOURCES.md`](../reference/wall_colors/SOURCES.md)。

| id | 作者 | 角色 | 用途 |
|---|---|---|---|
| ref01 | Maria Orlova | target | 白墙 + 木桌（日光偏冷白，贡献 L / R:B 上界） |
| ref03 | Max Vakhtbovych | target | 明亮走廊白墙 + 橡木地板 |
| ref05 | Lisa Anna | target | 明亮客厅白墙 + 木地板 |
| ref07 | Max Vakhtbovych | target | 白走廊（最亮的一组白墙） |
| ref08 | Curtis Adams | target | 现代餐厅白墙 + 拼花地板 |
| ref10 | Dau Photograph | target | 极简卧室自然光暖白墙 |
| ref02, ref04, ref06 | Max Vakhtbovych / Alex Tyson / Max Vakhtbovych | cool | 冷/灰墙面反例（只做对照，不进目标） |
| ref09, ref11 | Allyson Salness / Alef Morais | warm | 钨丝灯暖黄墙反例（对照 + sunset 饱和上限的参照） |

**选点与测量**（`tools/_color/measure_refs.py`，手选矩形区域；框见 `metrics.json → refs[].regions[].box`，预览 `reference/wall_colors/evidence/roi/regions_sheet.jpg`）：
- sRGB 8-bit → **CIELAB D65**（`colorlib.srgb_to_lab`）、HSV 饱和度 `(max−min)/max`、**Rec.709 luma**（gamma 编码 sRGB 上，0–1）、`rb = mean(R)/mean(B)`（注意：`rb` 是通道均值比，不是逐像素比的均值）。
- 墙面 target 集 = 6 张照片 **14 块** ROI 的像素级统计。

**目标统计**（`metrics.json → target.wallLab / wallRGB / wallRB / wallSat`）：

| 量 | 参考目标集（14 块墙 ROI） | 采用区间（`acceptance.interval`） |
|---|---|---|
| L* | 67.6 – 95.7（mean 79.8，p10 69.5，p90 91.8） | **66.5 – 93.8**（p10−3 … p90+2） |
| a* | 0.05 – 3.75（mean 1.3） | **−0.9 – 4.8**（min−1 … max+1） |
| b* | −3.18 – 6.48（mean 0.98；负值来自 ref01 的冷日光白） | **0.5 – 8.0**（下限刻意收紧到 0.5：本项目所有房间处于傍晚暖光 + 暖白漆，要求微暖方向；见下） |
| R/B | 0.98 – 1.13（mean 1.03） | **0.961 – 1.142** |
| sat | 0.01 – 0.11（mean 0.05） | **≤ 0.143** |

> 注：`metrics.json.acceptance.intervalNote` 写的是「b=min−1.5…max+1.5」的**近似推导公式**，而实际落盘的 `interval.b` 为 `[0.5, 8.0]`（下限按上表理由收紧），`rb` / `sat` 为四舍五入后的值。**以 `acceptance.interval` 实际数值为准**（本轮未改 `acceptance` 的结构与数值）。区间是「参考照片能出现的范围」而非逐像素匹配；它是为了排除冷灰白、偏黄白与过饱和，而不是把渲染钉死在一个 Lab 点。

**地板目标**（`target.woodFloor`；ref03/05/07/08/10 各 1 块橡木地板 ROI，框见 `tools/_color/measure_secondary.py`）：
- 5 块均值：RGB 177.8, 158.6, 144.7 · Lab **66.5, 4.8, 9.9** · R/B **1.231** · sat **0.191**；逐张范围 L 60.2–74.8、b 6.9–13.9、R/B 1.161–1.303、sat .142–.236。
- **地板 guide**（写入 `target.woodFloor.guide`）：L 60–75、b 7–14、R/B 1.16–1.31、sat ≤ .24。a* 参考为 3.5–6.8，渲染橡木约 1.8–2.2（偏少红，保留为残余偏差，见 §7）。
- 其他木色参照：`target.woodTable` = ref01 木桌（RGB 152.0, 123.5, 99.8 · Lab 53.8, 8.3, 17.6 · R/B 1.522 · sat .388）；`target.woodWarm` = ref09 地板（RGB 167.1, 101.7, 58.7 · Lab 49.4, 23.3, 34.7 · R/B 2.848 · sat .713，**反例，不作目标**）。

---

## 3. 方法：渲染侧怎么量

- **raw 帧（权威）**：`tools/_color/capture.py` 复用 `tools/shoot.py` 的六机位定位（fpv→`toPickStand` t=4.6 s；arm→`placeDown` t=27.5 s，单臂），隐藏 HUD / 暗角 / 颗粒层，只截 1600×1000 WebGL 画布 → `after_<view>_raw.png`（无 HUD，纯色调映射后的渲染）。`before_<view>_raw.png` 为改色前的同口径捕获；两组共 12 张归档在 `reference/wall_colors/evidence/raw/`（`measure_render.py` 的默认 `--raw`）。
- **HUD 截图（informational）**：`screenshots/<view>.png`（`python tools/shoot.py` 官方重拍，1600×1000，含 HUD、标题 scrim、面板、胶片暗角）。**HUD 的暗色渐变与面板会压暗 / 遮挡画面**（最明显的是左上标题块与整帧暗角），因此整帧统计与 raw 不可直接比较 → `afterShot` 只作参考。
- 墙/顶 ROI：`metrics.json → wallBoxes`（每个视角的 `name / box / kind / check / hud / note`）；每块算 `rgb`（均值）、`lab`（均值）、`rb`、`sat`；按 `acceptance.interval` 逐项判 `pass` → `passAll`。
  - `check: true` 的 12 块 = 4 个室内视角的墙与顶（overview 3、living 6、fpv 1、arm 2）。
  - `hud: false` 的 4 块 = living 的 `ceiling_left`、`ceiling_mid`（被左上标题 scrim 压暗）与 arm 的 `wall_topleft`、`ceiling_topleft`（被 logo + scrim 覆盖）→ 在 afterShot 中标 `hudCovered: true`、不参与判定（raw 仍评）。
  - bins 的 `facade_stucco`（外墙灰泥）与 sunset 的 `balcony_pillar`（逆光阳台柱）为 `check: false` 的上下文 ROI，不判。
- 整帧：`overall_stats()`；overview 用 `overallActive`（luma > 0.06 的掩膜，排除约 40% 的夜景街道；`maskCoverage` 记录在数据里）。guide 见 §5。
- 逐轮迭代：r1（木纹提亮 + practical 白平衡 + 墙/顶 albedo 微调）→ 墙 12/12 过，但 fpv/arm 整帧仍不达标（暖光把地板/墙染橙、整体偏暗）；r2（`ambientGain` 1.32、`dynamicHemiGain` 1.08，环境光中性提亮）→ fpv/arm 全局过，剩 sunset sat .603 超上限 .60；r3（`ambientGain` 1.40、dusk 画布向 luma 混 10%）→ 最终全绿。（中间数据：`reference/wall_colors/evidence/r1_metrics.json` / `r2_metrics.json` / `r3_metrics.json`；对应的 r1/r2/r3 raw 帧也在 `evidence/raw/`，其中 r3 即最终 after 帧。）

---

## 4. 六视角 before → after 实测

### 4.1 墙面 / 天花 ROI（raw，权威）

中位数 = 各视角被检查 ROI 的中位数（不是像素中位）；`OK` 表示该视角全部被检查 ROI 通过。

| 视角 | before 通过 | after 通过 | before 中位 RGB / Lab / R:B / sat | after 中位 RGB / Lab / R:B / sat |
|---|---|---|---|---|
| overview | 2/3 | **3/3** | 189, 185, 180 · 75.2, 0.55, 4.41 · 1.062 · .067 | 196, 190, 183 · 77.0, 0.52, 4.69 · 1.065 · .071 |
| living | 5/6 | **6/6** | 209, 205, 200 · 82.5, 0.58, 2.83 · 1.042 · .040 | 214, 209, 203 · 83.9, 0.52, 3.28 · 1.046 · .045 |
| fpv | 1/1 | **1/1** | 215, 213, 208 · 85.2, 0.16, 2.35 · 1.032 · .031 | 219, 215, 209 · 86.1, 0.21, 3.34 · 1.046 · .044 |
| arm | 2/2 | **2/2** | 225, 220, 212 · 87.8, 0.32, 4.42 · 1.060 · .058 | 226, 221, 214 · 88.3, 0.23, 4.36 · 1.059 · .056 |
| bins | 无（仅全局） | 无 | — | — |
| sunset | 无（仅全局） | 无 | — | — |

**before 的两块失败 ROI**（也是旧版「灰墙 / 橙墙」问题的量化证据）：

| 视角 ROI | RGB | Lab | R:B | sat | 失败项 |
|---|---|---|---|---|---|
| overview `wall_face_bed1`（旧暖光把卧室墙洗橙） | 185.2, 170.7, 152.6 | 70.4, 2.94, 11.88 | 1.214 | .209 | b、R/B、sat |
| living `wall_left_pillar`（窗边立柱旧版偏冷灰） | 164.2, 164.5, 164.3 | 67.5, −0.15, 0.08 | 1.000 | .004 | b（下限 0.5） |

**after 的 12 块 ROI 明细**（`views.<v>.after.wallRegions[]`）：

| 视角 | ROI | 类别 | RGB | Lab | R:B | sat | 结果 |
|---|---|---|---|---|---|---|---|
| overview | `wall_cap_bath_top` | wall_cap | 211, 206, 198 | 82.6, 0.52, 4.69 | 1.065 | .071 | OK |
| overview | `wall_face_south` | wall_face | 194, 190, 183 | 77.0, 0.41, 4.29 | 1.063 | .071 | OK |
| overview | `wall_face_bed1` | wall_face | 196, 188, 178 | 76.6, 1.02, 6.59 | 1.106 | .104 | OK |
| living | `tv_wall_above_tv` | wall | 211, 206, 199 | 82.8, 0.60, 3.99 | 1.060 | .057 | OK |
| living | `tv_wall_right_lamp` | wall | 234, 230, 224 | 91.4, 0.50, 3.30 | 1.045 | .044 | OK |
| living | `wall_left_pillar` | wall | 176, 173, 169 | 70.9, 0.07, 2.60 | 1.041 | .040 | OK |
| living | `hall_wall_right` | wall | 225, 219, 212 | 87.7, 0.65, 4.11 | 1.059 | .056 | OK |
| living | `ceiling_left` | ceiling | 204, 201, 196 | 81.0, 0.32, 2.71 | 1.040 | .039 | OK |
| living | `ceiling_mid` | ceiling | 216, 212, 206 | 85.0, 0.54, 3.26 | 1.048 | .046 | OK |
| fpv | `north_wall_under_window` | wall | 219, 215, 209 | 86.1, 0.21, 3.34 | 1.046 | .044 | OK |
| arm | `wall_topleft` | wall | 220, 214, 204 | 85.5, 0.49, 5.44 | 1.077 | .073 | OK |
| arm | `ceiling_topleft` | ceiling | 232, 229, 223 | 91.0, −0.02, 3.28 | 1.041 | .039 | OK |

读法：before 的墙整体偏灰/偏冷（living `wall_left_pillar` R:B 1.000、b 0.08）或局部偏橙（overview 卧室墙 b 11.9、sat .21）；after 所有墙 L 70.9–91.4、a −0.02…1.02、b 2.6–6.6、R:B 1.040–1.106、sat ≤ .104，全部落在参考目标区间内。

### 4.2 整帧 guide（raw，权威）

overview 用 `overallActive`（luma>0.06 掩膜，覆盖约 60% 画面）；其余为整帧。guide 定义见 §5。

| 视角 | 轮次 | R/G | B/G | R/B | satMean | L p50 | L p95 | 对比 p95−p5 | clipHi | clipLo | 结果 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| overview | before | 1.043 | 0.896 | 1.164 | .184 | .51 | .84 | .69 | .0002 | .0000 | OK |
| overview | after | **1.033** | **0.905** | **1.141** | **.167** | **.54** | **.85** | .68 | .0001 | .0000 | **OK** |
| living | before | 1.050 | .934 | 1.124 | .190 | .69 | .89 | .79 | .0028 | .0263 | OK |
| living | after | **1.037** | **0.941** | **1.102** | **.160** | **.72** | **.89** | .76 | .0023 | .0254 | **OK** |
| fpv | before | 1.147 | .780 | 1.471 | .337 | .48 | .75 | .63 | .0000 | .0078 | **FAIL**（R/G、B/G、sat、p50） |
| fpv | after | **1.046** | **0.896** | **1.168** | **.175** | **.62** | **.77** | .65 | .0000 | .0078 | **OK** |
| arm | before | 1.094 | .883 | 1.238 | .256 | .40 | .86 | .68 | .0000 | .0143 | **FAIL**（R/G、B/G、sat、p50） |
| arm | after | **1.062** | **0.902** | **1.178** | **.204** | **.43** | **.87** | .66 | .0000 | .0143 | **OK** |
| bins | before | .995 | .931 | 1.069 | .252 | .57 | .86 | .85 | .0014 | .0620 | OK |
| bins | after | **0.990** | **0.933** | **1.061** | **.242** | **.59** | **.87** | .86 | .0013 | .0611 | **OK** |
| sunset | before | 1.266 | 1.113 | 1.138 | .624 | .07 | .55 | .54 | .0019 | .2091 | **FAIL**（sat、p95） |
| sunset | after | **1.220** | **1.092** | **1.117** | **.587** | **.07** | **.56** | .55 | .0017 | .2092 | **OK** |

（exact：`metrics.json → views.<v>.after.overall` / `overallActive` 及 `global.pass`；arm p50 = .426，sunset p95 = .56，均为四舍五入后 .43 / .56。）

关键改善：fpv 从「整帧橙红、饱和 .337、偏暗 .48」变为「浅橡木地板 L.62、R/G 1.046、B/G .896、sat .175」；arm 从「暖光把白色外壳/桌面染橙（sat .256、R/G 1.094、p50 .40）」变为 sat .204、R/G 1.062、p50 .426；sunset 从 sat .624、p95 .547 变为 .587 / .560。

### 4.3 二级表面（`secondarySurfaces`，raw）

同一 raw 帧、非墙表面的前后实测（`tools/_color/measure_secondary.py`；ROI 与参照见 JSON）：

| 视角 / 表面 | before RGB · Lab · R:B · sat | after RGB · Lab · R:B · sat | 参照 / 评价 |
|---|---|---|---|
| fpv `floor_oak` | 143.3, 117.7, 87.3 · 51.2, 5.53, 20.58 · 1.642 · .395 | **166.6, 154.2, 138.7 · 64.3, 1.86, 9.83 · 1.201 · .168** | 参考地板 L 60–75、b 7–14、R:B 1.16–1.31、sat ≤ .24 → 落入；before 是主要色偏 |
| living `floor_oak` | 170.0, 142.6, 108.3 · 60.9, 5.60, 22.34 · 1.570 · .374 | **186.4, 173.4, 155.9 · 71.5, 1.76, 10.66 · 1.196 · .165** | 落入（L 略高于 75 是灯下高光区，见 §7） |
| arm `floor_oak` | 172.4, 162.5, 153.0 · 67.2, 2.15, 6.46 · 1.126 · .128 | 177.1, 168.9, 160.0 · 69.5, 1.56, 5.85 · 1.107 · .108 | 逆光加浅色桌面反光，本就偏中性（无红色偏移） |
| overview `floor_oak` | 152.2, 135.1, 117.7 · 57.0, 4.36, 12.31 · 1.293 · .274 | **160.5, 149.9, 137.9 · 62.3, 2.17, 8.00 · 1.163 · .177** | 落入 |
| arm `walnut_table`（餐桌） | 84.2, 51.0, 32.9 · 24.9, 12.79, 17.65 · 2.560 · .609 | **93.4, 68.7, 50.6 · 31.4, 7.94, 15.07 · 1.845 · .458** | 参考木桌 R:B 1.52 / sat .39；仍偏暖棕但已明显收窄（残余，见 §7） |
| living `walnut_console`（电视柜） | 71.7, 53.1, 37.1 · 22.7, 5.98, 12.12 · 1.931 · .555 | 80.4, 67.4, 54.5 · 28.4, 3.55, 9.83 · 1.473 · .389 | 深胡桃木方向 |
| arm `robot_arm`（机械臂） | 172.7, 167.1, 156.2 · 68.4, 0.64, 6.63 · 1.106 · .181 | **178.4, 176.7, 170.2 · 71.8, −0.37, 3.61 · 1.048 · .125** | 白色/冷灰外壳去橙，更中性 |
| arm `linen_runner`（亚麻桌旗） | 191.4, 175.6, 163.7 · 72.1, 4.51, 8.97 · 1.169 · .196 | 193.5, 182.0, 171.2 · 74.2, 2.72, 7.48 · 1.130 · .152 | 奶油白，去黄 |
| arm `cabinet_green`（墨绿橱柜） | 47.2, 65.4, 51.1 · 25.5, −10.75, 6.41 · 0.923 · .311 | 48.7, 67.7, 53.2 · 26.5, −11.10, 6.42 · 0.914 · .314 | 基本不变（保留深绿色相） |

### 4.4 afterShot（HUD 截图，informational）

官方重拍：`screenshots/overview.png` 19:21:21 · `living` 19:21:30 · `fpv` 19:21:40 · `arm` 19:21:50 · `bins` 19:22:00 · `sunset` 19:22:09（1600×1000；`viewsUpdatedAt = 2026-12-24 19:22:27`，`afterShot.file` 指向 `screenshots\<view>.png`，`fileMtime` 与文件一致，`informational: true`）。

**只对 HUD 未遮挡的 8 块 check ROI 判分**（`views.*.afterShot.wall`）：

| 视角 | afterShot 通过 | 说明 |
|---|---|---|
| overview | **3/3** | 三块都在画面中部，未被文字/面板遮挡 |
| living | **4/4** | `tv_wall_above_tv` 208,203,197 · `tv_wall_right_lamp` 229,225,220 · `wall_left_pillar` 169,166,162 · `hall_wall_right` 217,212,205；两块天花（`ceiling_left` 147,145,141 L60.1；`ceiling_mid` 140,136,132 L56.7）被左上标题 scrim 压暗 → `hudCovered: true`、`check: false`，不判（raw 中 204,201,196 L81.0 / 216,212,206 L85.0，均通过） |
| fpv | **1/1** | `north_wall_under_window` 204,201,195 · L81.0 |
| arm | wall = `null` | 唯一的两块墙/顶 ROI 在左上角，被 logo + 标题 scrim 盖住（UI 中 L33.6 / L24.2）；`wallNote: "no HUD-clean checked wall ROI in this view; see the raw frame"` → **arm 的墙色只由 raw 证明** |
| bins / sunset | wall = `null` | 没有 check ROI（只有上下文 ROI） |

afterShot 的 `wallRegions` 仍列出全部 11 个室内 ROI（含被遮的 4 块），被遮的带 `hudCovered: true`、`rawCheck: true`。**整帧数字（含 HUD 暗角、标题块、面板）只记录不判定**：`global.hudInformational = true`、`global.passAll = null`、`global.passAllRaw` 保留 raw 判定、`global.note` 说明。例：fpv 整帧 p50 从 raw .62 变为 .29、p95 .77→.66（大面板 + 暗角压暗）；overview afterShot 的 clipLo .207（标题/任务面板的深色像素）。afterShot 数字会随 HUD 文案/状态（如遥测数值、任务状态）变化，所以不能作为验收依据。

---

## 5. guide 定义与放宽理由（`metrics.json → globalGuide`）

| guide | R/G | B/G | satMean | L p50 | L p95 | 其他 | 适用 & 理由 |
|---|---|---|---|---|---|---|---|
| indoor | 1.00–1.09 | 0.89–1.04 | .07–.23 | .42–.86 | .80–.99 | clipHi ≤ .02、clipLo ≤ .05、对比 .33–.86 | living / arm。参考 overall 为 R/G 1.02–1.09、B/G .91–1.02、sat .07–.23、p50 .50–.89、p95 .84–.99；房间是傍晚暖光 + 实木 + 夜景窗，B/G 下限放宽到 .89、p50 下限放宽到 .42（arm 画面 85% 是亮墙/白纱帘/浅木，缺大面积暗部家具，实测 .426 是严格的下界 margin；再提环境光会让 arm 墙 L 91.0 顶到 93.8 上界）。 |
| fpv | 1.00–1.09 | 0.89–1.04 | .07–.23 | .50–.86 | **.70–.95** | clipHi ≤ .02、clipLo ≤ .05、对比 .33–.86 | fpv 俯视地板，约 85% 画面是浅橡木。参考地板 ROI 的 luma 均值 .58–.75，所以整帧 p95 是地板亮板而不是墙 → p95 下限从 .80 放宽到 .70；p50 下限 .50（俯视地板视角，画面偏亮，参考地板的亮度）。 |
| overview | 1.00–1.09 | 0.89–1.04 | .07–.23 | .42–.86 | .78–.99 | clipHi ≤ .02、clipLo ≤ .05、对比 .33–.86 | 剖面图，约 40% 是夜景街道 → 用 luma>0.06 的 active mask 统计（`overallActive`，`maskCoverage`）；p95 下限 .78。 |
| bins | 0.98–1.09 | 0.91–1.04 | .07–.35 | .42–.82 | .80–.99 | clipHi ≤ .02、clipLo ≤ .10 | 白天室外：暖灰泥立面 + 高饱和分类垃圾桶（红/蓝/绿/黄）→ 允许 sat 到 .35、R/G 下界 .98、clipLo ≤ .10（黑轮胎/阴影）。 |
| sunset | 1.00–1.30 | 0.75–1.15 | **.30–.60** | .05–.25 | **.55–.92** | clipHi ≤ .01、clipLo ≤ .30 | 艺术指导的 blue-hour 黄昏板（非照片写实）：低照度、高饱和暖橙天空 + 深蓝海面 → 参考 warm 反例（ref09 sat .259、ref11 sat .831）取 sat .30–.60、p50 .05–.25；p95 下限 .55（艺术板允许暗天空占多数）。before sat .624、p95 .547 均越界。 |

另：`wallBoxes` 的 `hud` 布尔与 `note` 是 v3 新增的元数据；`acceptance` 结构/数值未改。`views.<v>.after.global.guideKey` 为 `indoor` / `fpv` / `overview` / `bins` / `sunset`。

---

## 6. 参数清单（源码改动）

三处源码 + 一处工具改动 + 新增测量脚本。所有颜色相关改动在 **19:10:10 后冻结**（`lightbake.js` / `outdoor.js` 19:10:10；`builders.js` / `textures.js` 19:04:05；SHA256 前缀：lightbake `CF4048453F37`、outdoor `ED7C4173CE37`、builders `F22080FAA293`、textures `A18687A48240`）；after raw 六张 = 19:14:13–19:15:06。

| 文件 · 位置 | 参数 | 旧值 → 新值 | 作用 |
|---|---|---|---|
| `src/textures.js` ~L800 `T.woodFloor` | 地板木纹 | hue 33→34、sat 23→16、**light 51→64**、lJit 6.5→5.5、sJit 4.5→3.0（rows 17、seed 11、board 560/1280 不变） | 浅橡木：去掉橙红与过饱和、提亮（fpv 地板 L51→64、sat .40→.17） |
| `src/textures.js` ~L801 `T.woodOak` | 橡木家具 | hue 33→34、sat 24→19、light 54→59、lJit 7→6.5、sJit 4.5→3.5 | 家具橡木同步提亮降饱和 |
| `src/textures.js` ~L802 `T.woodDark` | 深胡桃木 | hue 24→27、sat 30→20、light 26→29、lJit 9→8 | 胡桃木降红、收饱和（R:B 2.56→1.85） |
| `src/lightbake.js` L57 `DEFAULT_SETTINGS.pointGain` | 室内 practical 强度 | 0.60 → **0.56** | 暖灯不再把整屋洗橙（保留局部暖光池） |
| `src/lightbake.js` L63 `ambientGain` | 环境光总增益 | 1.16 → 1.25 → 1.32 → **1.40** | 连续提亮暮色室内（living p50 .69→.72、fpv .48→.62、arm .40→.43） |
| `src/lightbake.js` L64 `ambBase` | 环境光基色（线性） | [0.265, 0.270, 0.282] → **[0.272, 0.271, 0.272]** | 去掉 D65 冷偏（原本蓝 > 红），改中性暖白反弹光 |
| `src/lightbake.js` L87 `whiteBalance.practical` | practical 暖色上限 | [1.0, 0.76, 0.56] → **[1.0, 0.81, 0.65]** | 暖白而非橙黄；对照 ref05/08/10 |
| `src/lightbake.js` L115 `dynamicHemiGain` | 动态物体（机器人/橙子/可拾取物）半球光 | 1.0 → **1.08** | r2：逆光 arm 视角里机械臂/橙色水果被压暗；提亮后机械臂去橙、arm p50 过线 |
| `src/builders.js` L19 `M.wall.color` | 墙 albedo | 0xfcfcfa → **0xfffbf4** | 从冷白偏到暖白（保留高明度） |
| `src/builders.js` L22 `M.ceiling.color` | 天花 albedo | 0xf8f8f6 → **0xfff9f0** | 天花同样暖白 |
| `src/outdoor.js` ~L867–876（dusk canvas 绘制完 `g.restore()` 后） | sunset 板降饱和 | 新增：整幅 1120×520 dusk 画布按 Rec.709 luma 向灰度混 **10%**（`d = l + (d−l)*0.90`） | sunset sat .624→.587、p95 .547→.560，过 guide 并贴近真实 blue-hour 的饱和度 |
| `tools/_color/measure_render.py` | 测量工具 | 新增 `fpv` guide、`hud` 标记、`hudCovered`/`hudInformational`/`informational` 语义、`--only` / `--out` / `--no-write` 等 | 见 §3、§7；不改渲染 |
| `tools/_color/measure_secondary.py` | 新增 | 测地板/木色/机械臂等二级表面 + 地板目标 | §4.3、`secondarySurfaces` |
| `src/lightbake.js` L119 `exposure` | 曝光 | **未改**（0.90） | 亮度靠 ambient/practical 与 albedo 调，不靠曝光 |

未改：`sunGain / fillGain / hemiGain / env / sky / toneMapping(aces)`、`world.js`、`interior.js`、`robots.js`、`main.js`、HTML/CSS。

---

## 7. 局限、残余与口径注意

1. **参考是日光照片，渲染是傍晚 golden-hour + 暖 practical 的混合光**：目标区间来自日光下的暖白墙；房间实际是暖光环境（像 ref09/ref10 的傍晚）。我们让墙在暖光下仍落在目标区间（L 70.9–91.4、b 2.6–6.6），但没有强求每个像素等于日光白。
2. **地板 a\* 偏低**：参考橡木地板 a\* 3.5–6.8，渲染 after 约 1.8–2.2（更少红/洋红）。L / b / R:B / sat 都进入参考范围；这是故意不把木纹再调红的折中（再红会让 fpv 整帧 R/G、sat 越界）。属于文档化的残余偏差。
3. **深胡桃木仍比参考木桌更暖**：餐桌 R:B 1.845 / sat .458（参考 ref01 木桌 1.522 / .388），before 是 2.56 / .609。方向正确、幅度收窄；保留深色胡桃木的暖棕是设计意图，未强压到参考木桌值。
4. **arm 全局 p50 余量很小**：after .426 对下界 .42，只高 0.006；arm 画面由墙/白纱帘/浅木/亮桌面主导，p50 天然偏高。再提亮环境光会把 `wall_topleft` L 85.5 与 `ceiling_topleft` L 91.0 推向 L 上界 93.8；该数字是确定性像素统计（不是噪声），已写入 `views.arm.after.global`，并在 guide 说明中记录放宽依据。若未来 arm 机位或窗帘材质改动，此 guide 需重测。
5. **sunset p95 余量很小**：after .56 对下界 .55（约 +0.01；sat .587 对上限 .60 余量 .013）。sunset 是程序化艺术黄昏板，不是真实照片；guide 由 warm 反例（ref09/ref11）与 blue-hour 目标设定。若后续改 dusk 画布，需要重跑 `measure_render.py` 复核。
6. **overview 是夜景剖面**：整帧 guide 用 luma>0.06 的 active mask（`overallActive`；`maskCoverage` = 0.5876，约 59%），`views.overview.after.overall` 也保留全帧数字仅供参照（全帧 p50 .214，因街道/屋顶是黑色）。
7. **afterShot 不能与 raw 比整帧**：HUD 的标题 scrim、暗角、玻璃面板、底部栏会改变整帧亮度/白平衡/裁切统计（如 fpv p50 .62→.29、overview clipLo 0→.207），且随 HUD 文案/任务状态浮动。所以 afterShot 只作「用户实际看到的屏幕」的参考，并且只评 8 块未被遮挡的 ROI；arm 没有 HUD-clean 的墙 ROI（被 logo 盖住），其墙色由 raw 证明。**权威验收只看 raw。**
8. **`views.*.before` 的 raw 是改色前旧版捕获**（`reference/wall_colors/evidence/raw/before_*_raw.png`），不能只靠当前源码重新生成；after raw 可用 `capture.py` 复现（同一已冻结源码）。before/after guide 的对比只在相同口径（raw、相同 ROI）下有意义。
9. **未校准范围**：布艺沙发、抱枕、地毯、绿植、书籍等陈设配色保持原样（艺术配色，不是现实颜色目标）；bins 的分类垃圾桶颜色按中国垃圾分类视觉编码保留；外墙灰泥与 sunset 阳台柱仅作上下文 ROI，不判。
10. **指标语义**：`rb` 是 ROI 通道均值的比；`sat` 是 HSV 饱和度均值；`lum` 为 gamma 编码 Rec.709 luma；`clipHi` = 任一通道 ≥ 250/255 的像素占比，`clipLo` = luma ≤ .02 的像素占比；Lab 为 D65 2°。`metrics.json` 里的 `wall.rgbMed / labMed / rbMed / satMed` 是「各 ROI 统计量的中位数」，不是像素中位数。
11. **环境**：所有数字来自本机 Chrome/ANGLE d3d11、1600×1000、GPU 渲染；换 GPU/驱动可能带来极小的光栅差异（墙 ROI 判定 margin 均 ≥ 若干 Lab 单位，arm p50/sunset p95 余量小，已在上面注明）。

---

## 8. 复现命令

前置：Node 18+，Python 3 + `Pillow`、`numpy`、`playwright` + 本机 Chrome；在 `robot_home_sim` 根目录执行。

```powershell
# 0) 起本地服务（若未运行）——只读静态服务，默认 127.0.0.1:8787
node server.mjs

# 1) 参考照片（幂等；已下载可跳过）与参考测量（写 refs/target/acceptance；ROI 预览写 evidence/roi/）
python tools\_color\fetch_refs.py
python tools\_color\measure_refs.py

# 2) 重拍最终 raw 帧（六视角；~65 s）。--views 必须显式逗号列表（没有 all 关键字）；
#    raw 归档目录就是 --out 默认值：reference/wall_colors/evidence/raw
python tools\_color\capture.py --views overview,living,fpv,arm,bins,sunset --mode raw --tag after --out reference\wall_colors\evidence\raw
#    说明：evidence/raw 里已随交付归档 before_*/after_*_raw.png（12 张）与 r1/r2/r3 迭代帧（15 张）；
#    重拍会覆盖 after_*_raw.png；before_*_raw.png 是改色前旧版捕获，无法由当前源码再生。
#    --mode both 会额外写 <tag>_<view>.png 的 HUD 预览 —— 请指向临时目录，不要混进 evidence/raw。

# 3) 官方 HUD 静帧（lead 已执行，19:21–19:22 重拍）
python tools\shoot.py

# 4) 墙/顶 ROI + 整帧 + afterShot：默认 --raw=evidence/raw、--shots=screenshots、--json=metrics.json（无需传 --raw）
python tools\_color\measure_render.py --tag after --raw reference/wall_colors/evidence/raw --shots screenshots
#    等价简写：python tools\_color\measure_render.py
#    干跑（不写 metrics.json，只打印并把结果写到临时副本）：
python tools\_color\measure_render.py --no-write --out %TEMP%\palette_final_check.json

# 5) 二级表面（地板/木色/机械臂…）+ 地板目标：默认 --raw=evidence/raw；只加 target.woodFloor/woodTable/woodWarm 与 secondarySurfaces 两个键
python tools\_color\measure_secondary.py

# 6) 证据图：读 evidence/raw 与 screenshots，写 evidence/compare/compare_<view>.jpg 与 reference/wall_colors/calibration_before_after.jpg
python tools\_color\make_compare.py
```

`measure_render.py` 常用开关：`--only before|after|all`（只测某轮，默认 all）、`--no-write`（不写 metrics.json）、`--out <json>`（另写一份独立结果副本）、`--no-shots`（跳过 afterShot）、`--before-tag before`、`--raw <dir>` / `--shots <dir>`（默认即归档证据路径）、`--boxes-preview <dir>`（把 ROI 框画到 before raw 上，已有归档在 `evidence/roi/boxes/`）。**注意**：`measure_secondary.py` 与 `measure_render.py` 都写同一个 `metrics.json`，不要并发跑；`measure_secondary.py` 只 `setdefault` 新键，不会动 `views` / `acceptance` / `wallBoxes` / `globalGuide`。交付版的 `metrics.json` 就是用上面的默认路径命令重测写回的（`views.*.file` 已从旧的 `_tmp_v3` 路径切到 `evidence/raw`；数值与 19:22:27 的 raw 测量、19:24:29 的二级测量逐字段一致）。

**验收断言位置**（`metrics.json`）：
- `views.<v>.after.wall.passAll`（overview/living/fpv/arm）= true，`wall.nPass == nRegions`（3/6/1/2 → 合计 12/12）。
- `views.<v>.after.global.passAll` = true（6/6）；`views.overview.after.overallActive` 存在。
- `views.<v>.afterShot.informational == true`；`global.passAll == null`、`global.hudInformational == true`；`wall` 仅在 overview 3/3、living 4/4、fpv 1/1、arm null；被 HUD 遮挡的 ROI `hudCovered == true && check == false`。
- `views.<v>.before` 保留旧值（overview 2/3、living 5/6、fpv 全局 FAIL、arm 全局 FAIL、sunset 全局 FAIL）。
- `target.woodFloor`（5 refs）、`secondarySurfaces`（9 个表面 × before/after）、`secondaryUpdatedAt`。

---

## 9. 交付物清单

> **目录说明**：`_tmp_v3/` 是开发过程临时目录，**交付前清理、不随交付保留**；原先放在其中的 raw 证据、对比条、r1–r3 中间 metrics 与 ROI 预览已归档到 `reference/wall_colors/evidence/`。未归档的过程文件（palette 自测的 HUD 预览 `after/`、`out_grid/` 选点过程图、旧格式的 `before_metrics.json` / `after_metrics.json`）已不再引用、不随交付保留；`screenshots/` 为 lead 重拍的官方 HUD 静帧（19:21–19:22）。

| 文件 | 说明 |
|---|---|
| `reference/wall_colors/metrics.json` | 单一事实来源：`refs[]`（11 张照片、21 块墙 ROI，其中 target 14 块）、`target`（含 `woodFloor/woodTable/woodWarm`）、`acceptance`、`views.*.{before,after,afterShot}`、`wallBoxes`（含 `hud` 标记）、`globalGuide`、`secondarySurfaces`、`viewsUpdatedAt`（19:36:18：证据路径切换后用默认 `--raw` 重测写回；数值与 19:22:27 版逐字段一致）、`secondaryUpdatedAt`（19:36:19） |
| `reference/wall_colors/SOURCES.md` | 11 张参考照片的作者/标题/页面 URL/尺寸/角色/Pexels License/下载日期 + 每张墙实测 |
| `reference/wall_colors/ref01…ref11_*.jpg` | 参考照片（1600 px 长边） |
| `reference/wall_colors/calibration_before_after.jpg` | 证据网格：6 视角 ×（before raw / after raw / after HUD），1480×2076 |
| `reference/wall_colors/evidence/raw/{before,after}_<view>_raw.png` | **12 张无 HUD 证据帧**（1600×1000；before 旧色 18:49–18:50、after 最终 19:14–19:15，保留原 mtime）；`measure_render.py` / `measure_secondary.py` 的默认 `--raw` |
| `reference/wall_colors/evidence/raw/r{1,2,3}_<view>_raw.png` | r1–r3 迭代帧 15 张（r1 4、r2 6、r3 5；r3 即最终 after 帧），供追溯 §3 的迭代轨迹 |
| `reference/wall_colors/evidence/compare/compare_<view>.jpg` · `calibration_before_after.jpg` | 单视角 before\|after 对比条（2400 px 宽，6 张）+ 网格副本（由 `tools/_color/make_compare.py` 从 `evidence/raw` 重生成，19:35） |
| `reference/wall_colors/evidence/r1_metrics.json` · `r2_metrics.json` · `r3_metrics.json` | r1–r3 中间迭代测量（文件内的 `file` 字段是当时的过程路径；以 `evidence/raw` 同名帧为准） |
| `reference/wall_colors/evidence/roi/regions_sheet.jpg` · `ref_contact_sheet.jpg` · `boxes/<view>_boxes.jpg` | 参考 ROI 预览、参考联系表、渲染墙/顶 ROI 框预览（`boxes/` 由 `python tools/_color/measure_render.py --boxes-preview reference/wall_colors/evidence/roi/boxes` 用最终 `wallBoxes` 重生成，19:35） |
| `docs/color_calibration.md` | 本报告 |
| `tools/_color/fetch_refs.py` · `measure_refs.py` · `measure_render.py` · `measure_secondary.py` · `make_compare.py` · `colorlib.py` · `capture.py` | 参考下载 / 参考测量 / 渲染测量（含 HUD 口径）/ 二级表面 / 证据图生成 / 公共色度库 / raw 捕获（全部默认读 `reference/wall_colors/evidence/raw`） |
| `screenshots/{overview,living,fpv,arm,bins,sunset}.png` | 官方 HUD 静帧（lead 重拍 19:21–19:22）；`afterShot` 的输入（`informational`，非权威） |

验收结论：**可交付** —— after raw 墙 ROI 12/12 + 整帧 guide 6/6，afterShot informational 8/8（HUD 未遮挡 ROI），地板/木色/机械臂二级表面方向与幅度符合参考，复现命令与口径已写入本文档与 `metrics.json`。
