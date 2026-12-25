# 「look」视觉调色终稿报告 — 暖黄艺术滤镜 → 中性白平衡 · 物理可信材质 · 有层次的反射光

> **v4 note**: this file is the v1 look-tuning record (west-unit mirror + evening warm light). v4 removes the mirror and rebuilds the living / dining / kitchen / window view / lighting from the owner real-home photo - see README section v4. Numbers below are historical.
> **v3 注（2026-12-24 晚）**：本报告是 v1「look」调色的工程记录，v2 双臂版沿用了它；v3（当前单臂版）在此之上另做了一轮**现实墙色校准**——11 张 Pexels 现实室内参考照、墙面 sRGB / CIELAB 目标区间、六机位 before / after 读数与最终参数清单见 [`color_calibration.md`](color_calibration.md)。**v3 的曝光 / 环境光 / 白平衡 / 墙面与天花 albedo / 日光与补光数值以 `src/lightbake.js`、`src/builders.js`、`src/textures.js`、`src/world.js`、`src/outdoor.js` 的冻结实现和 v3 文档为准**；本文下面记录的是 v1 调色当时的数值与基线，不是 v3 的当前值。

日期：2026-12-24 · 范围：`src/builders.js`、`src/textures.js`、`src/lightbake.js`（另含 lead 已落地的 `world.js` 5 行灯光 / `outdoor.js` 4 行材质、镜像与贴图正向化）
产物：`tools/_look/final_*.png`（1600×1000，带 UI 的 6 个视角）、`tools/_look/final_*_raw.png`（同帧隐藏 UI/暗角/颗粒，用于度量）、`tools/_look/final_metrics.json`（含 `compare` before/after 表）、`tools/_look/compare_*.png`（before|after 对照条）。

> **交付备注**：本报告是调色定稿时的工程记录，从 `tools/_look/final_report.md` 收入 `docs/`。文中所引 `tools/_look/` 中间产物（`final_*` / `*_raw` / `compare_*` / metrics、`_look_orig` 备份、`_look_shots.py`）已在交付清理时删除；**最终成品见 `screenshots/` 六图**，参数与 before/after 数字已同步写入 [`README.md`](../README.md) 的「② 暖黄风格化 → 物理材质 + 真实光照 / 校色」。§6 产物索引仅作历史记录。

---

## 1. 结论

调色前的画面不是「傍晚的金色」而是**全链路暖色偏置**叠加：暖 tint 的 albedo、三套暖色光源、暖色环境/天空渐变、暖色反射环境、偏高的曝光与 1.0 增益的室内点光。逐层把「暖」从材质里拿掉、只把暖意留给低角度太阳（暖白）、台灯/吊灯（局部暖光池）和木质/黄铜本身，得到：

- **白墙是中性白**（不是奶油黄）：客厅 raw 均值 R/B 1.44→1.12、overview 1.67→1.16、bins 1.58→1.07、fpv 1.32→1.04；raw 平均饱和度 0.38/0.41/0.44→0.19/0.18/0.25；明显偏黄像素占比（R−B>0.10）living 76%→25%、overview 49%→12%、bins 63%→27%。
- **不靠「漂白」达成中性**：阴影为略冷的中性填充（ambBase 冷白 + 天空半球），受光面为暖白，木地板是低饱和浅橡木，深色胡桃家具/墨绿橱柜/陶土红/金属黄铜仍保留各自的色相；对比度反而更实（living p5 0.038→0.090，p95 0.895→0.885，clipHi 1.5%→0.1%）。
- **材质可读**：木地板 roughness 0.44→0.33 + clearcoat 0.38（掠射角有窗光/顶光的柔和高光）；大理石 roughness 0.16、clearcoat 0.72、env 1.25；黄铜/钢/镀铬去掉「土黄」tint、提高金屬反射增益；玻璃（落地窗/栏板/淋浴）保留菲涅尔反射 + 太阳 glint。
- **性能与稳定性**：0 console errors；warning 仅剩原有的 `THREE.Sky turbidity deprecated`（每视角 1 条，与本次改动无关）；烘焙三角数 1,188,151 不变，批次 71→72（仅新增浅橡木贴图这一个 batch），draw calls +1；烘焙耗时与改前同为同一量级（空闲时 3.5–3.7 s；终版抓图与其它 QA 并发时测得 4.4–5.3 s；本改动未增加任何采样/几何）；headless SwiftShader fps 90–120 常态（并发时个别视角 54–57，属测量负载）。

---

## 2. 根因表（问题 → 位置 → 机制 → 处理）

