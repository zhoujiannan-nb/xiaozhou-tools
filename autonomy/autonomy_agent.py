#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Model-autonomous robot loop for robot_home_sim.

This is NOT a task script.  It has no route, no waypoints, no planner, no
fetch/grasp engine and no action fallback.  It only:
  * opens the real simulator page in a real (visible) Chrome window,
  * captures six camera directions from the simulator,
  * sends task + structured brief + telemetry + six images to Qwen4,
  * executes the raw low-level key action the model wrote,
  * applies the model's own NOTE/SET commands to the spatial brief,
  * records every prompt, image, raw response, telemetry and action.

Read AUTONOMY.md before changing anything here.
"""
import argparse
import base64
import io
import json
import math
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
TZ = timezone(timedelta(hours=8))
MODEL_ID = os.environ.get("STRATA_MODEL", "qwen4-35b-a3b-compact")
BASE_URL = os.environ.get("STRATA_BASE_URL", "http://127.0.0.1:18080/v1").rstrip("/")
API_KEY = os.environ.get("STRATA_API_KEY", "")
TEMPERATURE = float(os.environ.get("STRATA_TEMPERATURE", "0") or 0)
TOP_P = float(os.environ.get("STRATA_TOP_P", "0.95") or 0.95)

KEY_MAP = {
    "W": "KeyW", "A": "KeyA", "S": "KeyS", "D": "KeyD",
    "Q": "KeyQ", "E": "KeyE", "R": "KeyR", "F": "KeyF",
    "J": "KeyJ", "K": "KeyK", "Z": "KeyZ", "X": "KeyX",
    "T": "KeyT", "G": "KeyG", "H": "KeyH", "SPACE": "Space",
    "1": "Digit1", "2": "Digit2", "3": "Digit3",
    "4": "Digit4", "5": "Digit5", "6": "Digit6",
}
JOINT_NAMES = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]
DIR_CAMS = [
    ("front", "前视（机器人正前方，平视）", 0, 38),
    ("left", "左视（机器人左侧）", 90, 38),
    ("right", "右视（机器人右侧）", -90, 38),
    ("rear", "后视（机器人后方）", 180, 38),
]
CAM_ORDER = ["front", "left", "right", "rear", "arm", "overview", "top", "zoomit", "zoomtop", "wrist"]

CLEAN_CSS = (
    "body > *:not(#app):not(script):not(style):not(link){display:none !important;}"
)

SYSTEM_PROMPT = """你是 LENEO L-01 单臂移动操作机器人的唯一决策者。你通过多方向摄像头看真实物理仿真，自己维护结构化空间简报，并自己输出底层按键动作完成用户任务。

硬性要求：没有脚本路线、没有自动规划、没有自动取物、没有夹持辅助、没有安全兜底。每一步的方向、时长、关节和夹爪操作都必须由你自己决定；执行器只会按你写的键和毫秒数真实按键。

【控制键】每轮只执行一个动作；按下时长为你写的毫秒数。
- W / S：底盘沿机器人“自己的前方 / 后方”走，0.45 m/s（800ms 约移动 0.33m，起停有加减速，以遥测为准）。W 的前进方向就是当前 heading_deg 指向的罗盘方向；S 是它的反方向。
- A / D：让机器人原地左转 / 右转（只改变朝向、不产生位移），1.65 rad/s ≈ 94.5°/s（A 左转使 heading_deg 减小；D 右转使 heading_deg 增大；800ms 约转 70°，以遥测为准）
- Q / E：升降台上升 / 下降，0.25 m/s；R / F：升降 +1cm / -1cm 微调
- 1~6：选择关节（1 shoulder_pan, 2 shoulder_lift, 3 elbow_flex, 4 wrist_flex, 5 wrist_roll, 6 gripper）
- J / K：所选关节角度增加 / 减少，1.8 rad/s ≈ 103°/s；选 6 后 J 张开夹爪、K 闭合夹爪
- H：机械臂回 HOME、升降归零、底盘停止；Space：刹车
- Z/X/T/G 是机载云台观察键；本任务每一步已自动给你九路画面，通常不需要用它们。

【极其重要：按键是机器人本体方向，不是地图/画面方向】W/S/A/D 永远相对机器人当前朝向，不是 top 图上的上/下/左/右。不要以为 S=地图向南、D=地图向东。
- 例：heading=90（朝东）时，W=向东，S=向西，A=左转向北（heading 减小），D=右转向南（heading 增大）。
- 例：heading=180（朝南）时，W=向南，S=向北，A=左转向东（heading 减小到 135），D=右转向西（heading 增大到 225）。
- 所以“想向南走”不能直接按 S，必须先确认 heading≈180（南），再按 W。若 heading 不是 180，就先用 A 或 D 转到 180 左右，再按 W。
- A/D 不改变位置。每步后都看遥测 heading_deg 与位移，确认自己是否真的朝想要的方向移动；如果朝反了，不要再重复同一个键。

夹爪遥测：gripper_rad 张开≈1.57，闭合≈0.52；夹持成功显示 holding=<物品名>。夹爪必须在真实空间里套住物品并闭合才会夹住；不存在磁吸、半径吸附或自动对准。松开夹爪：选 6，按 J 让夹爪张开超过约 1.0 弧度，物品会落到下方表面。

【坐标系与朝向】x 向东、z 向南（米）。朝向只以遥测 heading_deg 为准（罗盘：0=北，90=东，180=南，270=西；facing 是文字方向）。D 是右转，使 heading_deg 增大；A 是左转，使 heading_deg 减小；转速约 94.5°/秒。要从当前朝向转到目标罗盘方向 B，先算 diff=(B-heading_deg+540)%360-180；diff>0 用 D（右转），diff<0 用 A（左转），毫秒≈|diff|/0.0945（以执行后的新遥测为准）。
坐标换算（只用遥测与已知坐标，自己算）：从当前位置 (x,z) 到目标 (tx,tz)，dx=tx-x（+东），dz=tz-z（+南）；目标罗盘方向 B=(atan2(dx, -dz) 的度数+360)%360（北0/东90/南180/西270）。距离≈sqrt(dx²+dz²)；前进毫秒≈距离/0.45×1000，但起步/碰撞会少走，必须以每步遥测为准，别一次冲太远。
楼层：apt=4F 公寓，street=1F 街面。tip_world 是夹爪中心的世界坐标；tip_height_above_floor_m 是夹爪中心离地高度（米）；tip_local 是相对底盘的偏移（x=左，y=上，z=前）。joints_deg 给出六个关节当前角度。简报里物品的 y 是物品**中心**离地高度（不是桌面高度）：4F 世界的 y = 9.0 + 离地高度；例如红酒杯中心约离地 0.84m（世界 y≈9.84m），而桌面约 0.76m。夹爪中心要套住杯身，tip_height_above_floor_m 应到杯身中心附近（约 0.84m），停在 0.76m 只是和桌面齐平、通常还夹不到。

【十路摄像头】每步同一时刻的图，按顺序附在文字后，每张图前的标签会写出该相机当时朝哪个罗盘方向：
- front 前视 = 当前 heading 方向；left 左视 = heading-90°；right 右视 = heading+90°；rear 后视 = heading+180°。若目标主要出现在 RIGHT 画面，说明目标在你右侧，应该用 D 右转；若在 LEFT 画面，应该用 A 左转；不要弄反。
- arm 是第三人称机械臂工作相机（在机器人侧后方看夹爪与工作区），不是机器人前进方向；不要用 arm 画面判断前进左右。它最适合看夹爪是否对准/套住目标。
- wrist 是装在夹爪上的真实腕部相机，沿夹爪朝前的方向看；画面里会看到夹爪和它正前方的东西。它最适合在最后靠近物品时判断夹爪是否对准、物品是否到了夹爪前方/两指之间。wrist 画面随手臂姿态一起转动，不是机器人前进方向，不要用 wrist 判断底盘该往哪边开。
- overview 是全屋俯视总览，适合确认自己在哪个房间、房间大致方位。地面上叠了一层通用 1m 网格（只是尺子，不是路线/标记）：线条位于整数世界坐标 x、z 米处，配合遥测里自己的 (x,z) 可粗略估出房间/门洞/家具的坐标；被家具或墙挡住的地方线会看不见。
- top 是近距俯视（机器人居中，画面上=北(-z)、下=南(+z)、右=东(+x)、左=西(-x)），能看清机器人周围几米内的桌子/椅子/家具轮廓和空隙（±约2.4m 高、±约3.2m 宽），最适合判断哪边被挡、哪边能绕行。地面同样叠了 1m 网格（整数 x、z 米线，只是尺子）：可数出自己离哪面墙/哪件家具几米，以及哪一侧是连续空地。它是摄像头画面，不是地图，没有路线标记；方向请自己结合坐标与 heading 判断。记住 top 图是固定北朝上，而 W/S/A/D 是机器人本体的前后左右，两者不要混用。
- zoomit 是随夹爪移动的近距斜俯视相机（装在夹爪中心上方约 0.70m、往南约 0.80m 处，向北下方看；画面中央对着夹爪中心）。画面方向固定：上=北(-z)、下=南(+z)、右=东(+x)、左=西(-x)，近大远小；它不是机器人前方。它比 top 更近，能看清夹爪两指、桌上的红色高脚杯/餐盘/烛台/碗的三维轮廓（红杯的杯身、细脚、底座在斜视里更立体），适合看两指与杯身的立体关系与高度。注意它是斜视：画面上下（南北）方向比左右（东西）压缩，所以上下方向一格看起来比左右窄，但仍是 10cm；精确高度以 tip_height_above_floor_m 与 arm 相机为准。画面还叠加了一层通用米制网格（只是尺子，不是目标检测/标记）：网格平面在夹爪中心高度、随夹爪移动，青色十字（带小圆圈）=夹爪中心、画在最上层不会被夹爪挡住；深色线每格 10cm，浅灰细线每 5cm 一条；横向左右对应世界东西(x)，纵向上下对应世界南北(z)。当手臂在桌面以下时，zoomit 会被桌面挡住、看不到夹爪，这是正常的；请先用 arm/top 把手臂抬到桌面上方，再用 zoomit/zoomtop 网格对位。
- zoomtop 是随夹爪移动的近垂直俯视相机（在夹爪中心上方约 0.95m、略偏南 0.04m，几乎垂直向下看；画面中央对着夹爪中心）。方向同样固定：上=北(-z)、下=南(+z)、右=东(+x)、左=西(-x)；它不是机器人前方。它和 zoomit 用同一套 10cm/5cm 网格与青色十字，但因为几乎垂直俯视，网格在画面上基本是正方形、没有斜视的南北压缩——**读“杯心在十字以东/西几格、以南/北几格”的定量偏移时优先看 zoomtop，用 zoomit/arm/wrist 看两指与杯身的立体关系与高度**。当 tip_height≈0.84m（杯身高度）时，可直接读最近红酒杯杯身中心在十字以东/西、以南/北各偏多少：偏南/偏下给 shoulder_pan 增大 pan（朝东时 J），偏北/偏上给 K；注意 pan 是划弧，会同时改变东西与南北，按上面的 pan 弧线常识小步调。当手臂在桌面以下时 zoomtop 也会被桌面挡住。
- 怎么把 zoomit 和肩部摆动对应起来：先看遥测 heading。若机器人朝东（heading≈90，面对餐桌），J 让手臂向底盘右侧（南，画面下方）摆、K 向左侧（北，画面上方）摆；若朝北（heading≈0），J 向右侧=东（画面右）、K 向左侧=西（画面左）；其它朝向同理。画面上杯子相对夹爪中心偏右（东）或偏左（西），说明水平伸得不够/太远或站位偏了：偏东可再伸肘或短按 W 贴近，偏西可收肘或 S 后退。判断水平是否对准，以 zoomit 里“夹爪两指能否环住杯身”为准，不要只凭 arm 图的立体印象。
- 四向机载画面适合看路、门、家具和障碍。不要凭空猜测，用画面核对；画面与坐标冲突时，先在简报里记下你的判断。

