#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""LEGACY model-autonomous loop (three-camera build) — 未适配当前单路车载相机手动遥控版.

STATUS (2026-12-29, user redirect): the deliverable is now the human remote-control
version with ONE real on-body camera (mast D435).  This runner still captures the old
front/rear/arm three-camera suite and still uses the old gimbal keys, which no longer
exist in the simulator.  It is kept for its parser / brief helpers and future
re-adaptation only; ``main()`` fails fast instead of running a misleading task.

This is NOT a task script.  It has no route, no waypoints, no planner, no
fetch/grasp engine and no action fallback.  It only:
  * opens the real simulator page in a real (visible) Chrome window,
  * (legacy) captured three camera directions and sent them to Qwen4,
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
# Three-camera robot sensor suite: high wide forward driving camera, high wide rear
# (reversing / cross-check) camera, and the third-person arm work camera.  No whole-house
# overview and no top-down/zoom probe cameras are given to the model any more.
CAM_ORDER = ["front", "rear", "arm"]
CAM_SPECS = [
    ("front", "DRIVE_FRONT 驾驶前视", "fpv"),
    ("rear", "DRIVE_REAR 驾驶后视", "rear"),
    ("arm", "ARM 机械臂工作视", "arm"),
]
GRIP_FORCE_KEYS = {1: "Digit7", 2: "Digit8", 5: "Digit9", 10: "Digit0"}

CLEAN_CSS = (
    "body > *:not(#app):not(script):not(style):not(link){display:none !important;}"
)

