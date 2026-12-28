/**
 * robot_home_sim — 物理集群的语义命名模块
 * ---------------------------------------------------------------------------
 * 纯 ESM、零依赖。由 physics.js 在“4. labels”阶段调用：
 *
 *     import { semanticLabel } from './naming.js';
 *     const lab = semanticLabel(cluster);            // { name, nameEn, aliases, category }
 *
 * 输入 cluster 只读字段（与 physics.js 中 cluster 一致，亦兼容 catalog_3.json 行）：
 *   room, center{x,y,z} | [x,y,z], size{x,y,z} | [x,y,z], box{min,max}, isGroup,
 *   kind ('diningChair' | 'cushion' | 'pillow'), static, subs / atoms / subBoxes
 *
 * 规则来源：src/interior.js 的房间源码坐标 + build_17 的 catalog_3.json（237 项）。
 * 规则顺序：
 *   1) kind 优先（餐椅 / 抱枕 / 枕头，尽量保留物理层已有的具体品名 hint）
 *   2) 每房间的“位置 + 尺寸 + 子块数”锚点（中心容差 0.12m，尺寸容差 0.06m，取最近邻）
 *   3) 餐桌面上的重复餐具（垫盘 / 餐盘 / 刀叉 / 餐巾）按尺寸 + 所在半桌分类
 *   4) 房间兜底：任何 cluster 都得到“房间 + 类别”的合理名称，永不返回 null
 *
 * 注意（2026-12-28 核对）：
 *   - 客厅没有茶几/咖啡桌，本模块任何名称与别名都不含“茶几/咖啡桌/coffee table”。
 *   - catalog_3 中 LIV-02 才是电视墙+电视柜+电视；LIV-01 是北窗飘窗长凳组合
 *     （带左角窗帘、边柜、小边几和座钟）。旧 catalog_2 的 LIV-01 同样是飘窗长凳，
 *     旧 ID 与 lead 描述不一致时以几何/源码为准。
 *   - 同一 base name 的 B/C 后缀由 physics.js 的 uniqueName 统一追加，本模块不写死。
 */

/* ------------------------------------------------------------------ */
/*  label 工具                                                         */
/* ------------------------------------------------------------------ */

function def(name, nameEn, category, aliases = []) {
  const uniq = [...new Set([name, nameEn, ...aliases].filter(Boolean))];
  return { name, nameEn, category, aliases: uniq };
}