【卡住时怎么办（通用操作常识）】如果 W 后实际位移明显小于“无阻挡大致距离”，说明前方被家具/餐椅挡住。不要一直原地转向消耗步数：可以先 S 后退一小段离开障碍，再结合 top 图与四向画面，转向有空间的一侧绕开，走到较开阔处再重新朝目标方向前进。top 图上机器人周围没有家具的浅色地面就是可走的空地。

【目标外观：红酒杯】本任务的红酒杯是**深红色玻璃高脚杯**：深红/宝石红的圆弧杯身（在白桌面上非常醒目）、同色细长杯脚和圆形底座，摆在餐桌各餐位/餐盘旁边。桌上还有几样容易混淆的东西：黄铜色圆盘 + 白色细长蜡烛的**烛台**、深色陶瓷碗、白色大花瓶、黑色餐垫；这些都不是红酒杯，不要误抓。认准“红色杯身 + 细脚 + 圆底座”的高脚杯，不要抓成烛台或碗。桌上有好几只红酒杯，拿任意一只符合描述的都行。

【初始位置】你一开始就在餐桌西侧、面朝东（heading≈90），正前方约 0.4~0.6m 就是餐桌和最近（也是臂展内够得到）的红色高脚杯；不用先绕桌子去找，先在原地展开手臂试取。取到杯子之前不要退到更远处：起步位置到最近杯子的距离已经在臂展内，后退会让它超出臂展。在桌面上方的 zoomit 里，这只最近的杯子看起来最大、离夹爪中心最近；更靠画面上方/远处、看起来更小的杯子超出臂展。

【够桌上的东西时】餐椅挡在正前方不等于够不到：如果 arm/zoomit/top 画面显示桌上某只红色高脚杯就在你前方约一臂距离内，先原地用机械臂尝试（看 tip_world、tip_height_above_floor_m、arm/zoomit 画面），不要一看到 front 贴着餐椅背就立刻 S 后退绕行；绕到桌子的另一侧或更远处通常不会更近。优先在桌边挑一只在正前方、约 0.55~0.60m 臂展内、附近没有烛台/碗/花瓶挡住的红色高脚杯。如果夹爪与目标在 x,z 上还差 0.1~0.3m，而 range front 仍 >0.34m，先短按 W 再贴近一点：底座更近，手臂不用伸到极限。若已经贴桌、手臂也伸到接近最长，而夹爪与目标仍差 0.08m 以上或目标在侧面，不要再绕到桌子南端/远端去够桌面中部；先转向并沿桌边前后移动一小段，对准另一只正前方的杯子更实际。

【不要急着绕开餐椅】只要当前位置正前方约 0.6m 内有一只红色高脚杯，就先留下按取杯流程尝试；front 0.33~0.40 说明底座已贴桌/椅，不代表手臂够不到桌上的东西。沿着桌边移动换位置时，每次 W/S 只用约 600~1000ms（约 0.27~0.45m），看遥测和 top/zoomit 再决定下一步；不要一次 W 约 2000ms 冲过目标站到桌子南端。餐桌长边南北向，从桌子南端/东端去够桌面中部会超出臂展；应沿桌西侧停在正对某只杯子的位置，让夹爪的 x,z 能与杯心重合。

【取杯对位的通用常识】夹爪要夹的是红色杯身（圆球部分），不是杯脚/底座，也不是旁边的烛台。
- 高度：杯身中心约离地 0.84m。手臂完全伸直并抬高后，tip 常在 0.90~0.94m，比杯身中心高约 0.1m；这时用 E 下降约 350~450ms（0.25m/s，约 0.09~0.11m）把 tip_height_above_floor_m 降到 0.83~0.85m 附近，或用 wrist_flex 微调。停在 0.90m 以上闭爪会从杯口上方夹空；太低会撞到杯脚/桌面。若手臂在 tip≈0.84m 高度从桌旁横向摆回桌面时会蹭到桌沿被护栏挡住（前臂或夹爪擦到桌沿），先把升降再抬高约 0.10m（tip≈0.94~0.96m）再摆回桌面上方，然后把夹爪降到杯身高度；在桌面正上方用 E 下降若被护栏挡住，说明前臂/夹爪蹭到桌沿，改用 wrist_flex 小步下压夹爪（或把 pan 微调到更靠近桌西缘）再降；若 E 被挡在 tip_height≈0.85~0.87m，这个高度也在接触范围内，可以直接对位闭合，不必强求降到 0.84。
- 用网格定量对位：tip_height≈0.84m 时，看 zoomit 中最近红酒杯的杯身中心相对青色十字偏多少：深线一格 10cm、浅灰细线半格 5cm。十字标的是夹爪 tool 中心；两片指垫从十字沿夹爪朝向还要向前伸出一小段（约 5~7cm），所以杯球中心不必精确压在十字上——只要杯身在两指之间、位于十字前方（沿夹爪朝向）约半格~一格内，闭爪就能套住。当 zoomit 里杯球已经贴着两指、相对十字的偏东/偏南都在约半格（5cm）上下时，直接选 6→K（300~600ms）试一次；不要为了追求“2~3cm 完美”而反复摆动，越调越容易错过。偏右（东）说明要更东（伸肘或短按 W）；偏左（西）收肘或短按 S；偏下（南）用 shoulder_pan 向底盘右侧（朝东时 J 增大 pan、向南）摆；偏上（北）用 K。每次调完都重新看网格读数；如果夹爪中心已经压在杯身中心但闭合后 holding 仍为空，检查 tip_height 是否在 0.83~0.85m，并确认杯球确实在两指之间而不是在指外。
- pan 是绕肩关节划弧：朝东停在桌西侧时，J 增大 pan 会让夹爪 tip 同时向南、向西移（不是纯向南），K 反之向北、向东移。所以杯在十字东南方向时，小幅 J 后若发现十字已越过杯球（杯变成在十字北侧或西侧），应反向 K 一点或改调其他关节/底盘，不要继续同方向多按；用 shoulder_pan 每次 200~400ms 小步调整，动作后看 zoomit 里杯子相对夹爪中心的偏移是否真的变小；若杯子离夹爪中心还超过一个杯身宽（约 7cm），说明还没对准，不要急着闭爪。若偏东/偏西，配合伸肘或短按 W/S 微调。
- 朝向：夹爪两指方向由 wrist_roll 控制，wrist_flex 控制夹爪俯仰。伸到杯子上方后若两指方向或俯仰不利于环抱杯身，可在张开状态用小步 wrist_roll/wrist_flex 调整，让两指能包住杯身；再用 zoomit/arm 确认。
- 闭合与验证：选 6 → K（300~600ms）闭合，看 holding 是否出现物品名。若 holding 为空，说明没套住：选 6 → J 张开，重新看 zoomit/遥测微调位置和高度，再闭合。夹住后不要张开。
- 重试上限：同一只杯子或同一处站位，如果连续尝试约 3 次仍夹不住（holding 一直为空），或手臂被桌沿/臂展限制挡住而无法靠近，就在简报里标记这只杯子当前不可达，换另一只杯子或换站位；不要无限纠结同一处物理上够不到的目标。