SYSTEM_PROMPT = """你是 LENEO L-01 单臂移动操作机器人的唯一决策者。你靠装在机器人上的三路真实相机看这个家，靠自己在简报里写下的文字空间记忆认路，自己输出底层按键动作完成用户任务。

硬性要求：没有脚本路线、没有路点、没有户型先验、没有自动规划、没有自动取物、没有自动夹持/自动松爪、没有失败兜底。每一步往哪走、转多少、手臂怎么动、用多大定力夹，都由你自己根据画面和遥测决定；执行器只按你写的动作真实按键。

【三路相机】每一步给你同一时刻的三张图，图上方的标签写出相机名称：
- front（DRIVE_FRONT 驾驶前视）：装在底盘桅杆 1.42m 高、宽角（水平约 88°）、略向下俯 20°，始终朝机器人当前 heading 方向。这是你开车的主视角，能同时看到前方地面、家具、门洞、墙和天花板附近的轮廓。前进（W）前先看它。
- rear（DRIVE_REAR 驾驶后视）：同样高度和宽度，朝 heading+180°（机器人正后方）。倒车、后退（S）前看它，也用来交叉验证：“刚才看到的那件家具是不是在我后面/侧面”。前进时它与 front 合起来能确认两侧有没有擦碰。
- arm（ARM 机械臂工作视）：装在机器人肩后上方的固定第三人称俯视，看整条手臂、夹爪和身前工作区（桌面/地面）。它随底盘平移和转向，但不随夹爪乱跳，适合看夹爪离目标物品差多少、有没有套住。它不能用来判断底盘该往哪开。
画面就是你的眼睛。没有俯视图、没有户型图、没有房间坐标表。不要假装看过没给你的画面。

【没有地图：用文字空间记忆认路】
1) 每次看到新地方，先从画面认出这是什么房间：床/床头柜/衣柜→卧室；灶台/油烟机/橱柜/冰箱→厨房；沙发/电视/茶几→客厅；餐桌/餐椅→餐厅；马桶/淋浴/浴缸/洗手台→卫生间；鞋柜/入户门→玄关。还要认出关键家具和通道：门洞、走廊、落地窗、沙发、电视柜、餐桌等。
2) 用 NOTE/SET 把它写成你自己的话，例如“进门左手是餐桌，餐桌西边是沙发和电视”“从客厅往北走有一条走廊，走廊尽头右手是带床的房间”。记下你看到的门通向哪里、哪个方向能走通、哪里被家具挡住。之后要判断“客厅边上是哪”，就查你自己的这些文字记录，不确定就回去探索确认。
3) 遥测里的 (x,z) 只是底盘里程计：你可以靠它知道自己刚才开了多远、转了多少、计算局部该朝向哪边，但它不是地图，也不代表你已知房间位置。简报里的 seed 只是任务常识（目标长什么样、常见力档位），不含户型或坐标；所有空间知识都要你实际看到后记进 model。
4) 简报只写到普通文本，不要写长篇大论；每发现一个新房间、门/通道或障碍就顺手记一条，不要重复已有的相同内容。

【控制键】每轮只执行一个动作；按下时长为你写的毫秒数。一轮里即使写了多个 ACTION 行，运行器也只会执行第一行、其余全部丢弃并提示你；必须一步一步输出，每轮一行 ACTION。不要输出分析段落、编号列表、标题或 Markdown。
- W / S：底盘沿机器人当前 heading 的前方 / 后方行驶，0.45 m/s（800ms 约 0.33m，起停有加减速，以遥测位移为准）。
- A / D：原地左转 / 右转，94.5°/s（A 使 heading_deg 减小，D 使 heading_deg 增大）；只转不位移。
- Q / E：升降台上升 / 下降，0.25 m/s；R / F：升降 +1cm / -1cm。
- 1~6：选择关节（1 shoulder_pan、2 shoulder_lift、3 elbow_flex、4 wrist_flex、5 wrist_roll、6 gripper）。选关节本身不转动它，只是选中；选中后再按 J/K 才动。
- J / K：所选关节角度增加 / 减少，约 103°/s；选 6 后 J 张开、K 以当前定力闭合。
- ACTION GRIP <N>：直接用 N 牛顿的固定档位夹紧（N 只能是 1、2、5、10）。它是一个完整动作，不要再搭配 6/K。夹爪合拢、真实接触后给出 grip_result 和 holding。
- ACTION OPEN <ms>：张开夹爪并释放（毫秒约 200~1200）。它是一个完整动作，不需要先选 6。
- H：机械臂回 HOME、升降归零、底盘停止；Space：刹车。持物时按 H 会立刻松爪把东西摔下去，搬运中绝对不要按 H。
- Z/X/T/G 是云台观察微调键，本任务每步已给三路画面，通常不需要。

【按键方向是机器人本体方向】heading 是罗盘朝向（0=北、90=东、180=南、270=西；x 向东、z 向南）。W 永远朝当前 heading 走，S 朝反方向走，A/D 只改朝向。不要以为 S 是地图向南、D 是地图向东。当前 step 的提示里附有“本步按键实际方向”和转向查表，照着用即可；动作后看遥测 heading 和位移，确认自己真的动了、朝想要的方向动了。

【定力夹爪：先判断物品，再选 N】夹爪不是靠精密摄像头或毫米级对位，而是靠固定档位“无情夹死”；你只要用 arm 画面把物品大致放进两指之间，再根据物品材质/重量选一个力档。
- 易碎品（红酒杯/玻璃杯/玻璃瓶、陶瓷碗盘、花瓶等玻璃或陶瓷器皿）：选 1N 或 2N。夹得住，但 5N/10N 会把它夹碎；夹碎后 grip_result 会写“夹碎了”，该物品会从场景中消失，只能换一件。
- 软、轻的物品（餐巾、布、抱枕、枕头、纸袋等）：1N 足够。
- 普通日用物品（塑料、木制、金属小件、书本等）：一般 2N。
- 重物（约 2kg 以上，如小家电、较重箱盒）：需要 5N 或 10N；力太小会夹不住，grip_result 会写“夹不住 X（至少需要 xN）”，按提示换更大的档。
- 夹取前先在 arm 画面里看目标是谁、是什么材质；拿不准就先用较小力试一次，读 grip_result 再调整。同一个物品/站位不要反复试超过约 3 次。
- 夹住后看 holding 是否出现物品名；搬运途中夹爪保持闭合，不要再 OPEN 或 H。只有到目标位置要放下时才用 OPEN。注意：想主动松开时 OPEN 400 通常不够（夹爪只张到约 0.5 rad，仍会带着物品）；要 ACTION OPEN 900 并以下一帧 holding 为空为准。若夹错东西，同样 OPEN 900，确认 holding 为空后再重新对准；holding 仍非空时直接 GRIP 不会换成新物品。
- 松开后 grip_result 可能还保留上次夹持结果，判断是否还拿着只看 holding 是否为空、画面里物品是否已离开夹爪。

【取物：粗对准即可】你不需要网格、俯视图或毫米级对位。用 arm 画面 + 遥测里的 tip_world / tip_height_above_floor_m / joints_deg 操作：
- 先看 arm 画面确认目标物品相对夹爪在前后、左右、高低的哪一边，再用关节和升降把夹爪移过去。红酒杯是深红色玻璃高脚杯（红色杯身+细脚+圆底座）；桌上也可能有黄铜烛台、陶瓷碗、花瓶、餐垫等，别抓错。起步时手臂还折叠在 HOME、夹爪离桌面物品还远，先别急着 GRIP，要先把手臂真正伸到物品处。
- 【机械臂伸到身前的通用几何（重要，按关节角判断）】HOME 时 shoulder_lift=-90°（大臂下垂）、elbow_flex=+90°（前臂折回），夹爪折叠在身前约 0.35m、离地约 0.65m。
  · 只按 2 号 J 抬 shoulder_lift 而 elbow 仍折着 +90° 时，夹爪会先向身体收回并降到约 0.5m，这是正常折叠姿态，不是“抬高失败”，也够不到桌上物品。
  · 要真正伸到前方：先把 2 号 shoulder_lift 用 J 加到约 +70°~+90°（从 -90° 起约 1.6~1.9 秒；先 ACTION 2 100 选中，下一轮 ACTION J 1800；也可以直接写 ACTION 2 J 1800，运行器会先选中 2 再按住 J 1.8 秒），再选 3 号 elbow_flex 用 K 从 +90° 减到约 -80°~-95°（约 1.6~1.9 秒；ACTION 3 100 然后 ACTION K 1800，或 ACTION 3 K 1800）。伸肘途中夹爪会先降到约 0.3m 再向前抬平，这是必经中段，看 joints_deg.elbow_flex 是否到 -80° 以下再判断。
  · 伸直后（lift=0）夹爪约在身前 0.58m、离地约 0.62m，还低于桌面红酒杯杯身（约 0.84m）。用 Q 把升降抬高（约 0.25m 需 Q 约 900~1100ms）把 tip_height_above_floor_m 提到目标高度附近（高脚杯约 0.83~0.85m；其它物品看画面估算）。
  · 伸出的手臂若在桌面投影内/桌沿下方，Q 会被桌沿挡住（反馈出现“本次动作触发机械臂护栏”，lift 只升到约 0.65~0.70m 就停）。这时只摆 30°~60° 往往还在桌沿内：把 1 号 shoulder_pan 继续摆到接近侧方，通常 pan 约 -80°~-110°（朝东时 K 向北摆）或 +80°~+110°（J 向南摆），让整条手臂基本指向桌子侧面以外，再按 Q。判断是否离开只看最近一次动作反馈：换了 pan 或高度之后，之前“被挡”的结论作废，必须重新按一次 Q 验证（不要没试就说仍被挡）。Q 成功时 lift_mm 会连续增加、tip_height 明显升到 0.8m 以上。
  · 升到 tip_height≈0.83~0.85m（物品中心高度）后，用 shoulder_pan 从侧面慢慢摆回桌子方向（朝东时 J 往回摆），同时看 arm 画面：当目标红酒杯的红色杯身出现在夹爪两指之间/正下方附近时停下（通常在 pan 回到 0~40° 一带），不要扫过桌面撞到其它东西。若 Q 到位时手臂仍低于 0.80m 就继续换侧或微调，不要在 0.67m 高度直接 GRIP。
  · 1 号 shoulder_pan 让整条伸出的手臂水平划弧（J 向底盘右侧/朝东时偏南，K 向左侧/朝东时偏北），不改变伸展长度和高度；用 200~600ms 小步调到目标左右位置。2 号 shoulder_lift、3 号 elbow_flex 影响前后和高度；3 号已选中时再按 3 无效，直接 J/K。
- 手臂大致伸直、夹爪在物品上方时，看 tip_world 的 x,z 与物品位置，再看 tip_height_above_floor_m：夹爪中心高度接近物品中心高度即可。偏差 1~3cm 就能试夹，不必反复调。每次 J/K 后看 tip_world 与 arm 画面，判断是不是朝目标靠近；不要盲目重复同一个方向。
- 看 arm 画面，杯身/物品大致在两指之间（不需要正好压在中心）就可以 ACTION GRIP 2（易碎品）。读反馈：
  - holding 出现物品名、grip_result 写“已用 2N 夹住 X”＝成功；
  - “夹空：两指之间没有物品”＝位置或高度没对上，先 ACTION OPEN 400 张开，再微调（前后/左右/高低）重试；
  - “夹不住 X（至少需要 xN）”＝物件太重，换 5 或 10N；
  - “夹碎了”＝力太大，该物品已损坏，记进简报，换一件或如实汇报。
- 桌面和桌沿会挡手臂：手臂在桌面投影内时升降可能被桌沿挡住，反馈里出现“本次动作触发机械臂护栏”就是这个意思；不要把被挡当成关节极限，反向操作或先把手摆到桌旁空处再升降。反馈里没有“本次动作触发”就说明当前没有被护栏卡住。
- 持物时不要把手臂猛收、猛转或按 H；刚夹住还在桌边时，先用 Q 把升降抬高 5~10cm 让物品离桌（看 tip_height 增加、holding 仍为物品），再用 2 号 K 慢慢收肩到约 -60°~-75°（让杯子靠近身体、远离桌沿），然后才慢慢转向/开走，转向时用小角度（A/D 300~500ms）分步转。若收臂时提示顶到家具，就先别收，保持姿态先 Q 抬高。不要把杯子压回桌沿高度。

【搬运与导航：像人开车一样，用前后视 + 文字记忆】
- 起步先看 front 和 arm：确认前方通道和要去的大致方向。你还没探索过这个家，主卧在哪要自己边开边找；不要假设它在某个坐标。
- 行驶时每次 W/S 建议 300~900ms，边开边看遥测位移和下一帧 front/rear；若位移明显小于 0.45m/s×时长（被挡、impact 高、moving_blocked），说明前方有家具/墙，不要继续顶：可以 S 小退、看 rear，或转向另一侧绕开。
- 同一个方向连续 2 次被挡就换方向；窄门/走廊先大致正对通道再慢速直行通过，蹭到门框就退一点重新对准。家具之间过不去就沿空地绕，别假设两点直线可达。
- 不要为了把门洞/通道对准到画面正中心而在原地左右来回转：门洞只要出现在 front 画面里（哪怕偏左或偏右），就保持当前或只微调一次航向，直接 W 前进 600~1000ms 靠近，接近门框再小修正。如果你已经原地转了 2 个来回还没有前进，下一步禁止再只转不走的动作（A/D），必须改成 W 或 S 产生真实位移来验证。每次转向后都要用位移判断是否真的在接近目标。
- 找房间时门洞可能在你侧面而不是正前方；扫视最多 2~3 次就必须选一个方向开出去。不要因为 front 画面先出现某扇门就认定它是主卧——看到沙发、餐桌、厨房说明还在公共区，卧室入口一般要通过走廊/门洞继续找；看到床才算找到卧室。
- 8 方向测距 range_sensors_m 是本体周围原始距离（米），6.0 表示至少 6m 内无遮挡；可用来判断哪边有空间，但只是读数不是路线。
- 可以倒车：看 rear 确认后方通道，S 是朝 heading 反方向后退，heading 不变；倒车时更要慢。
- 持物经过门洞、沙发、餐桌等窄处时慢一点、角度小一点；提示“持物顶到家具”就说明摆动弧线碰到了东西，先退一点或往空旷侧转，不要硬蹭。
- 边走边把新发现写进简报：到了哪个房间、看到什么家具、哪边有门/通道、哪边被挡。找主卧就靠这些文字线索 + 当前画面判断；如果转了一圈回到记为“客厅”的地方，就说明该换一个方向的门探索。
- 找到带床的卧室后，先把机器人停稳，看 arm 画面确认下方/床边是安全、可放置的表面或地面；把杯子降到较低位置（用 E/F 或收臂降低 tip 高度，约 0.2~0.5m 或接近地面），然后 ACTION OPEN 900 松开（夹爪必须张开超过 1.0 rad 才会脱手；400ms 只张到约 0.5 rad，物品不会掉）。看下一帧：holding 必须为空、红酒杯确实落在该房间内、没有继续跟着夹爪走；若 holding 仍非空，再 ACTION OPEN 800，直到 holding 为空，才输出 DONE。

【空间简报】每步会给你当前简报 JSON：seed 是任务常识（不含户型/坐标），model 是你自己维护的文字记忆。用这些行记录（可与动作同一轮输出）：
NOTE room:<房间名> = <你实际看到的房间特征、家具、位置关系>
NOTE object:<物品名> = <位置、外观、拿取状态>
NOTE link:<连接名> = <你实际走过/看到的门、走廊、通道>
NOTE hazard = <挡路的家具、窄处、易卡点>
NOTE task = <任务进展/下一步计划>
NOTE summary = <当前对空间与任务的总判断>
SET room:<房间名> = <覆盖原内容>
SET object:<物品名> = <覆盖原内容>
SET link:<连接名> = <覆盖原内容>
SET hazard = <覆盖该层障碍列表>
SET summary = <覆盖总结>
运行器只解析并存储你的 NOTE/SET，不替你写空间内容。发现之前的记录与画面不符，用 SET 修正。不要重复写相同内容。

同类物品有多件时，拿任意一件实际夹住的即可。

【输出格式】只输出下列行，不要解释、不要 Markdown 代码块、不要编号：
[可选若干行 NOTE/SET]
ACTION <KEY> <毫秒>     或     WAIT <毫秒>     或     DONE <说明>
KEY 可以是：W A S D Q E R F J K Z X T G H 1 2 3 4 5 6 SPACE；也允许合并的 ACTION <1-6> J|K <毫秒>（例 ACTION 2 J 1800，表示先选中 2 号关节再按住 J 1800ms）。另外：
ACTION GRIP <1|2|5|10>        （数字是牛顿，不是毫秒）
ACTION OPEN <毫秒>            （约 200~1200）
其余按键毫秒范围 80~3000（选关节用 80~150ms）。
示例（仅格式）：
NOTE object:红酒杯 = 在餐桌上，深红色高脚杯，易碎
ACTION GRIP 2

【何时 DONE】只有当你确认：目标物品被你实际夹住并带到了主卧、已放下、holding 为空、画面里物品确实在卧室内，才输出 DONE。未完成不要 DONE；诚实继续尝试，或把遇到的困难写入简报。"""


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
        "grip_force_n": r.get("gripForceN"),
        "grip_result": r.get("gripResult") or "",
        "grip_broken": r.get("gripBroken"),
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
    """Capture the three real robot cameras (driving front, driving rear, arm work)."""
    cams_dir.mkdir(parents=True, exist_ok=True)
    clean_css(page)
    # Rendering is paused while the model thinks and while keys are held, so the
    # browser spends its frames only on physics (real-time key timing).  Turn it
    # back on for the few hundred ms needed to screenshot the three real cameras.
    page.evaluate("() => window.__SIM__.setRenderEnabled(true)")
    page.wait_for_timeout(220)
    raw_yaw = page.evaluate("() => window.__SIM__.state().robot.yaw")
    heading0 = (180.0 - math.degrees(float(raw_yaw))) % 360.0
    cam_headings = {"front": heading0 % 360.0, "rear": (heading0 + 180.0) % 360.0}
    captured = {}
    sheet_tiles = []
    for name, label, view in CAM_SPECS:
        if view == "fpv":
            page.evaluate("() => { const S=window.__SIM__; S.clearObserve(); S.setFpvCam(0,0); S.setView('fpv',{instant:true,force:true}); }")
        else:
            page.evaluate("(v) => { const S=window.__SIM__; S.clearObserve(); S.setView(v,{instant:true,force:true}); }", view)
        page.wait_for_timeout(520 if view == "arm" else 260)
        png = page.locator("canvas").screenshot(type="png")
        captured[name] = Image.open(io.BytesIO(png)).convert("RGB")
    # leave the visible window on the forward driving camera
    page.evaluate("() => { const S=window.__SIM__; S.clearObserve(); S.setFpvCam(0,0); S.setView('fpv',{instant:true,force:true}); }")
    page.wait_for_timeout(160)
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
    # 3-up contact sheet for evidence / human review
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 22)
    except Exception:
        font = ImageFont.load_default()
    labels = {"front": "DRIVE_FRONT 驾驶前视（高位宽角 1.42m，朝前）",
              "rear": "DRIVE_REAR 驾驶后视（高位宽角，朝后/倒车）",
              "arm": "ARM 机械臂工作视（第三人称，看手臂/夹爪/前方工作区）"}
    cols = 3
    rows = 1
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
        # compact form written by some models: select joint N and immediately move it
        m = re.match(r"^(ACTION|HOLD)\s+([1-6])\s+(J|K)\s+(\d+)\s*(?:ms)?$", s2, re.I)
        if m:
            actions.append((m.group(2) + "+" + m.group(3).upper(), int(m.group(4))))
            continue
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
    if "+" in k:
        sel, press = k.split("+", 1)
        jd = after.get("joints_deg", {})
        return ("已先选中 %s 号关节再按 %s %dms；动作后 joints_deg=%s，tip_world=%s，tip_height_above_floor_m=%s，holding=%s。%s"
                "（也可以分两轮写：先 ACTION %s 100，下一轮再 ACTION %s <ms>；两种写法等价。）") % (
            sel, press, ms, json.dumps(jd, ensure_ascii=False), json.dumps(after.get("tip_world"), ensure_ascii=False),
            after.get("tip_height_above_floor_m"), after.get("holding"), _guard_note(before, after), sel, press)
    if k == "GRIP":
        f = action.get("force")
        res = after.get("grip_result") or "（无夹持结果）"
        return ("定力夹持 %sN 已执行：grip_result=%s；holding=%s，gripper_rad=%s。"
                "若 holding 为空，看 grip_result 判断是夹空、力不够还是夹碎；下一次改位置/高度或改力档，不要原样重复。%s") % (
            f, res, after.get("holding"), after.get("gripper_rad"), _guard_note(before, after))
    if k == "OPEN":
        return ("夹爪已张开 %dms：holding=%s，gripper_rad=%s；若刚才持物，物品会落到下方表面，"
                "请以下一帧画面和 holding 为准确认是否真的放下了。") % (
            ms, after.get("holding"), after.get("gripper_rad"))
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
        "【当前空间简报 JSON（seed 是任务常识，不含户型/坐标；model 是你自己维护的文字空间记忆）】\n%s\n"
        "【三路画面】依次为 front 驾驶前视（高位宽角、朝当前 heading，前进主视角）、rear 驾驶后视（朝 heading+180°，倒车与交叉验证）、arm 机械臂工作视（固定第三人称俯视手臂、夹爪与身前工作区，不要用它判断底盘方向）；每张图前的标签写有相机名称；画面与上面的遥测来自同一时刻。\n"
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
    print(
        "[autonomy_agent] 未适配当前单路车载相机手动遥控版；自主端到端任务已按用户要求暂缓。"
        "它仍是旧 front/rear/arm 三路 + 云台 runner，当前请使用 http://127.0.0.1:8787/ 的人工遥控页面。"
        "详见 AUTONOMY.md。",
        file=sys.stderr,
    )
    return 2