/* 语义标签库：key -> { name, nameEn, category, aliases } */
const L = {
  /* ---------------- 客厅 ---------------- */
  windowBench: def('窗边休闲长凳', 'Window bench', 'bench', [
    '窗边长凳', '飘窗长凳', '窗边凳', '长凳', '坐凳', '窗边休闲区', '窗边组合',
    'bench', 'window bench', 'window seat', 'window nook', 'window bench combo',
  ]),
  tvUnit: def('电视墙及电视柜', 'TV wall and console', 'tvConsole', [
    '电视柜', '电视墙', '电视', '电视机', '电视背景墙', '电视组合', '电视柜组合',
    'tv', 'television', 'tv console', 'tv stand', 'media console', 'tv wall',
    'entertainment unit', 'tv unit', 'media unit',
  ]),
  tvScreen: def('电视屏幕', 'TV screen', 'tvScreen', [
    '电视', '屏幕', '电视屏', '显示屏', 'tv screen', 'screen', 'display', 'television',
  ]),
  silverTray: def('银色托盘', 'Silver tray', 'tray', [
    '托盘', '银色托盘', '金属托盘', '银盘', '托盘摆件', 'tray', 'silver tray', 'serving tray',
  ]),
  woodenTray: def('木质托盘', 'Wooden tray', 'tray', [
    '托盘', '木托盘', '深色木质托盘', '茶盘', 'tray', 'wooden tray', 'serving tray',
  ]),
  trayInsert: def('托盘内衬', 'Tray insert', 'trayPart', [
    '托盘', '托盘内衬', '金属托盘', '茶盘', 'tray', 'tray insert', 'metal tray', 'inner tray',
  ]),
  ceramicBowl: def('陶瓷碗', 'Ceramic bowl', 'bowl', [
    '碗', '小碗', '陶碗', '陶瓷碗', '装饰碗', 'bowl', 'ceramic bowl', 'small bowl', 'stoneware bowl',
  ]),
  bronzeOrnament: def('古铜色摆件', 'Bronze ornament', 'ornament', [
    '摆件', '装饰摆件', '铜色摆件', '古铜摆件', '古铜色摆件', '金属摆件', 'ornament',
    'bronze ornament', 'decorative object', 'sculpture', 'decor',
  ]),
  bronzeBall: def('金属圆球摆件', 'Metal ball ornament', 'ornament', [
    '摆件', '圆球摆件', '金属球', '铜球', '装饰球', '金属圆球摆件', 'ball ornament',
    'sphere ornament', 'metal ornament', 'decorative ball', 'ornament',
  ]),
  smallSilverOrnament: def('银色小摆件', 'Small silver ornament', 'ornament', [
    '小摆件', '银色摆件', '银色装饰小球', '装饰球', '摆件', 'small ornament',
    'silver ornament', 'ornament ball', 'decor',
  ]),
  silverBall: def('银色装饰球', 'Silver decorative ball', 'ornament', [
    '装饰球', '银色装饰球', '金属球', '银色摆件', '球形摆件', '摆件', 'ornament ball',
    'silver sphere', 'decorative ball', 'silver ornament',
  ]),
  bronzeVase: def('古铜色小花瓶', 'Bronze bud vase', 'vase', [
    '花瓶', '小花瓶', '铜花瓶', '古铜花瓶', '古铜色小花瓶', '摆件', 'vase', 'bud vase', 'bronze vase',
  ]),
  clock: def('黑色座钟', 'Black desk clock', 'clock', [
    '钟', '时钟', '座钟', '台钟', '闹钟', '钟表', '黑色座钟', 'clock', 'desk clock', 'table clock',
    'mantel clock',
  ]),
  sofaConsole: def('沙发背边柜', 'Sofa-back console', 'console', [
    '沙发背几', '背几', '边柜', '条案', '玄关桌', '沙发后边柜', '沙发背边柜', 'console table',
    'sofa console', 'sofa-back console', 'sideboard', 'side table', 'console',
  ]),
  sofa: def('沙发', 'Sofa', 'sofa', [
    '沙发', '皮沙发', '三人沙发', '长沙发', '沙发组', '沙发椅', 'sofa', 'couch', 'settee', 'leather sofa',
  ]),
  /* 注：LIV-21 是香薰托盘上的深色玻璃瓶（与带藤条的 LIV-22 一套）。category 用 diffuser
   * 而非 bottle，避免 physics 的 bottle 额外别名把“杯子”加到瓶子上，导致搜“杯子”时
   * 玻璃瓶排在咖啡杯前面；瓶/瓶子/bottle 等别名仍由本标签自带。 */
  darkBottle: def('深色玻璃瓶', 'Dark glass bottle', 'diffuser', [
    '瓶子', '玻璃瓶', '深色玻璃瓶', '香薰瓶', '瓶', 'bottle', 'glass bottle', 'diffuser bottle', 'dark bottle',
  ]),
  diffuserBottle: def('香薰瓶', 'Reed diffuser bottle', 'diffuser', [
    '香薰', '无火香薰', '香薰瓶', '玻璃瓶', '瓶子', '瓶', '香薰摆件', 'reed diffuser', 'diffuser',
    'aroma diffuser', 'bottle', 'fragrance diffuser',
  ]),
  reeds: def('香薰藤条', 'Diffuser reeds', 'diffuserPart', [
    '香薰棒', '扩香棒', '藤条', '香薰藤条', '香薰', 'diffuser reeds', 'reed diffuser sticks', 'reeds',
    'aroma sticks',
  ]),
  tableLamp: def('台灯', 'Table lamp', 'lamp', [
    '台灯', '床头灯', '灯', '落地灯', '台灯灯罩', 'lamp', 'table lamp', 'bedside lamp', 'light', 'desk lamp',
  ]),
  lampBase: def('台灯底座', 'Table lamp base', 'lampPart', [
    '台灯底座', '台灯', '灯座', '底座', 'lamp base', 'base', 'lamp',
  ]),
  lampBody: def('台灯灯身', 'Table lamp stem', 'lampPart', [
    '台灯灯身', '台灯', '灯柱', '灯身', '灯杆', 'lamp body', 'lamp stem', 'lamp',
  ]),
  lampBaseStem: def('台灯灯座', 'Table lamp base and stem', 'lampPart', [
    '台灯灯座', '台灯', '底座', '灯座', '灯身', 'lamp base', 'lamp stem', 'lamp',
  ]),
  wallArt: def('装饰画', 'Wall art', 'art', [
    '装饰画', '挂画', '壁画', '画作', '艺术画', '画', '墙画', 'wall art', 'framed art', 'painting',
    'picture', 'art print', 'artwork', 'print',
  ]),
  curtain: def('窗帘', 'Curtain', 'curtain', [
    '窗帘', '纱帘', '窗纱', '布帘', '帘子', '落地帘', 'curtain', 'sheer curtain', 'drape', 'drapes',
    'window curtain',
  ]),
  book: def('书', 'Book', 'book', [
    '书', '书本', '书籍', '图书', '画册', '装饰书', '精装书', 'book', 'books', 'hardcover book', 'art book',
  ]),

  /* ---------------- 餐厅 ---------------- */
  diningTable: def('餐桌', 'Dining table', 'table', [
    '餐桌', '饭桌', '桌子', '餐桌台', '椭圆餐桌', 'dining table', 'dinner table', 'table', 'dining tabletop',
  ]),
  diningChair: def('餐椅', 'Dining chair', 'chair', [
    '餐椅', '椅子', '餐桌椅', '椅', '座椅', '餐椅', 'chair', 'dining chair', 'dining chairs',
  ]),
  charger: def('垫盘', 'Charger plate', 'tableware', [
    '垫盘', '底盘', '餐垫盘', '展示盘', '装饰盘', '垫盘', 'charger', 'charger plate', 'underplate',
    'place plate',
  ]),
  dinnerPlate: def('餐盘', 'Dinner plate', 'tableware', [
    '餐盘', '盘子', '碟子', '平盘', '骨碟', '浅盘', 'dinner plate', 'plate', 'dish', 'dinner dish',
  ]),
  fork: def('餐叉', 'Fork', 'cutlery', [
    '餐叉', '叉子', '叉', '刀叉', '餐具', '银叉', 'fork', 'cutlery', 'flatware', 'silverware',
  ]),
  knife: def('餐刀', 'Knife', 'cutlery', [
    '餐刀', '刀', '刀子', '刀叉', '餐具', '餐刀叉', 'knife', 'cutlery', 'flatware', 'silverware',
    'table knife',
  ]),
  napkin: def('餐巾', 'Napkin', 'napkin', [
    '餐巾', '口布', '餐巾布', '折巾', '餐巾纸', 'napkin', 'cloth napkin', 'table napkin', 'serviette',
  ]),
  wineGlass: def('红酒杯', 'Wine glass', 'glassware', [
    '红酒杯', '高脚杯', '酒杯', '葡萄酒杯', '玻璃杯', 'wine glass', 'wineglass', 'stemmed glass',
    'glass', 'goblet', 'stemware',
  ]),
  candleHolder: def('黄铜烛台', 'Brass candle holder', 'candle', [
    '烛台', '蜡烛台', '蜡烛', '锥形蜡烛', '黄铜烛台', '餐桌蜡烛', 'candle', 'candle holder',
    'candlestick', 'taper candle', 'taper', 'candleholder',
  ]),
  flowerVase: def('鲜花花瓶', 'Flower vase', 'vase', [
    '花瓶', '鲜花', '花', '花艺', '插花', '桌花', '鲜花花瓶', 'vase', 'flower vase', 'flowers',
    'floral arrangement', 'bouquet', 'flower arrangement',
  ]),
  pendantRose: def('吊灯吸顶盘', 'Pendant ceiling rose', 'lightPart', [
    '吊灯', '吸顶盘', '灯座', '吊灯底座', '顶盘', '吊灯吸顶盘', 'pendant canopy', 'ceiling rose',
    'ceiling mount', 'pendant mount', 'canopy',
  ]),
  pendantCord: def('吊灯吊线', 'Pendant cord', 'lightPart', [
    '吊灯', '吊线', '灯线', '吊灯线', '吊灯吊线', 'pendant cord', 'pendant wire', 'suspension wire',
    'cord', 'wire',
  ]),
  pendantLight: def('餐厅吊灯', 'Linear pendant light', 'light', [
    '吊灯', '餐厅吊灯', '餐桌吊灯', '线性吊灯', '长条吊灯', '吊灯灯管', '灯管', 'pendant light',
    'pendant lamp', 'linear pendant', 'chandelier', 'light fixture', 'linear light',
  ]),
  metalBall: def('金属装饰球', 'Metal decorative ball', 'ornament', [
    '装饰球', '金属装饰球', '金属球', '装饰蛋', '银蛋', '银蛋摆件', '摆件', '金属摆件',
    'decorative ball', 'metal ball', 'silver egg', 'egg sculpture', 'ornament', 'decorative egg',
    'metal ornament',
  ]),
  brassTray: def('黄铜托盘', 'Brass tray', 'tray', [
    '托盘', '黄铜托盘', '金属托盘', '铜托盘', '餐盘托', 'tray', 'brass tray', 'metal tray',
    'serving tray', 'platter',
  ]),
  sideboard: def('餐边柜', 'Sideboard', 'sideboard', [
    '餐边柜', '边柜', '餐柜', '备餐柜', '储物柜', '咖啡机', '茶水柜', 'sideboard', 'buffet',
    'credenza', 'cabinet', 'coffee station', 'coffee machine',
  ]),
  coffeeCup: def('咖啡杯', 'Coffee cup', 'cup', [
    '杯子', '杯', '咖啡杯', '小杯', '陶瓷杯', 'cup', 'coffee cup', 'espresso cup', 'mug', 'teacup',
  ]),
  ceramicCup: def('陶瓷杯', 'Ceramic cup', 'cup', [
    '杯子', '杯', '茶杯', '咖啡杯', '陶瓷杯', '杯盏', 'cup', 'mug', 'teacup', 'coffee cup', 'ceramic cup',
  ]),
  coffeeDripTray: def('咖啡机滴水盘', 'Coffee machine drip tray', 'coffeeMachine', [
    '咖啡机', '咖啡机滴水盘', '滴水盘', '接水盘', '咖啡机托盘', '咖啡机底盘', 'coffee machine',
    'coffee maker', 'drip tray', 'coffee machine tray', 'base',
  ]),
  budVase: def('干花花瓶', 'Bud vase with dried flowers', 'vase', [
    '花瓶', '干花', '小花瓶', '插花', '干花花瓶', '花瓶摆件', 'vase', 'bud vase', 'dried flowers',
    'dried stems', 'small vase',
  ]),
  coffeeKnob: def('咖啡机旋钮', 'Coffee machine knob', 'coffeeMachine', [
    '咖啡机', '旋钮', '蒸汽旋钮', '咖啡机旋钮', '咖啡机配件', 'coffee machine', 'coffee maker', 'knob',
    'steam knob', 'dial',
  ]),
  jarCeramic: def('陶瓷储物罐', 'Stoneware storage jar', 'jar', [
    '罐子', '罐', '储物罐', '密封罐', '陶瓷罐', '陶罐', '储物瓶', 'jar', 'canister', 'storage jar',
    'stoneware jar', 'ceramic jar', 'ceramic canister',
  ]),
  jarDark: def('深色陶瓷罐', 'Dark ceramic jar', 'jar', [
    '罐子', '罐', '小罐', '储物罐', '陶罐', '密封罐', '深色陶瓷罐', 'jar', 'canister', 'ceramic jar',
    'stoneware jar', 'storage jar',
  ]),
  canisterCeramic: def('陶瓷储物罐', 'Ceramic canister', 'jar', [
    '罐子', '罐', '储物罐', '密封罐', '陶瓷罐', '陶罐', '陶瓷储物罐', 'jar', 'canister', 'storage jar',
    'ceramic canister', 'ceramic jar', 'stoneware jar',
  ]),
  canisterDark: def('深色陶瓷罐', 'Dark ceramic canister', 'jar', [
    '罐子', '罐', '小罐', '储物罐', '陶罐', '密封罐', '深色陶瓷罐', '深色罐', 'jar', 'canister',
    'ceramic jar', 'stoneware jar', 'storage jar', 'dark jar',
  ]),
  jarLidKnob: def('木盖钮', 'Wooden jar lid knob', 'jarPart', [
    '罐盖', '盖子', '盖钮', '木钮', '木盖钮', '罐子', 'lid', 'knob', 'jar lid', 'wooden knob', 'lid knob',
  ]),

  /* ---------------- 厨房 ---------------- */
  doorBeam: def('厨房推拉门门框', 'Sliding door frame', 'doorFrame', [
    '门框', '推拉门', '移门', '厨房门', '门', '门梁', '门框横梁', '厨房推拉门', 'sliding door',
    'door frame', 'portal', 'door beam', 'door header',
  ]),
  doorPost: def('推拉门门框立柱', 'Sliding door frame post', 'doorFrame', [
    '门框', '门柱', '立柱', '推拉门', '移门', '厨房门', '门', '门框立柱', 'sliding door', 'door frame',
    'door post', 'portal post', 'door jamb',
  ]),
  kitchenCabinets: def('厨房橱柜组合', 'Kitchen cabinetry', 'kitchenCabinets', [
    '厨房橱柜', '橱柜', '厨柜', '整体橱柜', '厨房柜体', '橱柜组合', '台面', '厨房台面', '操作台',
    '吊柜', '油烟机', '灶台', '燃气灶', '电磁炉', '烤箱', '咖啡机', '玻璃门', '推拉门', '茶巾',
    '抹布', '厨房橱柜组合', 'kitchen cabinets', 'kitchen cabinetry', 'cabinetry', 'cabinet',
    'countertop', 'counter', 'range hood', 'kitchen unit', 'oven', 'coffee machine', 'tea towel',
    'dish towel', 'glass door', 'hob',
  ]),
  dishSoapBottle: def('洗洁精瓶', 'Dish soap bottle', 'bottle', [
    '洗洁精', '洗涤剂', '洗手液', '清洁剂', '瓶子', '皂液瓶', '洗洁精瓶', 'dish soap', 'soap bottle',
    'soap dispenser', 'detergent bottle', 'dish soap bottle',
  ]),
  sink: def('水槽', 'Kitchen sink', 'sink', [
    '水槽', '洗碗池', '水池', '水盆', '洗菜盆', '厨房水槽', 'sink', 'kitchen sink', 'basin',
  ]),
  soapPump: def('洗洁精瓶泵头', 'Soap pump', 'bottlePart', [
    '泵头', '按压头', '瓶盖', '洗洁精', '洗手液', '洗洁精瓶泵头', 'pump', 'dispenser pump',
    'soap pump', 'pump head',
  ]),
  sinkBasin: def('水槽内胆', 'Sink basin', 'sink', [
    '水槽', '水槽内胆', '洗碗池', '水盆', '水槽盆', 'sink', 'sink basin', 'basin',
  ]),
  cabinetLedStrip: def('橱柜灯带', 'Under-cabinet LED strip', 'light', [
    '灯带', '橱柜灯', '厨房灯带', '吊柜灯', 'LED灯带', '橱柜灯带', 'led strip', 'under-cabinet light',
    'cabinet light', 'light strip', 'under cabinet lighting',
  ]),
  sinkDrain: def('水槽下水口', 'Sink drain', 'sink', [
    '水槽', '下水口', '排水口', '地漏', '水槽底部', '水槽下水口', 'sink drain', 'drain', 'sink', 'strainer',
  ]),
  kitchenArt: def('厨房装饰画', 'Kitchen wall art', 'art', [
    '装饰画', '挂画', '咖啡主题画', '厨房挂画', '厨房装饰画', '壁画', '画', 'wall art', 'art print',
    'café print', 'cafe print', 'framed print', 'picture', 'painting',
  ]),
  faucet: def('厨房水龙头', 'Kitchen faucet', 'faucet', [
    '水龙头', '龙头', '水喉', '厨房龙头', '厨房水龙头', 'faucet', 'tap', 'kitchen faucet',
    'mixer tap', 'spout',
  ]),
  faucetHandle: def('水龙头手柄', 'Faucet handle', 'faucetPart', [
    '水龙头', '手柄', '开关', '龙头把手', '水龙头手柄', 'faucet handle', 'tap handle', 'lever', 'handle',
  ]),
  kitchenPendant: def('厨房吊灯', 'Kitchen pendant light', 'light', [
    '吊灯', '厨房吊灯', '小吊灯', '铜吊灯', '黄铜吊灯', '吊灯灯罩', 'pendant light', 'pendant lamp',
    'brass pendant', 'kitchen pendant', 'hanging light',
  ]),
  spongeTray: def('海绵托盘', 'Sponge tray', 'tray', [
    '托盘', '皂碟', '肥皂托盘', '海绵盘', '厨房托盘', 'tray', 'soap dish', 'sponge tray', 'dish',
  ]),
  yellowSponge: def('黄色海绵', 'Yellow sponge', 'cleaning', [
    '海绵', '洗碗海绵', '百洁布', '清洁海绵', '黄色海绵', 'sponge', 'dish sponge', 'cleaning sponge',
    'yellow sponge',
  ]),
  scrubber: def('百洁布', 'Scrubber pad', 'cleaning', [
    '百洁布', '洗碗布', '清洁布', '海绵擦', '抹布', '清洁擦', 'scrubber', 'scouring pad', 'dish cloth',
    'cleaning pad', 'scrub pad',
  ]),
  hobRing: def('电磁炉炉圈', 'Induction hob ring', 'hob', [
    '电磁炉', '炉圈', '灶眼', '灶台', '炉灶', '灶', '电磁炉炉圈', 'induction hob', 'hob', 'cooktop',
    'burner', 'ring', 'stove', 'hotplate',
  ]),
  stockPot: def('汤锅', 'Stock pot', 'cookware', [
    '锅', '汤锅', '煮锅', '炖锅', '双耳锅', '锅具', '深锅', 'stock pot', 'stockpot', 'cooking pot',
    'saucepan', 'soup pot', 'pot', 'cookware',
  ]),
  hoodLight: def('油烟机灯带', 'Range hood light', 'light', [
    '灯带', '油烟机灯', '油烟机', '照明灯', '厨房灯带', '油烟机灯带', 'range hood light', 'hood light',
    'led strip', 'range hood', 'hood',
  ]),
  potLidKnob: def('锅盖钮', 'Pot lid knob', 'cookwarePart', [
    '锅盖', '锅盖钮', '提钮', '盖钮', '锅', '锅具', 'lid', 'knob', 'pot lid', 'pot lid knob', 'lid knob',
  ]),
  fryingPan: def('平底锅', 'Frying pan', 'cookware', [
    '平底锅', '煎锅', '煎蛋锅', '锅', '锅具', '煎盘', 'frying pan', 'pan', 'skillet', 'frypan',
    'fry pan', 'cookware',
  ]),
  panHandle: def('平底锅手柄', 'Frying pan handle', 'cookwarePart', [
    '手柄', '锅柄', '平底锅', '平底锅手柄', '锅', 'handle', 'pan handle', 'frying pan handle', 'grip',
  ]),
  utensilCrock: def('厨具筒', 'Utensil crock', 'utensilHolder', [
    '厨具筒', '餐具筒', '筷子筒', '收纳筒', '厨具收纳', '筒', '厨具罐', 'utensil crock', 'utensil holder',
    'crock', 'holder', 'utensil container',
  ]),
  upperCabinetDoor: def('烤箱上方吊柜门', 'Upper cabinet door above oven', 'cabinetPart', [
    '吊柜', '柜门', '橱柜门', '上柜门', '吊柜门', '厨房柜门', '烤箱上方吊柜门', 'cabinet door',
    'upper cabinet door', 'kitchen cabinet door', 'cupboard door', 'cabinet',
  ]),
  tray: def('厨房托盘', 'Kitchen tray', 'tray', [
    '托盘', '木托盘', '茶盘', '杯垫', '端盘', '厨房托盘', 'tray', 'wooden tray', 'serving tray', 'coaster',
  ]),
  fruitBowl: def('水果碗', 'Fruit bowl', 'bowl', [
    '水果碗', '果盘', '果碗', '水果盘', '碗', '水果盆', 'fruit bowl', 'fruit dish', 'fruit plate', 'bowl',
  ]),
  lemon: def('柠檬', 'Lemon', 'fruit', [
    '柠檬', '水果', '黄柠檬', '鲜柠檬', 'lemon', 'lemons', 'fruit', 'citrus',
  ]),
  upperCabinetBacksplash: def('厨房吊柜与防溅板', 'Upper cabinet and backsplash', 'upperCabinet', [
    '吊柜', '上柜', '厨房吊柜', '吊柜组合', '墙砖', '防溅板', '挡水板', '瓷砖', '背景墙', '厨房吊柜与防溅板',
    'upper cabinet', 'wall cabinet', 'kitchen cabinet', 'backsplash', 'tile splash', 'splashback',
    'cabinet', 'tile',
  ]),
  espressoCup: def('咖啡杯', 'Espresso cup', 'cup', [
    '咖啡杯', '杯子', '小杯', '浓缩咖啡杯', '咖啡机', 'espresso cup', 'coffee cup', 'cup', 'demitasse',
    'coffee machine',
  ]),
  kettleKnob: def('水壶把手与盖钮', 'Kettle handle and lid knob', 'kettlePart', [
    '水壶', '壶盖', '盖钮', '提钮', '把手', '水壶把手', '水壶盖', '水壶把手与盖钮', 'kettle handle',
    'kettle lid', 'lid knob', 'kettle', 'handle', 'knob', 'lid',
  ]),
  cabinetLedHandles: def('吊柜灯带与拉手', 'Cabinet light strip and handles', 'cabinetPart', [
    '灯带', '吊柜灯', '橱柜灯', '拉手', '把手', '吊柜', '吊柜灯带与拉手', 'led strip', 'cabinet light',
    'cabinet handles', 'pulls', 'handles', 'upper cabinet', 'cabinet',
  ]),
  kettle: def('水壶', 'Kettle', 'kettle', [
    '水壶', '热水壶', '烧水壶', '电水壶', '茶壶', '杯子', '茶杯', '咖啡杯', 'kettle', 'tea kettle',
    'hot water kettle', 'electric kettle', 'cups', 'mugs', 'teapot',
  ]),
  cuttingBoard: def('切菜板', 'Cutting board', 'cuttingBoard', [
    '切菜板', '砧板', '菜板', '案板', '菜墩', '切板', 'cutting board', 'chopping board', 'board',
    'chopping block', 'cutting mat',
  ]),

  /* ---------------- 卧室 ---------------- */
  nightstand: def('床头柜', 'Nightstand', 'nightstand', [
    '床头柜', '床边桌', '床头几', '床头小柜', '床头桌', 'nightstand', 'bedside table', 'night table',
    'nightstand cabinet',
  ]),
  bed: def('床', 'Bed', 'bed', [
    '床', '床铺', '大床', '双人床', '单人床', '床垫', '床架', 'bed', 'mattress', 'bedframe', 'double bed',
  ]),
  dresser: def('斗柜', 'Dresser', 'dresser', [
    '斗柜', '五斗柜', '矮柜', '抽屉柜', '储物柜', '梳妆柜', '边柜', 'dresser', 'chest of drawers',
    'chest', 'drawer unit', 'cabinet',
  ]),
  wardrobe: def('衣柜', 'Wardrobe', 'wardrobe', [
    '衣柜', '衣橱', '大衣柜', '组合衣柜', '立柜', '壁橱', '储物柜', 'wardrobe', 'closet', 'armoire',
    'clothes closet', 'tall cabinet',
  ]),
  mirror: def('镜子', 'Mirror', 'mirror', [
    '镜子', '化妆镜', '墙镜', '梳妆镜', '穿衣镜', '玄关镜', '浴室镜', 'mirror', 'wall mirror',
    'vanity mirror', 'looking glass',
  ]),
  rubberPlant: def('橡皮树盆栽', 'Rubber plant', 'plant', [
    '橡皮树', '橡皮树盆栽', '橡皮树绿植', '盆栽', '绿植', '植物', '室内植物', 'rubber plant',
    'rubber tree', 'rubber fig', 'potted plant', 'plant', 'indoor plant',
  ]),
  fiddlePlant: def('琴叶榕盆栽', 'Fiddle-leaf fig', 'plant', [
    '琴叶榕', '琴叶榕盆栽', '盆栽', '绿植', '植物', 'fiddle leaf fig', 'fiddle-leaf fig', 'fiddle fig',
    'potted plant', 'plant', 'indoor plant',
  ]),
  snakePlant: def('虎皮兰盆栽', 'Snake plant', 'plant', [
    '虎皮兰', '虎尾兰', '虎皮兰盆栽', '盆栽', '绿植', '植物', 'snake plant', 'sansevieria',
    'potted plant', 'plant',
  ]),
  smallPlant: def('小盆栽', 'Small potted plant', 'plant', [
    '盆栽', '绿植', '多肉', '小盆栽', '植物', '小绿植', 'potted plant', 'succulent', 'small plant',
    'plant', 'houseplant',
  ]),
  rug: def('地毯', 'Rug', 'rug', [
    '地毯', '床边地毯', '毛毯', '地垫', 'rug', 'carpet', 'area rug', 'bedside rug', 'mat',
  ]),

  /* ---------------- 玄关 ---------------- */
  shoeCabinet: def('鞋柜', 'Shoe cabinet', 'shoeCabinet', [
    '鞋柜', '玄关柜', '鞋橱', '门口柜', '鞋柜组合', '玄关鞋柜', '鞋架', '鞋柜（含台面摆件）', 'shoe cabinet',
    'shoe storage', 'entry cabinet', 'console', 'shoe rack', 'hallway cabinet',
  ]),
  entryBench: def('换鞋凳', 'Entry bench', 'bench', [
    '换鞋凳', '鞋凳', '玄关凳', '穿鞋凳', '长凳', '玄关长凳', 'bench', 'entry bench', 'shoe bench',
    'hallway bench', 'bench with cushion',
  ]),
  toteBag: def('帆布托特包', 'Canvas tote bag', 'bag', [
    '包', '手提袋', '托特包', '帆布袋', '购物袋', '单肩包', '帆布托特包', 'tote bag', 'bag', 'tote',
    'canvas bag', 'handbag',
  ]),
  coat: def('外套', 'Coat', 'clothing', [
    '外套', '衣服', '大衣', '挂衣', '上衣', '衣物', 'coat', 'jacket', 'clothing', 'garment', 'overcoat',
  ]),
  bagHandle: def('手提袋提手', 'Tote bag handle', 'bagPart', [
    '提手', '包带', '手柄', '手提袋提手', 'tote handle', 'bag handle', 'strap', 'handle', 'tote bag',
  ]),

  /* ---------------- 卫浴 ---------------- */
  showerTray: def('淋浴房底盘', 'Shower tray', 'shower', [
    '淋浴房', '淋浴房底盘', '淋浴底盘', '淋浴地面', '淋浴区', '淋浴盆', 'shower base', 'shower tray',
    'shower floor', 'shower pan', 'shower',
  ]),
  showerGlass: def('淋浴房玻璃隔断', 'Shower glass screen', 'shower', [
    '淋浴房', '淋浴玻璃', '玻璃隔断', '淋浴屏', '淋浴隔断', '淋浴房玻璃隔断', 'shower glass',
    'shower screen', 'glass partition', 'shower enclosure', 'shower door', 'enclosure',
  ]),
  showerMixer: def('淋浴花洒龙头', 'Shower mixer', 'showerFixture', [
    '花洒', '淋浴龙头', '混水阀', '淋浴开关', '淋浴混水阀', '水龙头', '淋浴花洒龙头', 'shower mixer',
    'shower valve', 'shower faucet', 'shower tap', 'mixer', 'shower control',
  ]),
  showerRiser: def('花洒立管', 'Shower riser pipe', 'showerFixture', [
    '花洒立管', '淋浴管', '淋浴立管', '花洒', '淋浴房', 'shower riser', 'shower pipe', 'shower rail',
    'riser pipe', 'shower',
  ]),
  showerArm: def('花洒横臂', 'Shower arm', 'showerFixture', [
    '花洒横臂', '花洒横杆', '淋浴横臂', '花洒臂', '淋浴房', '花洒', 'shower arm', 'shower arm pipe',
    'shower',
  ]),
  rainShowerHead: def('顶喷花洒', 'Rain shower head', 'showerFixture', [
    '花洒', '顶喷', '大花洒', '淋浴喷头', '顶喷花洒', 'rain shower head', 'shower head',
    'rainfall shower', 'overhead shower', 'shower',
  ]),
  stool: def('小圆凳', 'Stool', 'stool', [
    '小凳子', '圆凳', '浴室凳', '踏脚凳', '凳子', '小圆凳', 'stool', 'bath stool', 'small stool',
    'footstool',
  ]),
  shampooBottle: def('洗发水瓶', 'Shampoo bottle', 'bottle', [
    '洗发水', '沐浴露', '瓶子', '洗护瓶', '浴室瓶罐', '洗发水瓶', '地漏', '排水口', 'shampoo bottle',
    'body wash bottle', 'bottle', 'shower gel bottle', 'drain',
  ]),
  bodyWashBottle: def('沐浴露瓶', 'Body wash bottle', 'bottle', [
    '沐浴露', '洗发水', '瓶子', '洗护瓶', '浴室瓶罐', '沐浴露瓶', 'body wash bottle', 'shower gel bottle',
    'bottle', 'shampoo bottle',
  ]),
  pumpHead: def('按压泵头', 'Pump head', 'bottlePart', [
    '泵头', '按压头', '瓶盖', '按压泵头', 'pump', 'pump head', 'dispenser pump', 'bottle pump', 'cap',
  ]),
  vanity: def('洗手台', 'Bathroom vanity', 'vanity', [
    '洗手台', '浴室柜', '洗脸台', '洗漱台', '面盆柜', '洗手池', '盥洗台', '浴室洗手台', 'vanity',
    'bathroom vanity', 'sink cabinet', 'washbasin', 'washstand', 'basin cabinet',
  ]),
  toilet: def('马桶', 'Toilet', 'toilet', [
    '马桶', '坐便器', '厕所', '抽水马桶', '便器', 'toilet', 'wc', 'commode', 'water closet', 'john',
  ]),
  towel: def('毛巾', 'Bath towel', 'towel', [
    '毛巾', '浴巾', '擦手巾', '毛巾架', '毛巾杆', '浴巾架', 'towel', 'bath towel', 'hand towel',
    'towel rail', 'towel bar', 'towel ring',
  ]),
  shelf: def('淋浴房置物架', 'Shower shelf', 'shelf', [
    '置物架', '搁板', '层板', '浴室架', '淋浴房置物架', '壁龛', 'shelf', 'shower shelf', 'shelving',
    'ledge', 'wall shelf',
  ]),

  /* ---------------- 兜底 ---------------- */
  livingFurniture: def('客厅家具', 'Living room furniture', 'furniture', [
    '家具', '客厅家具', '摆设', '家具组合', 'furniture', 'furnishing', 'living room furniture',
  ]),
  livingOrnament: def('客厅装饰摆件', 'Living room ornament', 'decor', [
    '摆件', '装饰', '客厅摆件', '装饰品', '客厅装饰摆件', 'ornament', 'decor', 'decorative object',
  ]),
  livingFloorItem: def('客厅落地摆件', 'Living room floor item', 'decor', [
    '摆件', '落地摆件', '客厅摆件', '装饰', 'floor item', 'floor decor', 'ornament', 'decor',
  ]),
  livingItem: def('客厅小物', 'Living room item', 'item', [
    '小物', '客厅小物', '物品', '小件', 'item', 'object', 'small item',
  ]),
  diningTabletop: def('餐桌摆件', 'Tabletop item', 'tableware', [
    '餐桌摆件', '餐具', '桌面摆件', '摆件', 'tabletop item', 'tableware', 'table setting', 'decor',
  ]),
  diningDecor: def('餐厅装饰摆件', 'Dining room ornament', 'decor', [
    '摆件', '装饰', '餐厅摆件', '餐厅装饰摆件', 'ornament', 'decor', 'decorative object',
  ]),
  diningFloorItem: def('餐厅落地摆件', 'Dining floor item', 'decor', [
    '落地摆件', '餐厅小物', '摆件', 'floor item', 'dining item', 'decor',
  ]),
  kitchenFixture: def('厨房设备', 'Kitchen fixture', 'fixture', [
    '厨房设备', '厨房设施', '厨具', '厨房用具', '电器', 'kitchen fixture', 'kitchen equipment',
    'kitchenware', 'appliance',
  ]),
  kitchenItem: def('厨房小物', 'Kitchen item', 'item', [
    '厨房小物', '厨房用品', '厨具', '物品', '厨房物品', 'kitchen item', 'kitchenware', 'utensil',
  ]),
  bedroomFurniture: def('卧室家具', 'Bedroom furniture', 'furniture', [
    '卧室家具', '家具', '卧室摆件', 'furniture', 'bedroom furniture', 'furnishing',
  ]),
  bedroomDecor: def('卧室装饰摆件', 'Bedroom ornament', 'decor', [
    '摆件', '装饰', '卧室摆件', '卧室装饰', 'ornament', 'decor', 'decorative object',
  ]),
  bedroomItem: def('卧室小物', 'Bedroom item', 'item', [
    '卧室小物', '小物', '物品', '卧室物品', 'item', 'object', 'small item',
  ]),
  entryFurniture: def('玄关家具', 'Entry furniture', 'furniture', [
    '玄关家具', '家具', '玄关柜', 'entry furniture', 'furniture', 'hallway furniture',
  ]),
  entryDecor: def('玄关装饰摆件', 'Entry ornament', 'decor', [
    '摆件', '装饰', '玄关摆件', '玄关小物', '玄关装饰摆件', 'ornament', 'decor',
  ]),
  entryItem: def('玄关小物', 'Entry item', 'item', [
    '玄关小物', '小物', '物品', '玄关物品', 'entry item', 'item', 'object',
  ]),
  bathFixture: def('浴室设施', 'Bathroom fixture', 'fixture', [
    '浴室设施', '卫浴设施', '浴室用品', '卫浴', '浴室设备', 'bathroom fixture', 'bath fixture',
    'bathroom furniture', 'plumbing fixture',
  ]),
  bathDecor: def('浴室装饰摆件', 'Bathroom ornament', 'decor', [
    '摆件', '装饰', '浴室摆件', '浴室装饰摆件', 'ornament', 'decor',
  ]),
  bathItem: def('浴室用品', 'Bathroom item', 'item', [
    '浴室用品', '洗漱用品', '卫浴用品', '浴室小物', 'bathroom item', 'bath accessory', 'toiletry',
  ]),
  miscItem: def('家居物品', 'Household item', 'item', [
    '物品', '家居物品', '家里东西', 'item', 'household item', 'object',
  ]),
};