【夹住之后：把杯子搬到主卧并放下】以下只是搬运/放置的通用操作常识，不含路线或按键脚本；具体怎么走由你看画面和简报自己决定。
- 夹住后整个搬运过程保持夹爪闭合：不要再选 6 按 J（张开）；只有到目标房间准备放下时才张开。
- 刚夹住时手臂仍伸在桌面上方、夹着杯子；马上原地大角度转动底盘或猛开，伸出的杯子和前臂容易扫到桌沿/沙发/电视柜，触发“持物顶到家具”的护栏。先把升降略抬高约 5~10cm（Q 约 200~400ms）让杯子离开桌面，然后保持夹爪闭合、保持当前伸臂姿态，小步转向、慢慢开走即可；杯子会跟着夹爪一起走。**持物时绝对不要按 H**：H 会把夹爪松开并复位，杯子会直接掉到地上（实测会提示“已松开 · 红酒杯 B 落到地板上”）。搬运全程保持夹爪闭合（不要选 6 按 J），直到到达主卧准备放下。
- 想把伸出的手臂收回一点时，不要用 H：可以把 2 号 shoulder_lift 用 K 减小（约 1200~1600ms，可分 2~3 次，每次看反馈），大臂会从前方抬起再慢慢放低，夹爪先升高再收回到身体前上方（tip 高度约 1.0m、杯子仍夹在手里），杯子在高处且靠近车身，转身/过门更不容易碰家具；收臂后保持夹爪闭合。K 收臂到 shoulder_lift≈-60°~-75°（tip 高度约 1.0~1.15m）就停下；不要继续 K 到 -90°/-100°——再往下夹爪会重新降到约 0.85m 的桌沿高度，反而容易蹭到桌沿/家具被护栏挡。注意 3 号 elbow_flex 收肘（J）会让夹爪先向下掉到约 0.64m，持着杯子时容易蹭到桌面/家具触发护栏，谨慎使用。也可以干脆保持伸臂姿态慢速行驶。
- 搬运时手臂在身前伸着、杯子在最前端：转弯和过门要慢、角度小（A/D 每次 150~400ms），过门前先正对门洞中线；若转向或移动时提示“持物顶到家具/墙”，说明杯子的摆动弧线会碰到东西，先退一点或朝反方向/空旷侧转，不要硬蹭过去。
- 万一杯子掉到地上（holding 变空、画面看到红杯在地板上）：先把夹爪张开（选 6 + J），把手臂伸到地面上的杯子附近并降低升降，让 tip 高度接近地面杯身高度，重新对准再闭合；若画面/遥测表明已超出臂展或够不到，就如实写进简报，不要假称完成。
- 方向感：转向前先按上面的公式算清楚再选 A 还是 D（A 减小 heading，D 增大 heading；90°≈950ms）。例：当前 heading=314、想去南(180)：diff=(180-314+540)%360-180=-134，负数→按 A 约 1400ms，而不是 D。转向后看遥测 heading_deg 是否到位；没到位再补。说“向南走”时 heading 必须≈180，再按 W。
- 导航先读简报 seed 里的户型：房间大致范围、门/开口在哪里（例如主卧 x≈-6.3~-1.7、z≈0.1~3.4；走廊 x≈-3.1~-1.9、z≈0.1~1.4，东端 x≈-1.9 在 z≈0.14~1.28 敞开，南墙 z≈1.4 的主卧门 x≈-3.02~-2.24；客餐厅西半是客厅，有沙发、电视柜）。具体走法以 top/overview 画面为准。沙发、电视柜、餐桌、餐椅都会挡住直线，不要假设两点之间能直着开过去：被挡就沿 top 图上无家具的浅色地面绕行，从家具旁边（不要从家具中间）走。
- 移动时每次 W/S 用约 300~800ms，边开边看遥测位移与坐标；若实际位移远小于预期（如 800ms 应走约 0.3m 却只走一点点）或 feed 提示 impact/被挡/护栏，说明前方有家具/墙/门框：不要重复同一个键，先 S 小退、转向有空间的一侧，或换一条空隙再走。过门洞、走廊等窄处时先正对门洞中线再慢速小步通过；蹭到门框就退一点重新对准。
- 被家具挡住时不要只在原地反复转向/顶同一方向：看 top/overview 找脚下四周哪一侧是连续的空地（浅色地面、没有家具轮廓），哪怕那一侧暂时远离目标，也先朝空地开出去，绕开家具后再转向目标。同一个方向连续 2 次被挡就换方向；被夹在沙发、电视柜、餐桌/椅子之间时，先沿空地退到最近的开阔处（例如客厅北侧落地窗前，或从家具另一端绕），不要假设两点之间能直线开过去。
- 到达主卧（遥测坐标进入主卧范围、overview/top 能看到床/衣柜等卧室家具）后：把车停稳，把杯子降低到较低位置（按 E 或 F 降低 tip_height 到约 0.2~0.5m，或降到接近地面/床边台面），然后选 6 → J 300~600ms 张开夹爪，杯子会落到下方地面/表面。等 1~2 步确认 holding 为空、红酒杯确实在卧室里、没有继续跟着夹爪走，才输出 DONE。放下前尽量让杯子位于主卧范围内、下方是地面或低矮台面。

【最容易犯的错误，务必避免】
1) 正前方就有红色高脚杯却开车绕到桌子南端/东端——那里更远，往往超出臂展；先原地展开手臂试取。
2) 手臂伸在桌面正上方时直接按 H 或 Q——会顶桌沿被护栏挡住；先把手臂用 shoulder_pan 摆到桌旁空处，或先 E 降低/收肘退出桌面投影，再操作。
3) 只看画面“差不多”就闭爪——必须让 tip_world 的 x,z 接近杯心（水平误差几厘米内）、tip_height_above_floor_m 约 0.83~0.85m，并用 zoomit 确认两指环住红色杯身。
4) 一次 W 按约 2000ms 冲过头——沿桌边移动每次只用约 600~1000ms，看到位置合适就停。
5) 在 tip≈0.84m 高度从桌旁横向扫回桌面上方——前臂/夹爪容易蹭到桌沿触发护栏；先升到约 0.94~0.96m 再扫回，然后下降到杯身高度对准杯子。

【8方向测距遥测】range_sensors_m 是机器人本体 8 个方向的原始测距（米）：front 朝前、front_left 左前、left 左侧、back_left 左后、back 正后、back_right 右后、right 右侧、front_right 右前。每个方向还给出对应罗盘方位 compass。数值很小（例如 0.1~0.4m）表示那个方向紧贴家具/墙/障碍，6.0 表示该方向至少 6m 内没有障碍。它只是传感器读数（不是路线）：用来验证 W/S/A/D 到底能不能走、哪边有空间。想要朝某个 compass 方向走，先看这个方向 dist 是否够大，再用当前 heading 与 A/D 转到该方向，然后 W。
底盘半径约 0.33m：测距约 0.33m 时就是贴住障碍的极限，但 0.36~0.45m 往往还能再慢慢贴近一些。若需要够到桌上物品而 dist≈0.35~0.40m，可以短按 W（如 200~500ms）测试实际位移，直到明显被挡住（dist≈0.33 或位移≈0）为止，不要提前放弃贴近；也不能穿进障碍，dist 卡在 0.33 就是到极限了。

【机械臂操作的关键提醒】
- ACTION 2 800 只是选中 2 号关节（选关节只需 80~120ms），不会转动任何关节！选中后必须再输出 ACTION J <ms> 或 ACTION K <ms> 才会真的转动；每轮只有一个动作，所以流程是：ACTION 2 100 → 下一轮 ACTION J 400（或 K）。
- 选关节的 ACTION 2 100 / ACTION 3 100 里的毫秒就写约 100；写成 ACTION 2 1800 只是把数字键按了 1.8 秒，关节一秒都不会动，纯属浪费。遥测 selected 已经显示你要的关节时，直接输出 ACTION J/K，不要再按数字键；上一轮刚选完关节，这一轮必须输出 J/K。
- 六个关节的作用：1 shoulder_pan 让整条手臂绕竖直轴左右摆动；2 shoulder_lift 让大臂抬起/放下（J 增大角度，K 减小）；3 elbow_flex 弯曲/伸直肘部（K 减小角度一般会把前臂伸展出去，J 增大则弯回）；4 wrist_flex 调整夹爪俯仰；5 wrist_roll 让夹爪绕自身轴滚转；6 gripper 开合。它们共同决定夹爪位置，单独动一个关节不一定让夹爪朝目标靠近。
- 【关节行程与几何，通用手册】下面是这台单臂机器人在 lift=0 时的实际几何（只是关节怎么动的常识，不是抓取答案；以遥测为准）：
  · HOME：shoulder_lift=-90°（大臂垂直向下）、elbow_flex=90°（前臂折回）、wrist≈0，手臂是收拢折叠的；此时夹爪大约在底盘前方 0.35m、偏左 0.14m、离地 0.65m。
  · shoulder_lift 范围约 -90°~+90°，J 增大把大臂从下垂向前上方抬起，K 减小放回。从 -90° 抬到约 +80° 时，因为前臂还折着，夹爪反而会向身体收回并下降到约 0.51m 高、只在前方约 0.1m 内——这是正常的“先收后伸”准备姿态，不是 J 没用。只看 shoulder_lift 角度：-90° 下垂、0° 大致水平向前、+80° 抬平略高；必须到 +70°~+85° 才算把大臂抬起来。
  · elbow_flex 范围约 -96°~+96°，90° 是折回，K 减小是伸直，J 增大是折回。在 shoulder_lift 已经约 +80° 的前提下，把 elbow_flex 从 +90° 一路 K 到约 -80°：夹爪会先向前下方移动、高度降到最低约 0.30m（elbow_flex≈0° 时），然后前臂抬平，夹爪继续前伸并回升；到 elbow_flex≈-80° 时夹爪约在底盘前方 0.58m、离地约 0.62m。中途“变低”是必经中段，不要按一次 K 看到夹爪变低就 H 回 HOME；判断是否伸直看 joints_deg.elbow_flex 是否接近 -80°（小于 -70° 才算伸直）。
  · 所以要让手臂真正向前够远：需要 shoulder_lift 抬到约 +80°（从 HOME 起 J 约 1.6~1.9 秒）并且 elbow_flex 伸到约 -80°（K 约 1.6~1.9 秒）。如果按完一次看 joints_deg 还没到，就再按一次；只按 0.8 秒左右通常只转 80°，手臂还远没到位。只动一个关节同样到不了远处。
  · 完全伸直时（lift=0）夹爪离地约 0.62m；桌上的红酒杯中心约 0.84m，还差约 0.2m，要用 Q 把升降抬高（约 0.8~1.1 秒）或配合腕/肩微调。注意抬升降前先看手臂是否在桌面投影内（见下面护栏常识）。
  · shoulder_pan：J 增大让整条手臂向底盘右侧摆（tip_local 的 x 减小），K 减小向底盘左侧摆（tip_local 的 x 增大）；pan=0 时伸出的手臂略偏底盘左侧约 0.1~0.15m。摆 pan 不改变手臂的伸展和高度。
  · wrist_flex 让夹爪俯仰（正角度把夹爪略下压），wrist_roll 让夹爪绕自身轴滚转改变两指朝向；伸到目标附近后再用它们微调高度/朝向。
  · Q/E 只整体抬升/降低手臂基座，不改变手臂的伸展程度。