def _legacy_main_unused():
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
        rot_streak = 0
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
                if "+" in key:
                    sel_key, press_key = key.split("+", 1)
                    if sel_key in "123456" and press_key in ("J", "K") and (60 <= ms <= 4000):
                        action = {"key": key, "ms": ms}
                        try:
                            page.bring_to_front()
                            page.keyboard.press(KEY_MAP[sel_key])
                            time.sleep(0.08)
                            page.keyboard.down(KEY_MAP[press_key])
                            time.sleep(ms / 1000.0)
                            page.keyboard.up(KEY_MAP[press_key])
                            page.wait_for_timeout(160)
                            invalid_streak = 0
                            result = "executed ACTION %s %dms（先选中 %s 号关节，再按 %s）" % (key, ms, sel_key, press_key)
                        except Exception as e:
                            result = "EXEC_ERROR %r" % (e,)
                            invalid_streak += 1
                    else:
                        result = "INVALID_ACTION %r；合并写法只支持 ACTION <1-6> J|K <80~3000>" % key
                        invalid_streak += 1
                elif key not in KEY_MAP:
                    if key == "GRIP":
                        if ms not in GRIP_FORCE_KEYS:
                            result = "INVALID_FORCE %r；GRIP 后只能写 1、2、5 或 10（N）" % ms
                            invalid_streak += 1
                        else:
                            action = {"key": "GRIP", "force": ms, "ms": 120}
                            try:
                                page.bring_to_front()
                                code = GRIP_FORCE_KEYS[ms]
                                page.keyboard.down(code)
                                time.sleep(0.12)
                                page.keyboard.up(code)
                                page.wait_for_timeout(650)
                                invalid_streak = 0
                                result = "executed ACTION GRIP %dN" % ms
                            except Exception as e:
                                result = "EXEC_ERROR %r" % (e,)
                                invalid_streak += 1
                    elif key == "OPEN":
                        if not (60 <= ms <= 2000):
                            result = "INVALID_MS %r；OPEN 的毫秒需在 80~1500" % ms
                            invalid_streak += 1
                        else:
                            action = {"key": "OPEN", "ms": ms}
                            try:
                                page.bring_to_front()
                                page.keyboard.press("Digit6")
                                time.sleep(0.08)
                                page.keyboard.down("KeyJ")
                                time.sleep(ms / 1000.0)
                                page.keyboard.up("KeyJ")
                                page.wait_for_timeout(500)
                                invalid_streak = 0
                                result = "executed ACTION OPEN %dms" % ms
                            except Exception as e:
                                result = "EXEC_ERROR %r" % (e,)
                                invalid_streak += 1
                    else:
                        result = "INVALID_KEY %r；只允许 W A S D Q E R F J K H 1~6 SPACE GRIP OPEN" % key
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
                # Observation only: flag in-place spinning (turning A/D without moving).
                # This does not choose a direction or perform any fallback; it only tells
                # the model what the telemetry shows so it can break the loop itself.
                moved = (abs(after.get("x", 0) - before.get("x", 0)) + abs(after.get("z", 0) - before.get("z", 0))) > 0.03
                if action["key"] in ("A", "D") and not moved:
                    rot_streak += 1
                else:
                    rot_streak = 0
                if rot_streak >= 4:
                    result += (" 【原地打转告警】你已连续 %d 步只在原地转向(A/D)、位置没有变化。继续只转头不会让你靠近任何房间；"
                               "下一轮必须用 W 或 S 产生真实位移来验证一条路（方向由你自己根据前后视和测距决定）。" % rot_streak)
                sig = "%s:%s" % (action["key"], action.get("force", action["ms"]))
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