/* ------------------------------------------------------------------ */
/*  锚点表：room -> [key, cx, cy, cz, sx, sy, sz, subs]                 */
/*  由 src/interior.js 坐标 + catalog_3.json（build_17, 237 项）核对生成。 */
/*  匹配：中心各轴 ≤ 0.12m、尺寸各轴 ≤ 0.06m；多个候选时取最近（中心距离 + */
/*  2×尺寸距离 + subs 不符罚分）。同标签的重复项（柠檬、茶杯、吊灯件等）共享锚点。 */
/* ------------------------------------------------------------------ */

const ANCHORS = {
  Living: [
    ['windowBench', 1.04, 1.35, -3.04, 5.88, 2.71, 0.81, 15], // LIV-01
    ['tvUnit', -1.66, 1.36, -1.08, 0.47, 2.71, 2.66, 20], // LIV-02
    ['book', -1.65, 0.49, -0.52, 0.35, 0.07, 0.28, 2], // LIV-03
    ['silverTray', -1.60, 0.54, -3.18, 0.29, 0.02, 0.29, 1], // LIV-04
    ['ceramicBowl', -1.66, 0.50, -1.86, 0.17, 0.08, 0.17, 1], // LIV-05
    ['tvScreen', -1.74, 1.20, -1.05, 0.00, 0.79, 1.43, 1], // LIV-06
    ['silverBall', -1.66, 0.60, -3.19, 0.12, 0.12, 0.12, 1], // LIV-07
    ['bronzeOrnament', -1.65, 0.56, -0.32, 0.10, 0.20, 0.10, 1], // LIV-08
    ['bronzeBall', -1.65, 0.69, -0.32, 0.09, 0.09, 0.09, 1], // LIV-09
    ['smallSilverOrnament', -1.50, 0.57, -3.13, 0.06, 0.06, 0.06, 1], // LIV-10
    ['bronzeVase', -1.44, 0.60, -3.24, 0.10, 0.17, 0.10, 1], // LIV-11
    ['clock', 0.35, 0.59, -2.79, 0.18, 0.10, 0.03, 1], // LIV-12
    ['book', 0.46, 0.76, 0.42, 0.32, 0.03, 0.27, 2], // LIV-13
    ['sofaConsole', 0.94, 0.37, 0.42, 1.28, 0.74, 0.35, 4], // LIV-14
    ['sofa', 0.88, 0.38, -0.75, 0.90, 0.75, 1.96, 18], // LIV-15
    ['woodenTray', 0.87, 0.75, 0.42, 0.34, 0.02, 0.23, 1], // LIV-16
    ['trayInsert', 0.87, 0.76, 0.42, 0.29, 0.01, 0.18, 1], // LIV-17
    ['darkBottle', 0.81, 0.86, 0.40, 0.07, 0.19, 0.07, 3], // LIV-21
    ['diffuserBottle', 0.93, 0.85, 0.45, 0.06, 0.16, 0.06, 3], // LIV-22
    ['reeds', 0.92, 0.98, 0.46, 0.02, 0.24, 0.05, 1], // LIV-23
    ['reeds', 0.93, 0.98, 0.46, 0.01, 0.24, 0.05, 1], // LIV-24
    ['reeds', 0.93, 0.98, 0.46, 0.01, 0.24, 0.05, 1], // LIV-25
    ['reeds', 0.94, 0.98, 0.46, 0.02, 0.24, 0.05, 1], // LIV-26
    ['tableLamp', 1.31, 0.84, 0.42, 0.23, 0.14, 0.24, 4], // LIV-27
    ['lampBase', 1.31, 0.76, 0.42, 0.22, 0.03, 0.22, 1], // LIV-28
    ['wallArt', 2.05, 1.66, 1.26, 0.97, 0.75, 0.06, 6], // LIV-29
    ['curtain', 3.74, 1.37, -3.30, 0.74, 2.69, 0.13, 2], // LIV-30
  ],
  Dining: [
    ['diningTable', 2.62, 0.38, -0.95, 0.83, 0.76, 1.95, 10], // DIN-04
    ['wineGlass', 2.44, 0.84, -1.49, 0.07, 0.17, 0.07, 3], // DIN-20
    ['wineGlass', 2.44, 0.84, -0.83, 0.07, 0.17, 0.07, 3], // DIN-21
    ['ceramicBowl', 2.50, 0.79, -1.06, 0.15, 0.05, 0.15, 1], // DIN-22
    ['wineGlass', 2.53, 0.84, -0.52, 0.07, 0.17, 0.07, 3], // DIN-23
    ['candleHolder', 2.56, 0.91, -1.27, 0.07, 0.29, 0.07, 3], // DIN-24
    ['flowerVase', 2.74, 1.11, -1.66, 0.41, 0.70, 0.36, 32], // DIN-25
    ['pendantRose', 2.62, 2.80, -0.20, 0.16, 0.03, 0.16, 1], // DIN-26
    ['pendantCord', 2.62, 2.41, -1.72, 0.13, 0.81, 0.13, 2], // DIN-27
    ['candleHolder', 2.62, 0.91, -1.42, 0.07, 0.29, 0.07, 3], // DIN-28
    ['pendantLight', 2.62, 1.99, -0.96, 0.06, 0.06, 1.53, 4], // DIN-29
    ['pendantCord', 2.62, 2.40, -0.22, 0.01, 0.80, 0.01, 1], // DIN-30
    ['wineGlass', 2.72, 0.84, -0.62, 0.07, 0.17, 0.07, 3], // DIN-31
    ['metalBall', 2.82, 0.92, -0.42, 0.23, 0.32, 0.23, 1], // DIN-32
    ['wineGlass', 2.80, 0.84, -1.49, 0.07, 0.17, 0.07, 3], // DIN-33
    ['wineGlass', 2.80, 0.84, -0.83, 0.07, 0.17, 0.07, 3], // DIN-34
    ['sideboard', 3.95, 0.54, 0.90, 0.39, 1.07, 0.94, 16], // DIN-53
    ['brassTray', 3.92, 0.81, 0.96, 0.24, 0.02, 0.17, 1], // DIN-54
    ['coffeeCup', 3.90, 0.84, 1.07, 0.08, 0.07, 0.08, 1], // DIN-55
    ['ceramicCup', 3.92, 0.85, 0.92, 0.06, 0.05, 0.06, 1], // DIN-56
    ['ceramicCup', 3.92, 0.85, 1.00, 0.06, 0.05, 0.06, 1], // DIN-57
    ['coffeeDripTray', 3.98, 0.83, 1.08, 0.15, 0.04, 0.16, 1], // DIN-58
    ['budVase', 3.98, 1.00, 0.55, 0.08, 0.40, 0.08, 8], // DIN-59
    ['coffeeKnob', 3.98, 1.06, 1.10, 0.06, 0.05, 0.06, 1], // DIN-60
    ['jarCeramic', 4.02, 0.91, 0.79, 0.13, 0.22, 0.13, 2], // DIN-61
    ['jarDark', 4.03, 0.88, 0.67, 0.12, 0.15, 0.12, 1], // DIN-62
    ['jarLidKnob', 4.03, 0.96, 0.67, 0.05, 0.05, 0.05, 1], // DIN-63
    ['wallArt', 4.07, 1.68, 0.90, 0.06, 0.87, 0.69, 6], // DIN-64
  ],
  Kitchen: [
    ['doorBeam', 4.20, 2.35, -2.13, 0.10, 0.10, 2.35, 1], // KIT-01
    ['doorPost', 4.20, 1.18, -3.23, 0.10, 2.36, 0.07, 1], // KIT-02
    ['doorPost', 4.20, 1.18, -1.02, 0.10, 2.36, 0.07, 1], // KIT-03
    ['kitchenCabinets', 5.31, 1.28, -2.25, 2.11, 2.56, 2.39, 72], // KIT-04
    ['dishSoapBottle', 4.34, 0.98, -3.35, 0.07, 0.17, 0.07, 1], // KIT-05
    ['sink', 4.62, 0.90, -3.14, 0.58, 0.01, 0.40, 1], // KIT-06
    ['soapPump', 4.34, 1.10, -3.35, 0.02, 0.07, 0.02, 1], // KIT-07
    ['sinkBasin', 4.62, 0.90, -3.14, 0.52, 0.01, 0.34, 1], // KIT-08
    ['cabinetLedStrip', 4.69, 1.54, -3.08, 0.64, 0.01, 0.04, 1], // KIT-09
    ['sinkDrain', 4.62, 0.91, -3.14, 0.46, 0.01, 0.28, 2], // KIT-10
    ['kitchenArt', 4.62, 1.62, -1.13, 0.45, 0.53, 0.06, 6], // KIT-11
    ['faucet', 4.62, 1.13, -3.23, 0.06, 0.46, 0.32, 2], // KIT-12
    ['faucetHandle', 4.73, 0.99, -3.36, 0.10, 0.08, 0.02, 1], // KIT-13
    ['kitchenPendant', 4.92, 2.19, -2.28, 0.21, 0.15, 0.21, 2], // KIT-14
    ['pendantRose', 4.92, 2.73, -2.28, 0.04, 0.03, 0.04, 1], // KIT-15
    ['spongeTray', 4.97, 0.91, -3.12, 0.15, 0.01, 0.20, 1], // KIT-16
    ['pendantCord', 4.92, 2.50, -2.28, 0.01, 0.48, 0.01, 1], // KIT-17
    ['yellowSponge', 4.97, 0.93, -3.16, 0.10, 0.03, 0.06, 1], // KIT-18
    ['scrubber', 4.97, 0.92, -3.07, 0.09, 0.02, 0.11, 1], // KIT-19
    ['hobRing', 5.25, 0.91, -3.00, 0.22, 0.00, 0.22, 1], // KIT-20
    ['stockPot', 5.25, 0.97, -3.21, 0.20, 0.12, 0.23, 3], // KIT-21
    ['hobRing', 5.25, 0.91, -3.20, 0.19, 0.00, 0.19, 1], // KIT-22
    ['hoodLight', 5.38, 1.63, -3.05, 0.46, 0.01, 0.04, 1], // KIT-23
    ['potLidKnob', 5.25, 1.04, -3.20, 0.05, 0.05, 0.05, 1], // KIT-24
    ['kitchenPendant', 5.48, 2.19, -2.28, 0.21, 0.15, 0.21, 2], // KIT-25
    ['fryingPan', 5.49, 0.93, -3.20, 0.23, 0.04, 0.23, 3], // KIT-26
    ['hobRing', 5.49, 0.91, -3.00, 0.17, 0.00, 0.17, 1], // KIT-27
    ['pendantRose', 5.48, 2.73, -2.28, 0.04, 0.03, 0.04, 1], // KIT-28
    ['pendantCord', 5.48, 2.50, -2.28, 0.01, 0.48, 0.01, 1], // KIT-29
    ['panHandle', 5.49, 0.96, -3.38, 0.03, 0.10, 0.23, 1], // KIT-30
    ['utensilCrock', 5.75, 0.97, -3.24, 0.10, 0.15, 0.10, 1], // KIT-31
    ['upperCabinetDoor', 6.07, 2.20, -2.84, 0.55, 0.62, 0.03, 1], // KIT-32
    ['tray', 6.07, 0.90, -2.58, 0.36, 0.12, 0.48, 3], // KIT-33
    ['fruitBowl', 6.02, 0.93, -2.20, 0.23, 0.06, 0.23, 1], // KIT-34
    ['lemon', 5.98, 0.97, -2.18, 0.07, 0.07, 0.07, 1], // KIT-35
    ['upperCabinetBacksplash', 6.14, 1.59, -1.52, 0.39, 1.36, 0.88, 6], // KIT-36
    ['lemon', 5.98, 1.00, -2.23, 0.07, 0.07, 0.07, 1], // KIT-37
    ['espressoCup', 5.98, 0.63, -2.77, 0.04, 0.07, 0.04, 1], // KIT-38
    ['kettleKnob', 6.03, 1.05, -2.65, 0.10, 0.11, 0.10, 2], // KIT-39
    ['cabinetLedHandles', 6.00, 1.89, -1.54, 0.04, 0.71, 0.77, 3], // KIT-40
    ['kettle', 6.06, 0.99, -2.52, 0.16, 0.17, 0.37, 7], // KIT-41
    ['lemon', 6.03, 1.00, -2.16, 0.07, 0.07, 0.07, 1], // KIT-42
    ['lemon', 6.04, 0.97, -2.24, 0.07, 0.07, 0.07, 1], // KIT-43
    ['lemon', 6.07, 0.97, -2.20, 0.07, 0.07, 0.07, 1], // KIT-44
    ['cuttingBoard', 6.20, 0.91, -1.80, 0.28, 0.02, 0.39, 1], // KIT-45
    ['canisterCeramic', 6.20, 1.01, -2.25, 0.14, 0.23, 0.14, 2], // KIT-46
    ['canisterDark', 6.20, 0.97, -2.12, 0.12, 0.14, 0.12, 1], // KIT-47
    ['budVase', 6.23, 1.08, -1.24, 0.09, 0.35, 0.08, 8], // KIT-48
  ],
  MasterBedroom: [
    ['curtain', -6.25, 1.23, 2.09, 0.07, 2.37, 1.56, 1], // MBR-01
    ['nightstand', -6.06, 0.25, 3.09, 0.42, 0.50, 0.47, 10], // MBR-02
    ['tableLamp', -6.06, 0.73, 3.11, 0.23, 0.22, 0.23, 3], // MBR-03
    ['lampBase', -6.06, 0.51, 3.11, 0.11, 0.02, 0.11, 1], // MBR-04
    ['lampBody', -6.06, 0.57, 3.11, 0.08, 0.11, 0.08, 1], // MBR-05
    ['bed', -4.95, 0.55, 2.35, 1.86, 1.11, 2.01, 13], // MBR-06
    ['wallArt', -5.05, 1.62, 0.30, 1.16, 0.83, 0.06, 6], // MBR-08
    ['nightstand', -3.81, 0.25, 3.09, 0.42, 0.50, 0.47, 10], // MBR-12
    ['tableLamp', -3.81, 0.73, 3.11, 0.23, 0.22, 0.23, 3], // MBR-13
    ['lampBase', -3.81, 0.51, 3.11, 0.11, 0.02, 0.11, 1], // MBR-14
    ['lampBody', -3.81, 0.57, 3.11, 0.08, 0.11, 0.08, 1], // MBR-15
    ['rubberPlant', -3.32, 0.71, 3.09, 0.30, 1.41, 0.40, 19], // MBR-16
    ['dresser', -2.71, 0.40, 3.08, 0.68, 0.79, 0.45, 10], // MBR-17
    ['mirror', -2.71, 1.66, 3.26, 0.67, 0.79, 0.05, 3], // MBR-18
    ['tableLamp', -2.93, 1.04, 3.11, 0.23, 0.22, 0.23, 3], // MBR-19
    ['lampBaseStem', -2.93, 0.87, 3.11, 0.11, 0.13, 0.11, 2], // MBR-20
    ['book', -2.64, 0.84, 3.10, 0.33, 0.06, 0.25, 2], // MBR-21
    ['wardrobe', -2.02, 1.15, 3.02, 0.65, 2.29, 0.70, 9], // MBR-22
  ],
  Bedroom1: [
    ['curtain', -5.73, 1.25, -1.46, 0.07, 2.41, 2.55, 1], // BR1-01
    ['wallArt', -5.15, 1.60, -0.09, 1.05, 0.77, 0.06, 6], // BR1-02
    ['rubberPlant', -5.47, 0.73, -0.80, 0.33, 1.46, 0.49, 19], // BR1-03
    ['dresser', -5.14, 0.40, -0.18, 0.74, 0.79, 0.45, 10], // BR1-04
    ['tableLamp', -5.37, 1.04, -0.13, 0.22, 0.21, 0.22, 3], // BR1-05
    ['lampBaseStem', -5.37, 0.87, -0.13, 0.11, 0.13, 0.11, 2], // BR1-06
    ['nightstand', -5.05, 0.25, -2.58, 0.42, 0.50, 0.47, 10], // BR1-07
    ['book', -5.02, 0.86, -0.17, 0.34, 0.09, 0.30, 2], // BR1-08
    ['tableLamp', -5.05, 0.73, -2.60, 0.22, 0.21, 0.22, 3], // BR1-09
    ['rug', -4.04, 0.01, -1.62, 2.15, 1.75, 0.02, 1], // BR1-10
    ['lampBase', -5.05, 0.51, -2.60, 0.11, 0.02, 0.11, 1], // BR1-11
    ['lampBody', -5.05, 0.57, -2.60, 0.08, 0.11, 0.08, 1], // BR1-12
    ['bed', -4.05, 0.55, -1.83, 1.56, 1.11, 1.96, 13], // BR1-13
    ['curtain', -3.80, 1.28, -2.83, 1.66, 2.47, 0.06, 1], // BR1-15
    ['nightstand', -3.05, 0.25, -2.58, 0.42, 0.50, 0.47, 10], // BR1-19
    ['tableLamp', -3.05, 0.73, -2.60, 0.22, 0.21, 0.22, 3], // BR1-20
    ['lampBase', -3.05, 0.51, -2.60, 0.11, 0.02, 0.11, 1], // BR1-21
    ['lampBody', -3.05, 0.57, -2.60, 0.08, 0.11, 0.08, 1], // BR1-22
    ['wardrobe', -2.25, 1.16, -1.75, 0.60, 2.31, 1.77, 15], // BR1-23
  ],
  Bedroom2: [
    ['rug', 5.02, 0.01, 3.02, 1.60, 1.85, 0.02, 1], // BR2-01
    ['snakePlant', 4.44, 0.41, 4.01, 0.30, 0.82, 0.31, 14], // BR2-02
    ['bed', 5.92, 0.55, 3.13, 1.41, 1.11, 1.96, 13], // BR2-03
    ['wallArt', 5.92, 1.73, 4.06, 1.03, 0.77, 0.06, 6], // BR2-05
    ['wardrobe', 6.70, 1.16, 1.77, 0.84, 2.31, 0.64, 9], // BR2-09
    ['nightstand', 6.82, 0.25, 3.88, 0.42, 0.50, 0.47, 10], // BR2-10
    ['tableLamp', 6.82, 0.72, 3.90, 0.22, 0.21, 0.22, 3], // BR2-11
    ['lampBaseStem', 6.82, 0.56, 3.90, 0.11, 0.13, 0.11, 2], // BR2-12
    ['curtain', 7.13, 1.23, 2.83, 0.06, 2.37, 1.34, 1], // BR2-13
  ],
  Entry: [
    ['shoeCabinet', 2.66, 0.65, 2.82, 0.38, 1.30, 0.98, 32], // ENT-01
    ['mirror', 2.51, 1.68, 2.82, 0.05, 0.83, 0.63, 3], // ENT-02
    ['fiddlePlant', 2.76, 1.18, 3.69, 0.39, 2.36, 0.60, 29], // ENT-03
    ['entryBench', 4.00, 0.26, 1.97, 0.26, 0.51, 0.88, 8], // ENT-04
    ['toteBag', 4.10, 1.36, 1.72, 0.09, 0.34, 0.30, 1], // ENT-05
    ['coat', 4.09, 1.35, 2.14, 0.08, 0.64, 0.36, 2], // ENT-06
    ['bagHandle', 4.09, 1.59, 1.72, 0.04, 0.12, 0.19, 1], // ENT-07
  ],
  MasterBath: [
    ['showerTray', -1.23, 0.02, 2.96, 0.86, 0.04, 0.80, 1], // MBA-01
    ['showerMixer', -1.60, 1.06, 2.99, 0.08, 0.12, 0.19, 2], // MBA-02
    ['showerRiser', -1.60, 1.60, 2.96, 0.02, 1.10, 0.02, 1], // MBA-03
    ['showerArm', -1.52, 2.13, 2.96, 0.17, 0.02, 0.02, 1], // MBA-04
    ['rainShowerHead', -1.44, 2.13, 2.96, 0.21, 0.02, 0.21, 1], // MBA-05
    ['stool', -1.36, 0.19, 2.28, 0.32, 0.38, 0.32, 5], // MBA-06
    ['shampooBottle', -0.97, 0.12, 3.23, 0.16, 0.16, 0.15, 2], // MBA-07
    ['pumpHead', -0.92, 0.21, 3.27, 0.02, 0.03, 0.02, 1], // MBA-08
    ['bodyWashBottle', -0.83, 0.11, 3.21, 0.05, 0.13, 0.06, 1], // MBA-09
    ['showerGlass', -0.80, 1.05, 3.13, 0.02, 1.99, 0.48, 3], // MBA-10
    ['vanity', -0.13, 0.88, 1.71, 0.90, 0.92, 0.52, 16], // MBA-11
    ['mirror', -0.13, 1.61, 1.50, 0.81, 0.75, 0.05, 3], // MBA-12
    ['toilet', -0.15, 0.43, 3.04, 0.40, 0.87, 0.62, 7], // MBA-13
    ['towel', 0.42, 0.98, 2.02, 0.10, 0.67, 0.54, 5], // MBA-14
  ],
  GuestBath: [
    ['toilet', 1.02, 0.43, 3.04, 0.40, 0.87, 0.62, 7], // GBA-01
    ['vanity', 1.40, 0.88, 1.71, 0.90, 0.92, 0.52, 16], // GBA-02
    ['mirror', 1.40, 1.61, 1.50, 0.81, 0.75, 0.05, 3], // GBA-03
    ['showerGlass', 1.77, 1.05, 2.74, 0.52, 1.99, 0.30, 6], // GBA-04
    ['showerTray', 1.93, 0.05, 2.98, 0.82, 0.09, 0.76, 4], // GBA-05
    ['shelf', 1.68, 1.20, 3.26, 0.30, 0.02, 0.16, 1], // GBA-06
    ['shelf', 1.68, 0.86, 3.26, 0.30, 0.02, 0.16, 1], // GBA-07
    ['smallPlant', 1.64, 1.32, 3.25, 0.14, 0.05, 0.12, 6], // GBA-08
    ['rainShowerHead', 1.93, 2.13, 3.54, 0.21, 0.02, 0.21, 1], // GBA-09
    ['showerMixer', 1.96, 1.06, 3.38, 0.19, 0.12, 0.08, 2], // GBA-10
    ['showerRiser', 1.93, 1.60, 3.38, 0.02, 1.10, 0.02, 1], // GBA-11
    ['showerArm', 1.93, 2.13, 3.46, 0.02, 0.02, 0.17, 1], // GBA-12
    ['shampooBottle', 2.16, 0.10, 3.10, 0.18, 0.13, 0.10, 2], // GBA-13
    ['bodyWashBottle', 2.20, 0.12, 3.22, 0.06, 0.15, 0.06, 1], // GBA-14
    ['pumpHead', 2.20, 0.21, 3.22, 0.02, 0.03, 0.02, 1], // GBA-15
    ['towel', 2.32, 1.00, 2.13, 0.10, 0.62, 0.52, 5], // GBA-16
  ],
};