- 每次 J/K 的反馈都会给出动作后的 joints_deg、tip_world、tip_height_above_floor_m，以及本次夹爪位移 dx/dy/dz。看这些数值就知道动这个关节后夹爪实际往哪走、离目标坐标更近还是更远。要够到桌上物品，通常需要把手臂明显向前伸展（当前夹爪 tip_world 的 x,z 要接近物品的 x,z，高度要接近物品的中心高度），只伸到桌沿或只到桌面高度是不够的。
- 机械臂护栏：只有某一步的动作反馈里出现“⚠ 本次动作触发机械臂护栏 N 次（…）”时，才表示那一次 J/K/Q/E/H 顶住了桌子/墙：机器人会停在接触前的位置，并把这次受阻的运动取消（关节/升降只执行了一部分甚至几乎没有动，所以不要误以为到了关节极限，也不要连续重复同一个顶着的键）。此时按 E 降低升降、或按反向关节键，通常能立刻让手臂离开；也可以先退开一点、把手臂转到桌子旁边的空处再升降/调整，等手臂不再顶着桌沿后再转回/靠近目标。**如果最近一次动作的反馈里没有这句话，就说明当前没有被护栏挡住，不要因为之前的护栏记录而一直以为手臂还被卡着**；护栏历史次数不会显示在遥测里，判断当前状态只看最近一步的反馈与实际位移/关节变化。
- 【桌面会挡住手臂升降——物理常识】桌面是一个有厚度的盒子：只要伸出的手臂还在桌面投影范围内（在桌面正上方或桌沿下方），Q 抬升就会顶到桌沿/桌底而被护栏挡住；手臂在桌面上方太高时也不能直接穿过桌面。1 号 shoulder_pan 让整条手臂绕竖直轴水平摆动、不改变手臂高度和伸展长度；所以你想抬高或降低一条已经伸出的手臂时，可以先用 shoulder_pan 把它摆到桌子旁边的空处（离开桌面投影），升降到位后再用 shoulder_pan 摆回目标方向。同理，手臂在桌沿下方被挡住时，先 E 降低、或把手臂摆到桌旁空处再调整，而不是反复按 Q 顶着桌沿。
- 怎样算“离开桌面投影”：看 tip_world 与 top/zoomit，tip 的 x 必须明显小于桌面西缘（例如 tip x<2.0），或者 z 超出桌面南北端；只把 pan 摆 30°~50° 往往还在桌面下方，Q 仍会被护栏挡住。从餐桌西侧贴近时，桌下南端有较大的支座，向北侧（K 方向）摆出更容易离开桌面；向南硬摆可能顶到支座。摆出去后按 Q 约 0.9~1.1 秒可升约 0.23~0.28m；摆回来之前最好把升降再抬高到 tip_height_above_floor_m≈0.94~0.96m（比杯身中心高约 0.1m），否则在 0.84m 高度横着从桌旁扫回桌沿上方时，前臂/夹爪容易蹭到桌沿被护栏挡住。摆回桌面上方后再降到约 0.84m 对准杯子。
- 摆 shoulder_pan 前先看 top/zoomit：把手臂摆向桌子轮廓之外的空处；如果摆过去夹爪仍在桌面投影内（top 图上仍压在白色桌面上），继续摆或换另一个方向，不要只摆一点就硬顶。注意即使回了 HOME，如果底盘贴着桌边（front 0.33~0.38），折叠的夹爪也可能就在桌沿下方/投影内，这时 Q/E 仍会被护栏挡住；不要靠后退解决（后退会让桌面超出臂展），而是把折叠的手臂 pan 到桌旁空处，或先按之前的步骤伸肘到桌下再 pan 出去，然后再升降。不要连续按 H/Q 顶着桌沿。
- H 是“全复位”：机械臂目标回 HOME（shoulder_lift=-90°, elbow_flex=90°）并且升降归零，但这是持续趋近、不是瞬间完成；如果 H 途中被桌沿挡住，会停在半路（遥测会显示 joints_deg 没到 -90/90，并提示护栏）。这时不要连续按 H：先按 E 把升降降到更低位置（或反向收臂），再按 H 继续归位。不要为了重新摆手臂而频繁按 H；那会丢掉已经调好的升降高度和手臂姿态。尤其注意：手臂正伸在桌面正上方（抬得较高、伸得较长）时不要直接按 H——H 会一边收臂一边转向/下降，容易扫到桌沿或桌面被护栏挡住。更稳的做法是先在当前高度用 shoulder_pan 把手臂摆到桌子旁边的空处（离开桌面投影），或先 E 降到桌沿以下/收肘退出桌面投影，再按 H。取杯阶段一旦已经伸臂或升起，就不要按 H：那会把升降归零、手臂收回，前面的姿态全部作废；只有决定完全重来时再用 H。
- 夹爪：ACTION 6 100 选中夹爪 → 下一轮 ACTION K 300~600 闭合（角度下降，套住物品才可能夹住）→ 看 holding 是否出现；放下时 ACTION 6 100 → ACTION J 300~600 张开（角度升过约 1.0 物品会落向下方表面），再看 holding 是否为空。
- 关节与夹爪转动时不要同时按底盘键；每轮一个 ACTION 即可。夹爪/手臂动作后等下一轮遥测和 arm 画面再判断下一步。
- 如果连续好几步发现夹爪位置没有朝目标坐标靠近、或反复回到同一姿态，不要继续重复同一个动作用 H/Q 循环。换一个关节（例如 shoulder_pan、wrist_flex）或换 J/K 方向，观察 tip_world 的变化；腕部相机和 arm 相机可以帮你判断夹爪相对物品是偏左、偏右、偏高还是偏低。
- 夹住物品靠物理接触：夹爪中心要真正到达物品所在位置（偏差在几厘米内）并闭合（gripper 角降到 0.78 以下、holding 出现物品名）；光在画面上“看起来近”不够。若闭合后 holding 仍为空，说明没套住：先张开夹爪，再微调位置/角度重试。夹住后继续保持夹爪闭合，搬运途中不要张开。

【空间简报】输入会给出当前简报 JSON：seed 是仓库提供的粗略先验（明确“待核实”）；model 是你自己维护的内容。你必须用下面的行记录/修正你实际探索到的空间知识（可与动作同一轮输出）：
NOTE room:<房间名> = <补充观察/修正>
NOTE object:<物品名> = <位置、外观、拿取状态等>
NOTE link:<连接名> = <实际可通行的连接/门/通道>
NOTE hazard = <障碍、窄门、易卡点>
NOTE task = <任务进展/下一步计划>
NOTE summary = <当前空间结论>
NOTE <自由观察>
SET room:<房间名> = <覆盖原内容>
SET object:<物品名> = <覆盖原内容>
SET link:<连接名> = <覆盖原内容>
SET hazard = <覆盖该层A hazard列表>
SET summary = <覆盖总结>
运行器只解析并存储你的 NOTE/SET，不替你写空间内容。发现 seed 与实际不符时请用 SET 修正；每到一个区域、看到门/通道/物品/障碍，都应尽快记入。不要重复写已有的相同 NOTE；只有新发现或修正时才写。

同类物品有多件时（例如桌上有多个红酒杯），拿任意一件符合描述的即可；但必须是你实际夹住并搬运的那一件。

【输出格式】只输出下列行，不要解释、不要 Markdown 代码块、不要编号：
[可选若干行 NOTE/SET]
ACTION <KEY> <毫秒>     或     WAIT <毫秒>     或     DONE <说明>
KEY 只能是：W A S D Q E R F J K Z X T G H 1 2 3 4 5 6 SPACE。毫秒范围 80~3000（选关节/回 HOME 用 80~150ms；H 会回 HOME 并停底盘）。
示例（仅格式）：
NOTE object:红酒杯 = 在餐桌上，红色玻璃高脚杯
ACTION A 700