| # | 现象 | 位置（改前） | 根因 | 处理 |
|---|---|---|---|---|
| 1 | 地板橙红、木家具酱红 | `textures.js` `T.woodFloor = woodBoard({hue:27,sat:42,light:39})`；`builders.js` `M.oak` 实际复用 `T.woodDark` + 暖 tint `0xeed6b9`；`M.walnut` 再叠 `0xd0b29a` | 木质贴图 HSL 饱和偏高、明度偏低；所有木色再乘一层橙色 | floor → hue 33 / sat 23 / light 51，长板（560–1280 px）+ 板间明度抖动 11→6.5；新增 `T.woodOak` 给 `M.oak`；`M.walnut` 用本色 `0xffffff`；sheen/grain 改中性 |
| 2 | 白墙/天花板/沙发/床品全发奶油黄 | `builders.js` makeMaterials：wall `0xfff8ed`、ceiling `0xf7f1e7`、sofa `0xfff4e2`、linen `0xfffbf4`、bedding `0xfff9ef`、stone `0xfff7ea`、stucco `0xead2b5`…；`textures.js` plaster `[230,223,211]`、fabricCream `[203,190,170]`、stoneTile `[201,188,170]`、stucco `#c7b095`、grain `rgba(255,245,225)` | 每个浅色材质都被乘了暖 tint（sRGB 下 R−B 20~40） | 浅色 albedo 全部中性化：wall `0xfcfcfa`、ceiling `0xf8f8f6`、stone `0xfafaf8`、sofa/olive/rust `0xffffff`、linen `0xfbfbfa`、bedding `0xfcfcfb`、duvet `0xf1efeb`；plaster `[231,231,229]`、fabricCream `[206,203,197]`、stoneTile `[206,202,194]`、bathTile `[214,212,207]`、stucco `#c9c5bc`、grain 中性；保留 wallWarm / 墨绿墙 / 窗帘等作为有彩色点缀 |
| 3 | 整屋橙黄「泛光」、家具阴影也橙 | `world.js` 12 盏点光 `0xffb36b`、int 5.0；`lightbake.js` `pointGain:1.0`；`ambBase:[0.30,0.255,0.215]`（暖 bounce）`ambientGain:1.55` | 点光数量多、色温低、增益满格，把暖色涂满每个面；环境光本身也是暖的 | world 点光 → `0xffd2a8`、强度 5.0 不变；`pointGain 1.0→0.60`；`ambientGain 1.55→1.16`、`ambBase→[0.265,0.270,0.282]`（冷白日光）；保留灯下暖光池。新增**白平衡上限钳制** `whiteBalance`（见 §3.3） |
| 4 | 太阳/天空/雾整体像加了橙黄滤镜 | `world.js` sun `0xffc68c`、hemi `0x9fbbe0/0xb68462`、fill `0xbfd4ff`、fog `0xdba684`；`lightbake.js` env `zenith[.30,.42,.58] horizon[1.05,.82,.62] ground[.34,.25,.17] sunGlow[3.4,2.3,1.25]`；skyColors 暖地平线 | 主光/补光/环境/天空/雾全是同一「日落橙」色系 | world/outdoor 由 lead 落地 9 行（见 §4）：sun `0xfff0dc` 2.45、hemi `0xcdd9ec/0xb8b4ab` 0.55、fill `0xd2ddff` 0.42、fog `0xd9dee4` 0.0015；lightbake env 中性偏蓝天空 + 中性地平线 + 暖金 sunGlow；skyColors top `[.36,.50,.70]` horizon `[.80,.86,.93]` warm `[.99,.88,.75]` below `[.44,.44,.44]` glow `[1,.90,.74]` |
| 5 | 画面发白、发灰、发平，没有「实」的质感 | `lightbake.js` `specGain:1.0`、`metalGain:1.0`、`glassGain:1.0`、`glassSunGlint:.55`；env 只有户外的天/地渐变；`exposure 1.0` | 金属/玻璃/地板高光增益低 + 反射环境只有天空，室内地面/大理石/金属没有可反射的「室内光」；曝光与 ambient 偏高 | `specGain 1.55`、`metalGain 1.15`、`glassGain 1.7`、`glassSunGlint .9`；env 新增 `ceilingGlow:[1.05,0.98,0.88]`（半球顶部柔和顶光，地板/大理石/金属能反射到室内）；`exposure 0.90`；`aoStrength .68`、`aoPointStrength .38`；台灯/吊灯 emissive 由橙 `0xffa65d` 改暖白 `0xffb878`、灯泡基色 `(3.6,2.15,.95)→(3.8,2.55,1.35)` |
| 6 | 暖色调还被「二次加料」 | `main.js` ACES + exposure 1.0；ACES 会把高亮暖色再推饱和 | 高光处橙黄更艳 | 保留 ACES（更真实、有对比）；`exposure 0.90` 由 lightbake 统一写；把 `toneMapping` 做成 setting 并实测 AgX（1.55）会发灰发平、饱和度掉到 .14，**弃用**；neutral/reinhard 仅留作可选项 |