/* 锚点容差 */
const CENTER_TOL = 0.12;   // m, 中心各轴容差（宣告范围 0.08–0.15）
const SIZE_TOL = 0.06;     // m, 尺寸各轴容差
const SUBS_PENALTY = 0.35; // 子块数不同时的罚分（m 当量）

/* ------------------------------------------------------------------ */
/*  输入归一化                                                          */
/* ------------------------------------------------------------------ */

function toVec3(v) {
  if (Array.isArray(v)) return { x: Number(v[0]), y: Number(v[1]), z: Number(v[2]) };
  if (v && typeof v === 'object') return { x: Number(v.x), y: Number(v.y), z: Number(v.z) };
  return null;
}

function finite(v, d = 0) {
  return Number.isFinite(v) ? v : d;
}

function readCluster(c) {
  const a = c && typeof c === 'object' ? c : {};
  const center = toVec3(a.center);
  const boxMin = a.box && toVec3(a.box.min);
  const boxMax = a.box && toVec3(a.box.max);
  let size = toVec3(a.size);
  let ctr = center;
  if ((!size || (size.x === 0 && size.y === 0 && size.z === 0)) && boxMin && boxMax) {
    size = { x: boxMax.x - boxMin.x, y: boxMax.y - boxMin.y, z: boxMax.z - boxMin.z };
  }
  if (!ctr && boxMin && boxMax) {
    ctr = { x: (boxMin.x + boxMax.x) / 2, y: (boxMin.y + boxMax.y) / 2, z: (boxMin.z + boxMax.z) / 2 };
  }
  if (!size) size = { x: 0, y: 0, z: 0 };
  if (!ctr) ctr = { x: 0, y: 0, z: 0 };
  const sx = finite(size.x), sy = finite(size.y), sz = finite(size.z);
  const x = finite(ctr.x), y = finite(ctr.y), z = finite(ctr.z);
  const minY = boxMin ? finite(boxMin.y, y - sy / 2) : finite(a.minY, y - sy / 2);
  const maxY = boxMax ? finite(boxMax.y, y + sy / 2) : y + sy / 2;
  let subs = 0;
  if (Number.isFinite(a.subs)) subs = a.subs;
  else if (Array.isArray(a.subBoxes)) subs = a.subBoxes.length;
  else if (Number.isFinite(a.atoms)) subs = a.atoms;
  else if (Array.isArray(a.atoms)) subs = a.atoms.length;
  return {
    room: typeof a.room === 'string' ? a.room : '',
    x, y, z, sx, sy, sz, minY, maxY,
    hmax: Math.max(sx, sz), hmin: Math.min(sx, sz),
    subs,
    kind: a.kind || null,
    hint: a.hint && typeof a.hint === 'object' ? a.hint : null,
    raw: a,
  };
}