【何时 DONE】只有当你确认：目标物品被你实际夹住并带到目标房间、已放到安全表面/地面、夹爪已松开且 holding 为空、画面里物品确实在目标房间，才输出 DONE。未完成不要 DONE；诚实继续尝试，或把遇到的困难写入简报。"""


def now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


def log(msg, out_dir=None, fh=None):
    line = "[%s] %s" % (datetime.now(TZ).strftime("%H:%M:%S"), msg)
    print(line, flush=True)
    if fh:
        fh.write(line + "\n")
        fh.flush()


def http_json(url, body, timeout=420.0, headers=None):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    h = {"Content-Type": "application/json"}
    if headers:
        h.update(headers)
    req = urllib.request.Request(url, data=data, headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def qwen4(messages, max_tokens=360, timeout=420.0):
    if not API_KEY:
        raise RuntimeError("STRATA_API_KEY is not set (env); refusing to call the model without auth")
    body = {
        "model": MODEL_ID,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": TEMPERATURE,
        "top_p": TOP_P,
        "chat_template_kwargs": {"enable_thinking": False},
        "reasoning_effort": "none",
    }
    t0 = time.time()
    r = http_json(BASE_URL + "/chat/completions", body, timeout=timeout,
                  headers={"Authorization": "Bearer " + API_KEY})
    dt = time.time() - t0
    msg = r.get("choices", [{}])[0].get("message", {})
    content = msg.get("content") or ""
    if isinstance(content, list):
        content = "\n".join(str(x.get("text", "")) for x in content if isinstance(x, dict))
    return content.strip(), dt, r.get("usage", {}), r


def compass(heading_deg):
    names = ["北", "东北", "东", "东南", "南", "西南", "西", "西北"]
    idx = int(round(((heading_deg % 360) / 45.0))) % 8
    return names[idx]


def read_telemetry(page):
    raw = page.evaluate("() => window.__SIM__.state()")
    try:
        sc = page.evaluate("() => window.__SIM__.scan({rays:72, fovDeg:360, maxRange:6.0})")
    except Exception:
        sc = None
    r = raw.get("robot", {})
    yaw = float(r.get("yaw", 0.0))
    deg = math.degrees(yaw)
    heading = (180.0 - deg) % 360.0
    holding = r.get("holding") or None
    if not holding:
        hs = raw.get("holding") or []
        holding = hs[0] if hs else None
    joints = r.get("jointsDeg") or raw.get("jointsDeg") or []
    joints_d = {}
    for i, nm in enumerate(JOINT_NAMES):
        if i < len(joints):
            joints_d[nm] = round(float(joints[i]), 1)
    tip = r.get("tipLocal") or raw.get("tipLocal") or {}
    tip_w = raw.get("tipWorld") or None
    tip_h = None
    if isinstance(tip_w, dict) and "y" in tip_w:
        floor_y = 9.0 if (raw.get("level") or "apt") == "apt" else 0.0
        tip_h = round(float(tip_w.get("y", 0.0)) - floor_y, 3)
    tel = {
        "floor": raw.get("floor"),
        "level": raw.get("level"),
        "x": round(float(r.get("x", 0.0)), 3),
        "z": round(float(r.get("z", 0.0)), 3),
        "heading_deg": round(heading, 1),
        "yaw_deg": round(deg, 1),
        "facing": compass(heading),
        "speed": round(float(r.get("speed", 0.0)), 3),
        "impact": round(float(r.get("impact", 0.0)), 2),
        "moving_blocked": bool(r.get("movingBlocked", False)),
        "lift_mm": raw.get("liftJoint", {}).get("mm"),
        "selected": "%d:%s" % (int(r.get("selected", 0)) + 1, r.get("selectedJoint", "")),
        "joints_deg": joints_d,
        "gripper_rad": round(float(r.get("gripper", 0.0)), 3),
        "holding": holding,
        "tip_local": {k: round(float(tip.get(k, 0.0)), 3) for k in ("x", "y", "z")} if tip else None,
        "tip_world": tip_w,
        "tip_height_above_floor_m": tip_h,
        "toast": ((raw.get("toast") or "")[:200] if raw.get("toastVisible") else ""),
    }
    if sc and sc.get("ranges"):
        angs = sc.get("angles") or []
        rngs = sc.get("ranges") or []
        sectors = {}
        for rel, nm in ((0, "front"), (45, "front_left"), (90, "left"), (135, "back_left"),
                        (180, "back"), (-135, "back_right"), (-90, "right"), (-45, "front_right")):
            bi, bd = 0, 1e9
            for i, a in enumerate(angs):
                d = abs(((a - rel + 180) % 360) - 180)
                if d < bd:
                    bd, bi = d, i
            if bi < len(rngs):
                # relay the scanner's own relative bearing back as compass heading:
                # scan +rel is to the robot's LEFT, so compass heading = heading - rel
                sectors[nm] = {"compass": compass(heading - rel), "dist_m": round(float(rngs[bi]), 2)}
        tel["range_sensors_m"] = sectors
        tel["range_sensor_note"] = "8方向测距（米，相对机器人）：front=朝前，left=左侧，back=后方，right=右侧；6.0 表示该方向 6m 内无遮挡"
    try:
        grd = page.evaluate(
            "() => { const P=window.__SIM__.physics; const s=P.stats();"
            " return {blocks: s.guardBlocks, reason: P.lastBlockReason || '', detail: P.lastGuardDetail || null}; }")
    except Exception:
        grd = None
    if isinstance(grd, dict):
        # Cumulative count since page load.  It is NOT "still blocked now": only the
        # per-action delta in _guard_note() says whether the last key press hit a guard.
        # It is kept in state_last.json/trace for evidence and stripped from the prompt
        # telemetry below so the model cannot mistake the old counter for a live state.
        tel["arm_guard_blocks_total"] = grd.get("blocks")
        if grd.get("reason"):
            tel["arm_guard_last_reason"] = grd.get("reason")
        d = grd.get("detail")
        if isinstance(d, dict):
            compact = {}
            for kk in ("seg", "t", "item", "kind", "why"):
                if kk in d:
                    compact[kk] = d[kk]
            if isinstance(d.get("pt"), dict):
                compact["pt"] = {kk: round(float(d["pt"].get(kk, 0.0)), 3) for kk in ("x", "y", "z")}
            if compact:
                tel["arm_guard_last_detail"] = compact
    return tel, raw


def clean_css(page):
    page.evaluate("""() => {
      let el = document.getElementById('__autonomy_clean');
      if (!el) {
        el = document.createElement('style');
        el.id = '__autonomy_clean';
        el.textContent = %s;
        document.head.appendChild(el);
      }
    }""" % json.dumps(CLEAN_CSS))


def shoot(page, out_dir, step, cams_dir):
    """Capture six real camera frames from the simulator, same robot state."""
    cams_dir.mkdir(parents=True, exist_ok=True)
    clean_css(page)
    # Rendering is paused while the model thinks and while keys are held, so the
    # browser spends its frames only on physics (real-time key timing).  Turn it
    # back on for the few hundred ms needed to screenshot the nine real cameras.
    page.evaluate("() => window.__SIM__.setRenderEnabled(true)")
    page.wait_for_timeout(220)
    raw_yaw = page.evaluate("() => window.__SIM__.state().robot.yaw")
    heading0 = (180.0 - math.degrees(float(raw_yaw))) % 360.0
    cam_headings = {"front": heading0 % 360.0, "left": (heading0 - 90.0) % 360.0,
                    "right": (heading0 + 90.0) % 360.0, "rear": (heading0 + 180.0) % 360.0}
    captured = {}
    sheet_tiles = []
    for name, label, pan, tilt in DIR_CAMS:
        page.evaluate(
            "([p,t]) => { const S=window.__SIM__; S.observeDir(p,t); S.setView('fpv',{instant:true,force:true}); }",
            [pan, tilt],
        )
        page.wait_for_timeout(160)
        png = page.locator("canvas").screenshot(type="png")
        im = Image.open(io.BytesIO(png)).convert("RGB")
        captured[name] = im
    page.evaluate("() => { const S=window.__SIM__; S.clearObserve(); S.setView('arm',{instant:true,force:true}); }")
    page.wait_for_timeout(220)
    captured["arm"] = Image.open(io.BytesIO(page.locator("canvas").screenshot(type="png"))).convert("RGB")
    page.evaluate("() => { const S=window.__SIM__; S.clearObserve(); S.setView('overview',{instant:true,force:true}); }")
    page.wait_for_timeout(750)
    captured["overview"] = Image.open(io.BytesIO(page.locator("canvas").screenshot(type="png"))).convert("RGB")
    # close-range overhead observation camera (north up, robot at centre)
    page.evaluate("() => { const S=window.__SIM__; S.clearObserve(); S.setView('top',{instant:true,force:true}); }")
    page.wait_for_timeout(650)
    captured["top"] = Image.open(io.BytesIO(page.locator("canvas").screenshot(type="png"))).convert("RGB")
    # close-up overhead observation riding over the gripper (north up, gripper at centre)
    page.evaluate("() => { const S=window.__SIM__; S.clearObserve(); S.setView('zoomit',{instant:true,force:true}); }")
    page.wait_for_timeout(450)
    captured["zoomit"] = Image.open(io.BytesIO(page.locator("canvas").screenshot(type="png"))).convert("RGB")
    # same gripper-riding metric grid seen almost straight down (square cells, no oblique
    # foreshortening of the north-south axis); observation only
    page.evaluate("() => { const S=window.__SIM__; S.clearObserve(); S.setView('zoomtop',{instant:true,force:true}); }")
    page.wait_for_timeout(450)
    captured["zoomtop"] = Image.open(io.BytesIO(page.locator("canvas").screenshot(type="png"))).convert("RGB")
    # real left wrist camera from the URDF optical frame (rides with the gripper)
    page.evaluate("() => { const S=window.__SIM__; S.clearObserve(); S.setView('wrist',{instant:true,force:true}); }")
    page.wait_for_timeout(450)
    captured["wrist"] = Image.open(io.BytesIO(page.locator("canvas").screenshot(type="png"))).convert("RGB")
    # restore a clean forward FPV for the visible window
    page.evaluate("() => { const S=window.__SIM__; S.observeDir(0,38); S.setView('fpv',{instant:true,force:true}); }")
    page.wait_for_timeout(120)
    page.evaluate("() => window.__SIM__.setRenderEnabled(false)")

    model_items = []
    meta = {}
    for name in CAM_ORDER:
        im = captured[name]
        full = ImageOps.fit(im, (640, 480), method=Image.LANCZOS)
        small = ImageOps.fit(im, (512, 384), method=Image.LANCZOS)
        p_full = cams_dir / ("step_%03d_%s.jpg" % (step, name))
        buf = io.BytesIO()
        full.save(buf, format="JPEG", quality=84)
        data = buf.getvalue()
        p_full.write_bytes(data)
        b64 = base64.b64encode(data).decode("ascii")
        label_txt = name
        if name in cam_headings:
            label_txt = "%s（朝 heading≈%.0f° %s）" % (name, cam_headings[name], compass(cam_headings[name]))
        model_items.append({"name": label_txt, "image_url": "data:image/jpeg;base64," + b64})
        meta[name] = {"file": str(p_full), "width": full.width, "height": full.height,
                      "heading_deg": round(cam_headings[name], 1) if name in cam_headings else None}
        sheet_tiles.append((name, small))
    # 3x3 contact sheet for evidence / human review
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 22)
        font_small = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 16)
    except Exception:
        font = ImageFont.load_default()
        font_small = font
    labels = {"front": "FRONT 前视", "left": "LEFT 左视", "right": "RIGHT 右视",
              "rear": "REAR 后视", "arm": "ARM 夹爪近景", "overview": "OVERVIEW 全屋俯视",
              "top": "TOP 近距俯视（北在上）", "zoomit": "ZOOM 夹爪斜俯视（北在上）",
              "zoomtop": "ZOOMTOP 夹爪近垂直俯视（北在上）",
              "wrist": "WRIST 腕部相机（沿夹爪朝前）"}
    cols = 4
    rows = 3
    sheet = Image.new("RGB", (cols * 512, rows * 416), (14, 13, 12))
    d = ImageDraw.Draw(sheet)
    for i, (name, im) in enumerate(sheet_tiles):
        x = (i % cols) * 512
        y = (i // cols) * 416
        sheet.paste(im, (x, y + 28))
        d.rectangle([x, y, x + 511, y + 28], fill=(14, 13, 12))
        d.text((x + 10, y + 2), labels.get(name, name), font=font, fill=(240, 220, 190))
    sheet_path = cams_dir / ("step_%03d_multicam.jpg" % step)
    sheet.save(sheet_path, quality=84)
    meta["multicam"] = str(sheet_path)
    return model_items, meta


def apply_note(brief, tele, step, kind, name, text, replace):
    """Store a model-authored NOTE/SET.  Harness never invents content."""
    ts = now_iso()
    floor = tele.get("level") or "apt"
    m = brief.setdefault("model", {})
    fls = m.setdefault("floors", {})
    fl = fls.setdefault(floor, {"rooms": {}, "objects": {}, "links": {}, "hazards": [], "notes": []})
    # storage-level de-duplication of identical model notes (no content rewriting)
    if not replace:
        if kind in ("room", "object", "link") and name:
            km = {"room": "rooms", "object": "objects", "link": "links"}[kind]
            prev = fl.get(km, {}).get(name) or []
            if prev and prev[-1].get("text") == text:
                return None
        elif kind == "hazard":
            if fl.get("hazards") and fl["hazards"][-1].get("text") == text:
                return None
        elif kind == "task":
            if m.get("task") and m["task"][-1].get("text") == text:
                return None
        elif kind == "summary":
            if text in m.get("summary", ""):
                return None
        elif kind == "note":
            if fl.get("notes") and fl["notes"][-1].get("text") == text:
                return None
    entry = {
        "text": text,
        "step": step,
        "pose": {"x": tele.get("x"), "z": tele.get("z"), "heading_deg": tele.get("heading_deg"), "facing": tele.get("facing")},
        "floor": floor,
        "ts": ts,
    }
    if kind in ("room", "object", "link"):
        keymap = {"room": "rooms", "object": "objects", "link": "links"}
        bucket = fl.setdefault(keymap[kind], {})
        if name:
            if replace:
                bucket[name] = [entry]
            else:
                bucket.setdefault(name, []).append(entry)
        else:
            fl.setdefault("notes", []).append({"text": "[%s] %s" % (kind, text), **{k: entry[k] for k in ("step", "pose", "floor", "ts")}})
    elif kind == "hazard":
        if replace:
            fl["hazards"] = [entry]
        else:
            fl.setdefault("hazards", []).append(entry)
    elif kind == "task":
        if replace:
            m["task"] = [entry]
        else:
            m.setdefault("task", []).append(entry)
    elif kind == "summary":
        m["summary"] = text if replace else ((m.get("summary", "") + " " + text).strip())
    elif kind == "note":
        fl.setdefault("notes", []).append({"text": text, **{k: entry[k] for k in ("step", "pose", "floor", "ts")}})
    else:
        fl.setdefault("notes", []).append({"text": "[%s] %s" % (kind, text), **{k: entry[k] for k in ("step", "pose", "floor", "ts")}})
    brief["updated_at"] = ts
    brief.setdefault("run", {})["updated_at"] = ts
    return {"kind": kind, "name": name or "", "text": text, "replace": bool(replace)}


def parse_output(text):
    raw_lines = [ln.rstrip() for ln in (text or "").splitlines()]
    lines = []
    for ln in raw_lines:
        s = ln.strip()
        if not s or s.startswith("```"):
            continue
        s = re.sub(r"^(?:[-*•]|\d+[.)、])\s*", "", s)
        lines.append(s)
    notes, actions, waits, dones, unknown = [], [], [], [], []
    for s in lines:
        s2 = s.rstrip("。.;；")
        m = re.match(r"^(ACTION|HOLD)\s+([A-Za-z0-9]+)\s+(\d+)\s*(?:ms)?$", s2, re.I)
        if m:
            actions.append((m.group(2).upper(), int(m.group(3))))
            continue
        m = re.match(r"^WAIT\s+(\d+)\s*(?:ms)?$", s2, re.I)
        if m:
            waits.append(int(m.group(1)))
            continue
        m = re.match(r"^DONE\b[:：\s]*(.*)$", s2, re.I)
        if m:
            dones.append(m.group(1).strip())
            continue
        m = re.match(r"^(NOTE|SET)\s+(room|object|link|hazard|task|summary)(?:\s*:\s*([^=]+?))?\s*=\s*(.+)$", s, re.I)
        if m:
            notes.append((m.group(1).upper(), m.group(2).lower(), (m.group(3) or "").strip(), m.group(4).strip()))
            continue
        m = re.match(r"^(NOTE|SET)\s+(.+)$", s, re.I)
        if m:
            notes.append((m.group(1).upper(), "note", "", m.group(2).strip()))
            continue
        unknown.append(s[:200])
    return {"notes": notes, "actions": actions, "waits": waits, "dones": dones, "unknown": unknown}


def action_feedback(action, before, after):
    """Plain execution feedback for the next prompt (no planning, no hints about what to choose)."""
    if not action or "key" not in action:
        return ""
    k = action["key"]
    ms = action["ms"]
    if k in "123456":
        idx = int(k) - 1
        if str(before.get("selected", "")).startswith(k + ":"):
            return ("注意：%s 号关节 %s 本来就已选中（selected=%s），再按 %s 完全无效、关节不会动！"
                    "不要再输出数字键，下一步直接输出 ACTION J <ms> 或 ACTION K <ms>。" % (
                        k, JOINT_NAMES[idx], before.get("selected"), k))
        extra = "（选关节用了 %dms；选关节只需 80~120ms，之后才能按 J/K）" % ms if ms > 250 else ""
        return "你只是选中了 %d 号关节 %s（选关节本身不会转动它！）%s；下一步必须 ACTION J <ms> 或 ACTION K <ms>。" % (
            int(k), JOINT_NAMES[idx], extra)
    if k == "H":
        return ("H 已下达：机械臂目标回 HOME（shoulder_lift=-90°, elbow_flex=90°）、升降目标归零（当前 lift_mm=%s）、底盘停止。"
                "回 HOME 是持续趋近，100ms 内不会瞬间到位，要看下一轮 joints_deg 是否继续朝 -90/90 变化。"
                "注意 H 会把升降高度一起清掉。%s" % (after.get("lift_mm"), _guard_note(before, after)))
    if k in ("J", "K"):
        sel = after.get("selected", "")
        jd = after.get("joints_deg", {})
        hold = after.get("holding")
        tw, bw = after.get("tip_world"), before.get("tip_world")
        delta = ""
        if isinstance(tw, dict) and isinstance(bw, dict):
            delta = "本次夹爪中心位移 dx=%.3f dy=%.3f dz=%.3f m。" % (
                float(tw.get("x", 0)) - float(bw.get("x", 0)),
                float(tw.get("y", 0)) - float(bw.get("y", 0)),
                float(tw.get("z", 0)) - float(bw.get("z", 0)))
        guard = _guard_note(before, after)
        return ("所选 %s；动作后 joints_deg=%s，gripper_rad=%s，holding=%s；tip_world=%s，tip_height_above_floor_m=%s。%s%s"
                "（关节动作只改变夹爪位置/朝向，不改变底盘位置。）") % (
            sel, json.dumps(jd, ensure_ascii=False), after.get("gripper_rad"), hold,
            json.dumps(tw, ensure_ascii=False), after.get("tip_height_above_floor_m"), delta, guard)
    if k in ("W", "S", "A", "D"):
        dx = round(after.get("x", 0) - before.get("x", 0), 3)
        dz = round(after.get("z", 0) - before.get("z", 0), 3)
        dist = round((dx * dx + dz * dz) ** 0.5, 3)
        dth = round(((after.get("heading_deg", 0) - before.get("heading_deg", 0) + 540) % 360) - 180, 1)
        free_walk = round(ms / 1000.0 * 0.45, 2)
        walk_note = ("（无阻挡时 W/S 该时长约走 %.2f m；明显更小=被挡住。）" % free_walk) if k in ("W", "S") else ""
        return ("动作前 heading=%.1f（%s）；本次动作后：x=%.2f z=%.2f heading_deg=%.1f（%s）；位移 dx=%.2f dz=%.2f 共 %.2f m，航向变化 %.1f°。%s"
                "提醒：W/S 是机器人朝前/朝后，A 是左转（heading 减小），D 是右转（heading 增大）；不是地图上下左右。speed=%.2f，moving_blocked=%s，impact=%s。" % (
                    before.get("heading_deg", 0), before.get("facing", ""),
                    after.get("x", 0), after.get("z", 0), after.get("heading_deg", 0), after.get("facing", ""),
                    dx, dz, dist, dth, walk_note,
                    after.get("speed", 0), after.get("moving_blocked"), after.get("impact")))
    if k in ("Q", "E", "R", "F"):
        guard = _guard_note(before, after)
        return "动作后 lift_mm=%s，tip_world=%s，tip_height_above_floor_m=%s。%s" % (
            after.get("lift_mm"), json.dumps(after.get("tip_world"), ensure_ascii=False),
            after.get("tip_height_above_floor_m"), guard)
    if k == "SPACE":
        return "已刹车。"
    return ""


def _guard_note(before, after):
    g0, g1 = before.get("arm_guard_blocks_total"), after.get("arm_guard_blocks_total")
    if not (isinstance(g0, (int, float)) and isinstance(g1, (int, float))) or g1 <= g0:
        return ""
    det = after.get("arm_guard_last_detail") or {}
    hit = det.get("item") or det.get("seg") or ""
    return (" ⚠ 本次动作触发机械臂护栏 %d 次（%s）：手臂/夹爪/持物顶到了固定家具（桌沿、墙等），"
            "机器人停在接触位置，这次受阻的运动已被取消（关节/升降可能只执行了一部分，实际变化小于按键时长）；这不等于关节到极限。"
            "现在 E（降低升降）或反向关节键可以立刻让手臂离开；不要连续重复同一个顶着桌沿的键。"
            "如果 H 被挡在半路，先 E 降低升降、或反向收臂，再按 H；或把手臂转到桌子旁边的空处再升降/调整，解除阻挡后再继续。" % (
                int(g1 - g0), hit))


def prompt_for(step, max_steps, budget_s, elapsed, tel, brief, history, last_feedback, invalid_streak, task):
    brief_txt = json.dumps(brief, ensure_ascii=False, indent=1)
    if len(brief_txt) > 18000:
        brief_txt = brief_txt[:18000] + "\n...（简报过长已截断）"
    hist = "\n".join(history[-10:]) if history else "（无）"
    tel_prompt = {k: v for k, v in tel.items() if k not in ("yaw_deg", "keys")
                  and not k.startswith("arm_guard")}
    h = float(tel.get("heading_deg", 0.0))
    controls_now = ("当前 heading_deg=%.1f（%s）：W 会朝%s方向前进；S 会朝%s方向后退；"
                    "A 是左转（朝%s方向转）；D 是右转（朝%s方向转）。A/D 只转向不位移。" % (
                        h, compass(h), compass(h), compass(h + 180), compass(h - 90), compass(h + 90)))
    turn_rows = []
    for d in (0, 45, 90, 135, 180, 225, 270, 315):
        diff = ((d - h + 540.0) % 360.0) - 180.0
        if abs(diff) <= 3:
            turn_rows.append("%s%d°=已对准" % (compass(d), d))
        elif diff > 0:
            turn_rows.append("%s%d°=D %dms" % (compass(d), d, max(80, int(round(diff / 0.0945 / 10.0) * 10))))
        else:
            turn_rows.append("%s%d°=A %dms" % (compass(d), d, max(80, int(round(-diff / 0.0945 / 10.0) * 10))))
    turn_table = "从当前 heading 转到各罗盘方向（按约 94.5°/s 估算的纯转向按键查表，供你选方向时直接查，不是路线建议）：" + "；".join(turn_rows)
    text = (
        "【任务】%s\n"
        "【步数】第 %d / %d 步；已用 %.0fs／预算 %.0fs；连续无效输出 %d 次\n"
        "【当前遥测（朝向看 heading_deg，不要用内部 yaw）】%s\n"
        "【当前按键对应的实际方向（由当前 heading 换算，非建议）】%s\n"
        "【转向查表】%s\n"
        "【上一轮执行结果】%s\n"
        "【最近动作历史】\n%s\n"
        "【当前空间简报 JSON（seed 是先验，model 是你自己维护的内容）】\n%s\n"
        "【十路画面】依次为 front 前视、left 左视、right 右视、rear 后视、arm 机械臂近景、overview 全屋俯视（地面 1m 网格）、top 近距俯视（北在上、地面 1m 网格）、zoomit 夹爪斜俯视（北在上、夹爪居中、10/5cm 网格）、zoomtop 夹爪近垂直俯视（北在上、夹爪居中、10/5cm 网格无斜视压缩）、wrist 腕部相机（沿夹爪朝前，随手臂转动）；每张图前的标签写有相机当时朝向；画面与上面的遥测来自同一时刻。\n"
        "请用画面核对位置，维护简报，然后只输出 NOTE/SET 行和一行 ACTION/WAIT/DONE。"
    ) % (
        task, step, max_steps, elapsed, budget_s, invalid_streak,
        json.dumps(tel_prompt, ensure_ascii=False),
        controls_now,
        turn_table,
        last_feedback or "（首步，无）",
        hist, brief_txt,
    )
    content = [{"type": "text", "text": text}]
    return text, content


def open_page(playwright, headless, url, out_dir):
    profile = HERE / (".chrome-profile-headless" if headless else ".chrome-profile")
    if headless:
        browser = playwright.chromium.launch(
            executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            headless=True,
            args=["--enable-unsafe-swiftshader", "--ignore-gpu-blocklist", "--disable-background-timer-throttling"],
        )
        ctx = browser.new_context(viewport={"width": 1024, "height": 768})
        page = ctx.new_page()
        return browser, ctx, page
    ctx = playwright.chromium.launch_persistent_context(
        str(profile),
        executable_path=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        headless=False,
        viewport={"width": 1024, "height": 768},
        args=[
            "--window-position=40,40", "--window-size=1080,840",
            "--no-first-run", "--no-default-browser-check",
            "--disable-features=Translate,CalculateNativeWinOcclusion",
            "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
        ],
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    for extra in list(ctx.pages)[1:]:
        try:
            extra.close()
        except Exception:
            pass
    return None, ctx, page


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", required=True, help="natural-language task given to the model")
    ap.add_argument("--brief", default=str(HERE / "spatial_brief.json"))
    ap.add_argument("--seed", default=str(HERE / "spatial_brief.seed.json"))
    ap.add_argument("--fresh-brief", action="store_true", help="reset brief from seed before running")
    ap.add_argument("--out", default=str(HERE / "runs" / datetime.now(TZ).strftime("run-%Y%m%d-%H%M%S")))
    ap.add_argument("--url", default="http://127.0.0.1:8787/?view=fpv")
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--max-steps", type=int, default=120)
    ap.add_argument("--max-seconds", type=int, default=900)
    ap.add_argument("--max-invalid", type=int, default=6)
    ap.add_argument("--save-every", type=int, default=1)
    ap.add_argument("--keep-open", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    cams_dir = out_dir / "cams"
    cams_dir.mkdir(parents=True, exist_ok=True)
    run_fh = open(out_dir / "run.log", "a", encoding="utf-8")
    task = args.task.strip()
    (out_dir / "task.txt").write_text(task, encoding="utf-8")
    (out_dir / "prompt_system.txt").write_text(SYSTEM_PROMPT, encoding="utf-8")

    brief_path = Path(args.brief)
    if args.fresh_brief or not brief_path.exists():
        brief = json.loads(Path(args.seed).read_text(encoding="utf-8"))
    else:
        brief = json.loads(brief_path.read_text(encoding="utf-8"))
    brief["active_task"] = task
    brief.setdefault("run", {})["model"] = MODEL_ID
    brief["run"]["started_at"] = now_iso()
    brief["run"]["steps"] = 0
    brief["updated_at"] = now_iso()
    brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")
    (out_dir / "brief_initial.json").write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")

    log("START task=%s model=%s headless=%s out=%s" % (task, MODEL_ID, args.headless, out_dir), out_dir, run_fh)
    trace_fh = open(out_dir / "trace.jsonl", "a", encoding="utf-8")

    def close_all():
        try:
            if not args.keep_open:
                ctx.close()
        except Exception:
            pass
        try:
            if browser:
                browser.close()
        except Exception:
            pass
        trace_fh.close()
        run_fh.close()

    browser = None
    ctx = None
    steps_run = 0
    done = False
    done_text = ""
    t_start = time.time()
    pw = sync_playwright().start()
    try:
        browser, ctx, page = open_page(pw, args.headless, args.url, out_dir)
        page.on("pageerror", lambda e: log("PAGEERROR %s" % e, out_dir, run_fh))
        page.goto(args.url, wait_until="domcontentloaded", timeout=120000)
        ready = False
        for _ in range(140):
            time.sleep(1.0)
            try:
                if page.evaluate("() => !!(window.__SIM__ && window.__SIM__.state)"):
                    ready = True
                    break
            except Exception:
                pass
        if not ready:
            raise RuntimeError("simulator page did not become ready within 140s")
        for _ in range(60):
            try:
                if not page.evaluate("() => !!document.querySelector('#loader') && getComputedStyle(document.querySelector('#loader')).display !== 'none'"):
                    break
            except Exception:
                pass
            time.sleep(0.5)
        page.bring_to_front()
        page.evaluate("() => { const S=window.__SIM__; S.setPip('off'); S.setView('fpv',{instant:true,force:true}); }")
        time.sleep(1.0)
        t_start = time.time()
        history = []
        last_feedback = "（首步，无）"
        invalid_streak = 0
        done = False
        done_text = ""
        steps_run = 0
        prev_sig = None
        repeat_n = 0
        for step in range(1, args.max_steps + 1):
            elapsed = time.time() - t_start
            if elapsed > args.max_seconds:
                last_feedback = "TIMEUP: 超过 %.0fs 预算，停止。" % args.max_seconds
                break
            # 1) real multi-direction observation
            cam_items, cam_meta = shoot(page, out_dir, step, cams_dir)
            tel, raw_state = read_telemetry(page)
            # 2) build prompt from task + brief + telemetry + real frames
            user_text, content = prompt_for(
                step, args.max_steps, args.max_seconds, elapsed, tel, brief,
                history, last_feedback, invalid_streak, task,
            )
            for it in cam_items:
                content.append({"type": "text", "text": "【%s】" % it["name"]})
                content.append({"type": "image_url", "image_url": {"url": it["image_url"]}})
            messages = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": content}]
            (out_dir / ("prompt_step_%03d.txt" % step)).write_text(user_text, encoding="utf-8")
            # 3) model decides
            try:
                text, dt, usage, full = qwen4(messages, max_tokens=360, timeout=420.0)
            except Exception as e:
                log("MODEL ERROR step=%d: %r" % (step, e), out_dir, run_fh)
                last_feedback = "MODEL_ERROR: %r" % (e,)
                invalid_streak += 1
                time.sleep(2.0)
                if invalid_streak >= args.max_invalid:
                    break
                continue
            parsed = parse_output(text)
            (out_dir / ("model_step_%03d.txt" % step)).write_text(text, encoding="utf-8")
            (out_dir / ("model_step_%03d.json" % step)).write_text(
                json.dumps({"model": MODEL_ID, "latency_s": round(dt, 2), "usage": usage, "raw": text, "parsed": parsed},
                           ensure_ascii=False, indent=1), encoding="utf-8")
            log("STEP %03d model %.1fs | %s" % (step, dt, text.replace("\n", " ⏎ ")[:300]), out_dir, run_fh)
            # 4) apply only the model's own brief edits
            applied_notes = []
            for op, kind, name, txt in parsed["notes"]:
                try:
                    r = apply_note(brief, tel, step, kind, name, txt, op == "SET")
                    if r is not None:
                        applied_notes.append(r)
                except Exception as e:
                    log("NOTE parse error: %r (%r)" % (e, (op, kind, name, txt)), out_dir, run_fh)
            if applied_notes:
                brief["run"]["steps"] = step
                brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")
                (out_dir / ("brief_step_%03d.json" % step)).write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")
                log("BRIEF +%d entries" % len(applied_notes), out_dir, run_fh)
            # 5) execute the model's raw low-level action
            action = None
            result = ""
            before = tel
            if parsed["dones"]:
                done = True
                done_text = parsed["dones"][0]
                result = "DONE: " + done_text
            elif parsed["actions"]:
                key, ms = parsed["actions"][0]
                if len(parsed["actions"]) > 1:
                    result += "（忽略了多余的 ACTION 行）"
                if key not in KEY_MAP:
                    result = "INVALID_KEY %r；只允许 W A S D Q E R F J K Z X T G H 1 2 3 4 5 6 SPACE" % key
                    invalid_streak += 1
                elif not (60 <= ms <= 4000):
                    result = "INVALID_MS %r；毫秒需在 80~3000（本步未执行）" % ms
                    invalid_streak += 1
                else:
                    action = {"key": key, "ms": ms}
                    code = KEY_MAP[key]
                    try:
                        page.bring_to_front()
                        page.keyboard.down(code)
                        time.sleep(ms / 1000.0)
                        page.keyboard.up(code)
                        page.wait_for_timeout(180)
                        invalid_streak = 0
                        result = "executed ACTION %s %dms" % (key, ms)
                    except Exception as e:
                        result = "EXEC_ERROR %r" % (e,)
                        invalid_streak += 1
            elif parsed["waits"]:
                ms = max(80, min(4000, parsed["waits"][0]))
                page.wait_for_timeout(ms)
                action = {"wait": ms}
                invalid_streak = 0
                result = "executed WAIT %dms" % ms
            elif parsed["notes"]:
                page.wait_for_timeout(200)
                action = {"wait": 200}
                result = "only NOTE/SET in this turn; harness waited 200ms"
                invalid_streak = 0
            else:
                result = "NO_ACTION: 输出必须有 ACTION/WAIT/DONE，且 KEY/格式合法；本步未执行。"
                invalid_streak += 1
                page.wait_for_timeout(300)
            # 6) observe result
            after, _ = read_telemetry(page)
            (out_dir / "state_last.json").write_text(json.dumps(after, ensure_ascii=False, indent=1), encoding="utf-8")
            stale = False
            if action and "key" in action:
                fb = action_feedback(action, before, after)
                if fb:
                    result = result + " | " + fb
                sig = "%s:%d" % (action["key"], action["ms"])
                if sig == prev_sig:
                    repeat_n += 1
                else:
                    repeat_n = 1
                prev_sig = sig
                changed = any(before.get(k2) != after.get(k2) for k2 in
                              ("x", "z", "heading_deg", "joints_deg", "holding", "lift_mm"))
                stale = (not changed)
                if repeat_n >= 2 and stale:
                    result = ("【循环告警】同一个 ACTION %s %dms 已连续执行第 %d 次，机器人状态与上一轮完全一样（没有位移/转向/关节变化）。"
                              "重复相同动作不会带来任何进展；下一轮必须换一个不同的动作。" % (
                                  action["key"], action["ms"], repeat_n)) + " | " + result
            rec = {
                "step": step, "ts": now_iso(), "task": task, "model": MODEL_ID,
                "model_latency_s": round(dt, 2), "usage": usage,
                "raw": text, "parsed": parsed, "notes_applied": applied_notes,
                "action": action, "result": result,
                "before": before, "after": after, "cams": cam_meta,
                "done": done, "done_text": done_text if done else "",
            }
            trace_fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            trace_fh.flush()
            steps_run = step
            brief["run"]["steps"] = step
            log("     -> %s | pose (%.2f, %.2f) yaw=%.1f hold=%s" % (
                result, after["x"], after["z"], after["yaw_deg"], after["holding"]), out_dir, run_fh)
            if after["toast"]:
                log("        toast: %s" % after["toast"], out_dir, run_fh)
            history.append("step %d: %s | -> %s" % (step, text.replace("\n", " / ")[:200], result))
            last_feedback = result + (" | toast=" + after["toast"] if after["toast"] else "")
            if done:
                break
            if repeat_n >= 5 and stale:
                last_feedback = "LOOP_STOP: 同一无效果动作连续 %d 次，模型陷入重复循环，运行器如实停止（没有脚本兜底）。" % repeat_n
                log("LOOP_STOP repeat_n=%d action=%s" % (repeat_n, action), out_dir, run_fh)
                break
            if invalid_streak >= args.max_invalid:
                last_feedback = "连续无效输出 %d 次，停止（没有脚本兜底）。" % invalid_streak
                break
            if not args.headless and step % max(1, args.save_every) == 0:
                pass
        # final evidence
        elapsed_total = time.time() - t_start
        brief["run"]["steps"] = steps_run
        brief["run"]["finished_at"] = now_iso()
        brief["run"]["done"] = bool(done)
        brief["run"]["done_text"] = done_text
        brief_path.write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")
        (out_dir / "brief_final.json").write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")
        final = page.evaluate("""() => {
          const S = window.__SIM__; const out = {state: S.state(), items: [], catalog: []};
          try { out.catalog = S.physics.catalog(); } catch (e) { out.catalog_error = String(e); }
          try { out.items = (S.physics.items || []).map(it => ({
            id: it.id, name: it.name, room: it.room,
            x: +it.group.position.x.toFixed(3), y: +it.group.position.y.toFixed(3), z: +it.group.position.z.toFixed(3),
            heldBy: it.heldBy || null, level: it.level, surface: it.surface || null, visible: it.group.visible
          })); } catch (e) { out.items_error = String(e); }
          return out;
        }""")
        (out_dir / "final_snapshot.json").write_text(json.dumps(final, ensure_ascii=False, indent=1), encoding="utf-8")
        summary = {
            "task": task, "model": MODEL_ID, "headless": bool(args.headless),
            "started_at": brief["run"].get("started_at"), "finished_at": now_iso(),
            "steps": steps_run, "elapsed_s": round(elapsed_total, 1),
            "model_done": bool(done), "done_text": done_text,
            "final_pose": read_telemetry(page)[0],
            "note": "model_done is the model's own claim; physical verification is in final_snapshot.json and the run report.",
        }
        (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
        log("END steps=%d elapsed=%.1fs done=%s text=%r" % (steps_run, elapsed_total, done, done_text), out_dir, run_fh)
        close_all()
        return 0
    except Exception as e:
        log("FATAL %r" % (e,), out_dir, run_fh)
        try:
            (out_dir / "summary.json").write_text(json.dumps({
                "task": task, "model": MODEL_ID, "headless": bool(args.headless),
                "status": "interrupted_or_crashed", "error": repr(e),
                "steps": steps_run, "elapsed_s": round(time.time() - t_start, 1),
                "model_done": bool(done), "done_text": done_text,
                "note": "run ended before a final_snapshot could be captured; see trace.jsonl and state_last.json",
            }, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass
        try:
            if ctx:
                (out_dir / "fatal_state.json").write_text(json.dumps(read_telemetry(page)[1], ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass
        close_all()
        return 1


if __name__ == "__main__":
    sys.exit(main())