---

## 3. 本次改动清单（我拥有的 3 个文件）

### 3.1 `src/textures.js`
- `woodBoard()` 新增 `lJit` / `sJit` 可调（默认 11 / 7，旧调用不变）；sheen 高光与 grain 改中性色；`woodFloor` 长板 + 低抖动；`woodOak` 新增；`woodDark` 微调。
  - `T.woodFloor`：hue 27→33、sat 42→23、light 39→51、boardMin/Max 560/1280、lJit 6.5、sJit 4.5
  - `T.woodOak`（新）：rows 6、hue 33、sat 24、light 54、seed 31、boardMin/Max 420/960、lJit 7
  - `T.woodDark`：hue 22→24、sat 34→30、light 24→26、lJit 9
- `plasterCanvas` 默认 base `[230,223,211]→[231,231,229]`，高光斑去暖；`stuccoCanvas` `#c7b095→#c9c5bc`、亮/暗斑改中性；`stoneTileCanvas` base `[201,188,170]→[206,202,194]`；`bathTile` base `[209,197,176]→[214,212,207]`；`marbleCanvas` 底 `#e9e4dc→#ecebe8`、暖脉 `(160,132,88)→(152,138,116)`、亮脉调白；`sidewalk` 砖块 G/B 去黄；`carpetNoise #a59b88→#aaa69d`；`fabricCanvas` 高光改中性；`fabricCream [203,190,170]→[206,203,197]`、`fabricOlive [108,111,85]→[106,110,92]`、`fabricRust [170,94,66]→[166,98,74]`、`fabricLinen [218,211,198]→[223,221,216]`。
- **未触碰**：`T.labelBins / labelBuilding / art3 / binLabels.* / elevator/sign canvas` 的来源与内容（lead 的镜像翻转逻辑按 `T.*` 取 image，不受影响）；lawn/asphalt/tower 等未改。

### 3.2 `src/builders.js` — `makeMaterials`
- 中性 albedo：`wall 0xfff8ed→0xfcfcfa`、`wallWarm 0xe6d4ba→0xe7e3dc`、`wallGreen 0x768273→0x7c877e`、`ceiling 0xf7f1e7→0xf8f8f6`、`trim 0x2c2622→0x2b2a28`、`baseboard 0xddd2c0→0xe3e1dc`、`stone 0xfff7ea→0xfafaf8`、`bathStone 0xfff8ec→0xfbfbfa`、`marbleMatte 0xece7de→0xf2f0ec`、`cabinet 0x35473d→0x384c42`、`cabinetCream 0xe4d9c5→0xe7e2d8`、`wardrobe 0xd8ccb7→0xdcd8cf`、`cabinetEdge 0x2a3831→0x2b3932`、`sofa 0xfff4e2→0xffffff`、`sofaOlive 0xf1f0dd→0xffffff`、`fabricRust 0xfff0e2→0xffffff`、`linen 0xfffbf4→0xfbfbfa`、`bedding 0xfff9ef→0xfcfcfb`、`duvet 0xf4ecdf→0xf1efeb`、`leather 0xe2c6ae→0xe6d0bc`、`rugLiving 0xfff6e6→0xfdfcf9`、`rugBedroom 0xfff9ed→0xfcfcfb`、`rugRunner 0xfff3e5→0xfbf8f3`、`carpet 0xcfc1ab→0xcfcac0`、`curtain 0xe5d2b8→0xe0d9cd`、`sheer 0xf8e7d2→0xf5f2ec`、`sheerRose 0xe7c8ae→0xe8d5c6`、`ceramic 0xe8dfd0→0xecebe8`、`ceramicCream 0xf1e6d3→0xf3f0ea`、`terracotta 0xa85b3c→0xa8694f`、`stucco 0xead2b5→0xe8e3da`、`concrete 0xd0c6ba→0xd2cfc9`、`concreteDark 0x62605c→0x666666`、`roadLine 0xdccda8→0xd8d4c8`、`planter 0x857b6d→0x8c8880`、bins 四色微降饱和（`0x3d7d54/0x32789a/0xb24a3d/0x606567`）。
- 木/金属/玻璃/漆面：
  - `floorWood`：roughness .44→.33，clearcoat .34→.38，clearcoatRoughness .32→.24，color `0xfff4e4→0xffffff`，envMapIntensity .55→1.0
  - `walnut`：color `0xd0b29a→0xffffff`，roughness .43→.42，env .7；`oak`：改用 `T.woodOak`、color `0xeed6b9→0xffffff`、roughness .46；`fluted` color `0xf3e2d2→0xf5efe8`
  - `marble`：roughness .19→.16、clearcoatRoughness .12→.10、env 1.05→1.25；`mirror` env 1.3→1.4
  - `steel 0xa7a7a4→0xb9babc`（rough .28→.26, metal .88→.90）、`chrome 0xd7dadd→0xe4e6e8`（rough .12→.10, metal .98→1.0）、`brass 0xc59a5b→0xc9a469` env 1.2→1.3、`brassDark 0x94703e→0x9a7a48`、`frame 0x181b1c→0x17191b`
  - 玻璃：`glass` color `0xc2d8de→0xd4e2e7`、opacity .16→.15、env 1.6→1.9；`glassRail 0xb7d6d6→0xc8dde2`；`showerGlass 0xd5e4dd→0xdce8e5`；`glassDark` env 1.5→1.7
  - 灯具：`lampShade` color `0xffe8ca→0xfff0dc`、emissive `0xffa65d→0xffb878`、intensity .72→.62；`lampGlass` color `0xffd9a8→0xffe0c0`、opacity .55→.34、emissive 0xffb878、intensity 1.15→.78（lead 同意压暗吊灯罩）；`bulb (3.6,2.15,.95)→(3.8,2.55,1.35)`、`bulbSoft (2.3,1.35,.62)→(2.5,1.65,.95)`、`led (2.6,1.5,.75)→(2.7,1.75,1.0)`；`amberGlow/tealGlow` 保留