/* ------------------------------------------------------------------ */
/*  规则 1：kind 优先                                                   */
/* ------------------------------------------------------------------ */

function kindLabel(ctx) {
  const k = ctx.kind;
  if (k === 'diningChair') return L.diningChair;
  if (k === 'cushion' || k === 'pillow') {
    const base = k === 'pillow' ? L.pillowFallback : L.cushionFallback;
    const hint = ctx.hint;
    if (hint && typeof hint.name === 'string' && hint.name) {
      const nameEn = typeof hint.nameEn === 'string' && hint.nameEn ? hint.nameEn : base.nameEn;
      return {
        name: hint.name,
        nameEn,
        category: base.category,
        aliases: [...new Set([hint.name, nameEn, base.name, base.nameEn, ...base.aliases,
          ...(Array.isArray(hint.aliases) ? hint.aliases : [])].filter(Boolean))],
      };
    }
    return base;
  }
  return null;
}

/* 注：cushionFallback / pillowFallback 在 L 定义之后追加（保持 L 对象字面量整洁） */
L.cushionFallback = def('抱枕', 'Cushion', 'cushion', [
  '抱枕', '靠垫', '靠枕', '靠背垫', '软垫', 'cushion', 'throw pillow', 'decorative cushion',
]);
L.pillowFallback = def('白色枕头', 'White bed pillow', 'pillow', [
  '枕头', '白色枕头', '白枕头', '床枕', '枕芯', 'pillow', 'bed pillow', 'white pillow',
]);

/* ------------------------------------------------------------------ */
/*  规则 2：房间锚点（位置 + 尺寸 + 子块数最近邻）                       */
/* ------------------------------------------------------------------ */

function anchorLabel(ctx) {
  const list = ANCHORS[ctx.room];
  if (!list || !list.length) return null;
  let best = null;
  for (let i = 0; i < list.length; i++) {
    const a = list[i];
    const key = a[0];
    const dx = Math.abs(ctx.x - a[1]);
    const dy = Math.abs(ctx.y - a[2]);
    const dz = Math.abs(ctx.z - a[3]);
    const cd = Math.max(dx, dy, dz);
    if (cd > CENTER_TOL) continue;
    const ddx = Math.abs(ctx.sx - a[4]);
    const ddy = Math.abs(ctx.sy - a[5]);
    const ddz = Math.abs(ctx.sz - a[6]);
    const sd = Math.max(ddx, ddy, ddz);
    if (sd > SIZE_TOL) continue;
    const subs = a[7];
    let score = cd + 2 * sd;
    if (subs > 0 && ctx.subs > 0 && ctx.subs !== subs) score += SUBS_PENALTY;
    // 子块数完全一致时给一点优先，避免同位置同尺寸的不同零件被抢走
    if (subs > 0 && ctx.subs > 0 && ctx.subs === subs) score -= 0.002;
    if (!best || score < best.score) best = { key, score };
  }
  return best ? (L[best.key] || null) : null;
}