### 3.3 `src/lightbake.js`
- `DEFAULT_SETTINGS`：`sunGain 1.05`、`pointGain .60`、`ambientGain 1.16`、`ambBase [.265,.270,.282]`、`aoStrength .68`、`aoPointStrength .38`、`metalGain 1.15`、`specGain 1.55`、`glassGain 1.7`、`glassSunGlint .9`、`toneMapping 'aces'`、`exposure .90`；env / skyColors / ceilingGlow 见 §2 表。
- 新增 `whiteBalance`（**暖色上限**，不是把灯全拉白）：
  ```
  sun:[1,.86,.70]  practical:[1,.76,.56]  fill:[.66,.82,1]  hemiGround:[1,.80,.68]
  ```
  `wbClamp(col,target)` 只把 G/B 抬到不低于 R×target；已中性或偏冷的灯原样通过。作用点：`sunColor`、`hemiGround`、`fillLights`（所有非太阳方向光）、`pointLights`（所有点/聚光）。=> 即使 `world.js` 换成更橙的灯，静态场景也不会回到橙黄；当前落地灯色下 sun 不受影响、practical 由 `0xffd2a8` 钳到约 `#ffe2c6`（避免 12 盏灯叠成橙雾）。
- `envFn` 新增顶部 `ceilingGlow` 项（`dy>0.18` 起，power 1.6 × .72），反射环境从「只有天空」变成「天空 + 室内顶光」。
- `toneMappingFor(name)` + `configureLightRenderer` / `installLightBake` 末尾改用 `settings.toneMapping`（默认 ACES；可选 agx/neutral/reinhard/linear，实测 AgX 不用）。
- **未改**：采样数、subdiv、AO 半径、BVH、烘焙管线，所以 triangles/batches 不变。

---

## 4. 已落地的协同改动（lead：world.js / outdoor.js / 文字翻转 / robots.js）
- `world.js`：fog `0xdba684/.0023 → 0xd9dee4/.0015`；hemi `0x9fbbe0,0xb68462,.42 → 0xcdd9ec,0xb8b4ab,.55`；skyFill `0xbfd4ff,.32 → 0xd2ddff,.42`；sun `0xffc68c,2.35 → 0xfff0dc,2.45`；`warm = 0xffb36b → 0xffd2a8`；另有镜像/文字 canvas 翻转。
- `outdoor.js`：`wallMat 0xe4c8a8→0xe6e0d6`、`trimMat 0xd3b998→0xd8d2c8`、`trimLight 0xeed8bc→0xefeae1`、`sidewalkMat 0xf2e4d2→0xf0ede7`；sign 翻转。
- `robots.js` L196 拾取区贴花 `rotation.z: π → 0`（已确认 final fpv 中 `PICK ZONE` 正读）。
- 未动：`styles.css` 的暖黑 vignette/grain 仍保留（它只压暗边缘，不造成整体偏黄；可选把 `rgba(8,7,6,…)` 改中性，本次未改）。