/* ------------------------------------------------------------------ */
/*  规则 3：餐桌面上的重复餐具（按尺寸与左右半桌分类）                   */
/*  垫盘 Ø0.22 / 餐盘 Ø0.17 / 餐巾 0.11×0.07 / 刀叉 0.01×0.16           */
/* ------------------------------------------------------------------ */

function diningTablewareLabel(ctx) {
  if (ctx.room !== 'Dining') return null;
  // 餐桌台面范围（桌面中心 2.62,-0.95，桌面 0.83×1.95，顶面 y≈0.76）
  if (ctx.x < 2.10 || ctx.x > 3.15 || ctx.z < -2.05 || ctx.z > 0.10) return null;
  if (ctx.y < 0.70 || ctx.y > 0.87) return null;
  const { sx, sy, sz, hmax, hmin } = ctx;
  // 刀叉：细长（短边 < 3.5cm，长边 > 12cm），几乎无厚度
  if (hmin < 0.035 && hmax > 0.12 && sy <= 0.03) {
    return ctx.x < 2.62 ? L.fork : L.knife;
  }
  // 小碗等有高度的物件（餐盘/垫盘/餐巾都 ≤ 1.2cm 厚）
  if (sy >= 0.03 && hmax <= 0.16) return L.ceramicBowl;
  // 垫盘：直径 ≥ 19.5cm
  if (hmax >= 0.195) return L.charger;
  // 餐盘：直径 14.5–19.5cm
  if (hmax >= 0.145) return L.dinnerPlate;
  // 餐巾：折叠布巾（约 11×7cm，薄）
  if (hmax < 0.145 && sy <= 0.03) return L.napkin;
  return null;
}

/* ------------------------------------------------------------------ */
/*  规则 4：房间兜底                                                    */
/* ------------------------------------------------------------------ */

function fallbackLabel(ctx) {
  const { room, x, y, sx, sy, sz, hmax } = ctx;
  switch (room) {
    case 'Living':
      if (hmax > 0.9 || sy > 1.2 || y > 1.6) return L.livingFurniture;
      if (y > 0.62) return L.livingOrnament;
      if (sy < 0.12 && hmax < 0.28) return L.livingItem;
      return L.livingFloorItem;
    case 'Dining':
      if (y > 1.7) return L.diningDecor;
      if (y > 0.66 && Math.abs(x - 2.62) < 1.2 && Math.abs(ctx.z + 0.95) < 1.3) return L.diningTabletop;
      if (y > 1.05) return L.diningDecor;
      return L.diningFloorItem;
    case 'Kitchen':
      if (sy > 0.55 || hmax > 0.85) return L.kitchenFixture;
      if (y > 1.55) return L.kitchenItem;
      return L.kitchenItem;
    case 'MasterBedroom':
    case 'Bedroom1':
    case 'Bedroom2':
      if (sy > 1.5 && hmax > 0.55) return L.bedroomFurniture;
      if (y > 1.0 || (sy >= 0.18 && y > 0.6)) return L.bedroomDecor;
      return L.bedroomItem;
    case 'Entry':
      if (sy > 0.55 || hmax > 0.6) return L.entryFurniture;
      if (y > 0.9) return L.entryDecor;
      return L.entryItem;
    case 'MasterBath':
    case 'GuestBath':
      if (sy > 0.5 || hmax > 0.5) return L.bathFixture;
      if (y > 0.8) return L.bathDecor;
      return L.bathItem;
    default:
      return L.miscItem;
  }
}

/* ------------------------------------------------------------------ */
/*  对外接口                                                            */
/* ------------------------------------------------------------------ */

function cloneLabel(lab) {
  return {
    name: lab.name,
    nameEn: lab.nameEn,
    aliases: [...new Set([lab.name, lab.nameEn, ...(lab.aliases || [])].filter(Boolean))],
    category: lab.category,
  };
}

/**
 * 详细版：额外返回 source（'kind' | 'anchor' | 'tableware' | 'fallback'）与 key。
 * 供测试/报告统计使用；physics.js 只用 semanticLabel 即可。
 */
export function semanticLabelWithSource(c) {
  const ctx = readCluster(c);
  let lab = kindLabel(ctx);
  if (lab) return { ...cloneLabel(lab), source: 'kind', matchedKey: ctx.kind || '' };
  lab = anchorLabel(ctx);
  if (lab) return { ...cloneLabel(lab), source: 'anchor', matchedKey: '' };
  lab = diningTablewareLabel(ctx);
  if (lab) return { ...cloneLabel(lab), source: 'tableware', matchedKey: '' };
  lab = fallbackLabel(ctx);
  return { ...cloneLabel(lab), source: 'fallback', matchedKey: '' };
}

/**
 * 语义命名入口。
 * @param {object} c physics cluster（只读；字段 room/center/box/size/kind/subs 等）
 * @returns {{name:string,nameEn:string,aliases:string[],category:string}}
 */
export function semanticLabel(c) {
  const { name, nameEn, aliases, category } = semanticLabelWithSource(c);
  return { name, nameEn, aliases, category };
}

export default semanticLabel;