---

## 5. Before / After 指标（raw：只截 canvas，隐藏 UI / vignette / grain）

> before_* 抓于 lead 的西边套 x 镜像落地之前（东边套户型），after 为镜像后的西边套；同视角照明/材质统计仍可直接对比（布局左右相反属镜像预期）。

| view | before meanRGB | after meanRGB | R/B before→after | satMean before→after | lumMean before→after | lum p5–p95 after | clipHi before→after |
|---|---|---|---|---|---|---|---|
| overview | 84.8, 68.3, 50.8 | 79.0, 75.8, 68.2 | 1.67 → **1.16** | .409 → **.177** | .277 → .298 | .008 / .203 / .525 / .820 | .0002 → .0000 |
| living | 166.5, 141.4, 116.0 | 156.7, 149.3, 139.5 | 1.44 → **1.12** | .378 → **.189** | .568 → .589 | .090 / .375 / .702 / .885 | .0148 → .0010 |
| fpv | 133.3, 117.1, 100.9 | 134.5, 134.9, 129.6 | 1.32 → **1.04** | .294 → **.195** | .468 → .527 | .121 / .381 / .483 / .837 | — |
| arm | （未抓 before） | 127.4, 119.5, 107.7 | 1.18 | .197 | .472 | .182 / .263 / .407 / .862 | — |
| bins | 136.5, 114.4, 86.2 | 131.1, 131.9, 122.9 | 1.58 → **1.07** | .436 → **.252** | .459 → .514 | .012 / .310 / .567 / .860 | — |
| sunset | 47.5, 35.8, 39.4 | 44.4, 35.0, 38.9 | 1.21 → **1.14** | .649 → .624 | .151 → .146 | .008 / .026 / .065 / .548 | — |

- 明显偏暖像素（R−B>0.10，raw）：living 76.2%→25.1%、overview 49%→12%、bins 63%→27%、fpv 36%→23%。
- **sunset** 视角是专门的「阳台黄昏」海湾天空模式（背景为黄昏天空 shader/backdrop，不是全局滤镜），饱和的橙紫霞光属设定；公寓主体照明已中性，raw 均值 R/B 1.21→1.14。其余 5 个视角都回到中性。
- 性能/稳定性（`final_metrics.json`）：console errors **0**；warnings 6 条均为 `THREE.Sky turbidity deprecated`（与改前同类，每视角 1 条）；bake 3.6–3.7 s（v2–v4 空闲测量）/ 4.4–5.3 s（终版与其它 QA 并发），batches 72（+1 为 woodOak batch）、tris 1,188,151（不变）、merge ~70–114 ms、warnings 0；overview 548 calls / 1.23 M tris / fps 89–113；living 278 calls / fps 81–106；fpv 95 calls / fps 88–110；bins 98 calls；arm 469 calls。headless 为 SwiftShader 软件光栅，fps 随并发负载波动。
- 无缓存键需 bump：全仓无 `localStorage/indexedDB` 烘焙缓存，每次加载重新烘焙；`tools/_look_orig/` 为改动前备份。

---

## 6. 产物索引（`tools/_look/`）
- 带 UI 终版：`final_overview.png`、`final_living.png`、`final_fpv.png`、`final_arm.png`、`final_bins.png`、`final_sunset.png`（1600×1000）
- 同帧无 UI：`final_*_raw.png`
- 对照条：`compare_overview.png`、`compare_living.png`、`compare_fpv.png`、`compare_bins.png`、`compare_sunset.png`
- 数据：`final_metrics.json`（`views.<v>.raw/ui/info` + `compare.views.<v>.before_raw/after_raw`）、`before_metrics.json`、`v1..v4_metrics.json`
- 备份：`tools/_look_orig/{builders,textures,lightbake}.js`
- 采集脚本：`tools/_look_shots.py`（--tag/--raw/--views；1600×1000 headless Chrome + swiftshader）

## 7. 备注 / 局限
- 反射为**烘焙进顶点色的解析环境**（`envFn` 天空+室内顶光 + 视角相关菲涅尔高光），非实时 PMREM/屏幕空间反射；高光方向按烘焙时相机解算，环绕时不会逐帧重算。这是保持 4 s 级烘焙与 ~100 fps 的取舍。
- 保持 ACES（tone 'aces'）；AgX 实测发灰发平未采用。`toneMapping` 已留 setting 供后调。
- 店招/楼体/「LENEO」标、垃圾桶标、PICK ZONE 圆环均已正读（见 final fpv/bins/arm）。
