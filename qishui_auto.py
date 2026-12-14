# -*- coding: utf-8 -*-
"""
汽水音乐自动看广告（纯 UI 自动化）

通道：
  主通道 —— adb exec-out screencap + RapidOCR（视频广告是持续渲染的 SurfaceView，
            uiautomator 等不到 idle，实测必然失败，所以 OCR 才是主通道）
  可选   —— adb shell uiautomator dump（部分设备/静态页可用，启动时自动探测，
            连续失败会自动关闭）
  附加   —— input keyevent 164 静音（退出恢复）

声明：只点击界面上真实存在的按钮，不修改 App、不伪造广告观看进度、不加速播放。
      广告该播多久还是多久，本脚本只负责替你点“领取奖励 / 继续观看 / 跳过”。
"""
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime

# Windows 控制台默认 GBK，强制 UTF-8 避免中文 print 报错
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# ================== 配置区 ==================
# 领奖目标（按优先级，先点靠前的）
REWARD_TARGETS = ["领取奖励", "继续观看"]
# 关闭类目标：广告结束页右上角的「领取成功 ×」胶囊，点它才会关掉广告、弹出奖励弹窗
# 注意：实测 22.0.0 的挽留弹窗里有「坚持退出」（在「领取奖励」正下方 y≈1722 vs 1547），
# 点它会放弃奖励，所以绝不能加进 CLOSE_TARGETS，靠 ROI + 领奖优先兜住。
CLOSE_TARGETS = ["领取成功", "退出不看了"]
# 「xx秒后 / xx s 后进入直播间 [取消]」：文字需同时含倒计时和「进入直播间」，
# 避免把普通横幅「点击进入直播间」也当成自动跳转

# 跳过目标（仅当广告本身允许跳过时才会出现）
SKIP_TARGETS = ["跳过广告", "跳过", "关闭广告"]
ENABLE_SKIP = False         # 实测 22.0.0：跳过会把奖励点没，默认关

USE_UIAUTOMATOR = False     # True / False / "auto"。默认关：它看不到弹窗等覆盖层，会抢占 OCR
OCR_SCORE = 0.5             # OCR 置信度下限
FUZZY = True                # 允许轻微识别误差
POLL_INTERVAL = 0.1         # 每轮间隔（截图+OCR 本身约 0.8~1.5s）
IDLE_HOLD = 3.0             # 画面一帧不差时，多等这么久再扫（静止画面不会自己长出按钮）
MAX_IDLE_SECONDS = 180      # 连续这么久没有任何可点目标就自动收工退出。
                            # 实测满 30 天后回到主界面，主界面上没有第二链入口
                            # （「看N个视频享无损音质」只在终点弹窗里），
                            # 继续跑就是无限空转，白耗 CPU 和电。0 = 永不退出。
COUNTDOWN_CHUNK = 5.0       # 广告倒计时期间，每这么多秒才重新截图识别一次（0.1s 轮询纯属浪费）
CLICK_COOLDOWN = 1.0        # 点击后冷却；中低端机 0.4 会重复点击（见 issue #5）
MUTE_ON_START = True        # 广告期间自动静音，Ctrl+C 退出时恢复原音量
OCR_MAX_WIDTH = 640         # 实测 480~720 耗时几乎无差（约 1.2s）且节点数相同，640 为折中
SAVE_CLICK_DEBUG = True     # 命中时保存标注截图
DEBUG_KEEP = 200            # 标注截图最多保留多少张（跑一整晚不清理会塞满磁盘）
DEBUG_MAX_WIDTH = 720       # 标注图缩放宽度：原图 1272 宽单张 1.6MB，200 张就是 320MB；
                            # 缩到 720 后约 0.5MB，足够看清十字有没有点偏
DUMP_PATH = "/sdcard/qishui_dump.xml"
UIA_TIMEOUT = 4             # uiautomator 单次超时；失败会浪费这么久，所以探测后就别频繁试
UIA_MAX_FAIL = 3            # 连续失败几次后自动关闭 uiautomator

# 各目标允许点击的区域（相对屏幕宽高 0~1）
TARGET_ROI = {
    "领取奖励": {"x": (0.20, 0.80), "y": (0.35, 0.72)},
    "继续观看": {"x": (0.20, 0.80), "y": (0.35, 0.72)},
    "领取成功": {"x": (0.55, 1.00), "y": (0.00, 0.20)},
    "退出不看了": {"x": (0.00, 1.00), "y": (0.80, 1.00)},
    "坚持退出": {"x": (0.20, 0.80), "y": (0.50, 0.75)},
    "跳过广告": {"x": (0.55, 1.00), "y": (0.00, 0.20)},
    "跳过":     {"x": (0.55, 1.00), "y": (0.00, 0.20)},
    "关闭广告": {"x": (0.55, 1.00), "y": (0.00, 0.20)},
}
CENTER_TARGETS = {"领取奖励", "继续观看"}

# ---- 广告素材噪声词：整段里出现这些词，说明是广告文案/落地页，不是 App 自己的按钮 ----
# 实测 22.0.0 的滴滴代驾广告里有「领取新人奖励>>」，原逻辑 b in a 会把它当成「领取奖励」
# 直接点进广告落地页。ROI 拦不住（它就在屏幕中间），必须靠语义排除。
# 注意：只放广告专属词，别放「奖励」「领取」这类按钮本身会用的字。
AD_NOISE = ["新人", "下载", "查看详情", "立即", "专享", "优惠", "链接", "领取更多", "免费试听"]

# 目标文字允许被 OCR 多读出的字数（防止「领取新人奖励」这种嵌词命中「领取奖励」）
MAX_EXTRA_CHARS = 1

# 领奖类按钮必须落在屏幕中心附近（相对宽高），进一步排除贴边的广告条
CENTER_BOX = {"x": (0.28, 0.72), "y": (0.35, 0.75)}

# 实测 22.0.0 的「恭喜获得 第N日畅听」终点弹窗：没有任何领奖按钮
# （「提醒我每天来」是订阅提醒，不是领奖），脚本会一直空转。
# 只认这两个词同时出现 —— 主界面常驻的「免费听30天」按钮不能算终点，
# 否则会在主界面乱按 BACK。检测到终点弹窗就按一次 BACK，实测能干净回到播放页。
FINALE_MARKERS = ["恭喜获得", "权益截止"]
FINALE_DISMISS = True

# 满 30 天后 App 开第二条链：弹窗/主界面底部的「看2个视频享今日无损音质」。
# 点它进的是同一套「倒计时 → 领取成功 → 领取奖励」循环，奖励是「第N日无损音质」。
# 实测一路领到「第3日无损音质」，所以默认开；不想碰就改 False。
EXTRA_ENTRY_RE = re.compile(r"看\d+个视频享.{0,6}(无损|音质|免费|听)")
EXTRA_ENTRY_ROI = {"x": (0.15, 0.85), "y": (0.88, 0.96)}   # 只认屏幕最底部那条
EXTRA_ENTRY_COOLDOWN = 12.0   # 点一次要等广告起来，别连点重复进入
ENABLE_EXTRA_CHAIN = True

# 主界面那个常驻的「免费听30天」是第二链的**入口开关**：点它才弹出带
# 「看2个视频享今日无损音质」的弹窗。脚本退回主界面后如果不去点它，
# 就只能干等到超时。实测今日两条链领完后确实会停在这里。
# 所以：空闲超过 REENTER_AFTER 秒就试着点一次入口，弹窗里没有第二链按钮
# 就说明今天真领完了。REENTER_MAX 次后收工，避免「点→BACK→点」无限循环。
MAIN_ENTRY_TEXT = "免费听30天"
MAIN_ENTRY_ROI = {"x": (0.55, 0.95), "y": (0.76, 0.86)}
REENTER_AFTER = 25.0
REENTER_MAX = 3

# ---- 直播间兜底 ----
# 实测缺口：直播类广告会**自己**把手机带进直播间（不是脚本误点，那一轮 debug_clicks 为空），
# 进去之后屏幕上只有「更多直播 / 人气榜 / 说点什么 / 欢迎来到直播间」这类直播 UI，
# 没有任何领奖目标 → 脚本无限空转，广告链就此断掉。
# 原逻辑只拦「xx秒后进入直播间[取消]」这种还没跳的倒计时，跳进去就没辙了
# （它指望的「退出不看了」这次 OCR 压根没读到）。
# 这里改成：命中足够多直播 UI 特征词就按 BACK。实测 BACK 三次能退回 ExcitingVideoActivity。
LIVE_ROOM_MARKERS = ["欢迎来到直播间", "本场点", "说点什么", "更多直播", "人气榜",
                     "小时榜", "关注主播", "礼物", "来了"]
LIVE_ROOM_MIN_HITS = 3        # 至少命中 3 个特征词才判定为直播间，避免误伤广告页
LIVE_ROOM_BACK_MAX = 4        # 连续 BACK 次数上限，超了就交给人（防止在 App 外层乱退）
# ===========================================

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEBUG_DIR = os.path.join(SCRIPT_DIR, "debug_clicks")

click_seq = 0
ocr_engine = None
screen_cache = None
muted = False
saved_volume = None
uia_ok = None
uia_fails = 0
last_click = {"target": None, "x": -1, "y": -1, "ts": 0.0}
last_extra_ts = 0.0   # 上次进入第二链 / 关终点弹窗的时间，用于冷却
live_backs = 0        # 本次卡直播间已连续按 BACK 的次数
reenter_count = 0     # 已从主界面重开弹窗的次数
productive_ts = 0.0   # 最后一次「有产出」时刻（点中按钮 / 读到倒计时）


def idle_seconds():
    """距离上次有产出过了多久。主循环每轮会更新 productive_ts。"""
    if not productive_ts:
        return 0.0
    return time.time() - productive_ts


# ------------------------- adb 基础 -------------------------
def adb(args, binary=False, timeout=20):
    """执行 adb 命令，失败/超时返回 None"""
    try:
        r = subprocess.run(["adb"] + args, capture_output=True, timeout=timeout)
        if r.returncode != 0:
            return None
        return r.stdout if binary else r.stdout.decode("utf-8", "ignore")
    except Exception:
        return None


def screen_size():
    """返回逻辑分辨率 (宽, 高)。
    注意：wm size 可能同时有 Physical 和 Override，screencap / input tap 用的是
    Override（逻辑分辨率），所以取最后一个匹配值。"""
    global screen_cache
    if screen_cache:
        return screen_cache
    out = adb(["shell", "wm", "size"]) or ""
    ms = re.findall(r"(\d+)x(\d+)", out)
    screen_cache = (int(ms[-1][0]), int(ms[-1][1])) if ms else (1080, 2400)
    return screen_cache


def set_screen_size(w, h):
    global screen_cache
    if w and h:
        screen_cache = (int(w), int(h))


# ------------------------- 文字匹配 -------------------------
def normalize_text(s):
    if not s:
        return ""
    s = s.strip().replace(" ", "").replace("\u3000", "")
    s = re.sub(r"[×xX✕✖·•\|丨\[\]【】()（）\d:：，,。.]+$", "", s)
    s = re.sub(r"^[×xX✕✖·•\|丨]+", "", s)
    s = s.replace("领収", "领取").replace("领职", "领取").replace("领敢", "领取")
    s = s.replace("奨", "奖").replace("奬", "奖").replace("勵", "励")
    return s


def text_match(recognized, target):
    a = normalize_text(recognized)
    b = normalize_text(target)
    if not a:
        return False
    if a == b or b in a:
        return True
    # 识别结果比目标短时，只允许 3 字以上的子串（避免“广告”误配“关闭广告”）
    if len(a) >= 3 and a in b:
        return True
    if not FUZZY:
        return False
    hit = sum(1 for ch in b if ch in a)
    return hit >= max(2, len(b) - 1)


def in_roi(cx, cy, sw, sh, target):
    roi = TARGET_ROI.get(target, {"x": (0.0, 1.0), "y": (0.0, 1.0)})
    (x0, x1), (y0, y1) = roi["x"], roi["y"]
    return x0 * sw <= cx <= x1 * sw and y0 * sh <= cy <= y1 * sh


def is_ad_copy(label):
    """判断这段 OCR 文字是不是广告素材文案，而不是 App 的按钮。
    实测 22.0.0：广告里有「领取新人奖励>>」「点击视频下方链接」「立即下载」，
    原逻辑会把第一条当成「领取奖励」，一点就跳进广告落地页，奖励拿不到。"""
    a = normalize_text(label)
    if not a:
        return False
    if any(w in a for w in AD_NOISE):
        return True
    # 「33秒后可领取奖励」这类倒计时提示不是按钮
    if re.search(r"\d+\s*[秒sSｓＳ]", a) and ("后" in a or "可" in a):
        return True
    return False


def target_hit(label, target):
    """文字是否算命中目标，带长度约束。返回 (bool, 精确度) ，精确度越大越可信。"""
    a = normalize_text(label)
    b = normalize_text(target)
    if not a or not b:
        return False, 0.0
    if not text_match(a, b):
        return False, 0.0
    # 嵌词保护：目标 4 字，识别结果却长出一截，多半是广告文案里嵌了这几个字
    if len(a) > len(b) + MAX_EXTRA_CHARS:
        return False, 0.0
    if a == b:
        return True, 3.0
    if b in a:
        return True, 2.0
    return True, 1.0


# ------------------------- 通道一：OCR（主） -------------------------
def ocr_available():
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        from rapidocr_onnxruntime import RapidOCR  # noqa: F401
        return True
    except Exception:
        return False


def get_ocr():
    global ocr_engine
    if ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR
        ocr_engine = RapidOCR()
    return ocr_engine


def screenshot_hash():
    """返回 (img, md5)。md5 直接算 PNG 字节，比算像素数组便宜得多，
    用于「画面静止就降频」，省掉视频广告期间的无意义 OCR。"""
    import hashlib
    import cv2
    import numpy as np
    data = adb(["exec-out", "screencap", "-p"], binary=True, timeout=10)
    if not data:
        return None, None
    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is not None:
        h, w = img.shape[:2]
        set_screen_size(w, h)
    return img, hashlib.md5(data).hexdigest()


# 分区 OCR 实测结论（OnePlus PLC110, 1272x2800, W=640）：
#   全屏一次  1.71s / 11 条
#   拆两块    2.56s / 12 条   ← 更慢，且把「领取成功 ×」从中间切断，坐标偏 35px
# RapidOCR 每次调用有固定的 det 预处理开销，拆两次不如拆一次。所以默认全屏。
# 只有设备真的很慢（OCR > 3s）时才把 OCR_ZONES 改成 [(0.0, 0.24), (0.28, 0.82)]。
OCR_ZONES = None


def _ocr_region(img, y0, y1):
    import cv2
    import numpy as np
    h, w = img.shape[:2]
    crop = img[int(y0 * h):int(y1 * h)]
    ch, cw = crop.shape[:2]
    scale = 1.0
    if cw > OCR_MAX_WIDTH:
        scale = OCR_MAX_WIDTH / float(cw)
        crop = cv2.resize(crop, (int(cw * scale), int(ch * scale)), interpolation=cv2.INTER_AREA)
    result, _ = get_ocr()(crop, use_cls=False)
    if not result:
        return []
    inv = 1.0 / scale
    oy = int(y0 * h)
    items = []
    for row in result:
        if not row or len(row) < 3:
            continue
        box, text, score = row[0], row[1], float(row[2])
        if score < OCR_SCORE:
            continue
        pts = np.array(box, dtype=np.float32)
        cx = float(pts[:, 0].mean()) * inv
        cy = float(pts[:, 1].mean()) * inv + oy
        items.append((str(text), int(round(cx)), int(round(cy)),
                      int(round(float(pts[:, 0].min()) * inv)),
                      int(round(float(pts[:, 1].min()) * inv) + oy),
                      int(round(float(pts[:, 0].max()) * inv)),
                      int(round(float(pts[:, 1].max()) * inv) + oy)))
    return items


def ocr_nodes(screen, full=False):
    """返回 [(label, cx, cy, x1, y1, x2, y2), ...]，坐标为原图像素。
    full=True 强制全屏；默认按 OCR_ZONES（None = 全屏一次）。"""
    zones = [(0.0, 1.0)] if (full or not OCR_ZONES) else OCR_ZONES
    items = []
    for y0, y1 in zones:
        items.extend(_ocr_region(screen, y0, y1))
    return items


# ------------------------- 通道二：uiautomator（可选） -------------------------
def dump_nodes(timeout=20):
    """返回 [(label, cx, cy), ...]；失败返回 None"""
    adb(["shell", "rm", "-f", DUMP_PATH], timeout=timeout)
    adb(["shell", "uiautomator", "dump", "--compressed", DUMP_PATH], timeout=timeout)
    xml = adb(["shell", "cat", DUMP_PATH], timeout=timeout)
    if not xml or "<hierarchy" not in xml:
        return None
    xml = xml[xml.find("<hierarchy"):]
    end = xml.rfind(">")
    if end > 0:
        xml = xml[: end + 1]
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        return None

    nodes = []
    for n in root.iter("node"):
        label = (n.get("text") or "").strip() or (n.get("content-desc") or "").strip()
        if not label:
            continue
        m = re.match(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", n.get("bounds") or "")
        if not m:
            continue
        x1, y1, x2, y2 = map(int, m.groups())
        nodes.append((label, (x1 + x2) // 2, (y1 + y2) // 2, x1, y1, x2, y2))
    return nodes


def uia_available():
    """启动探测一次；失败则本次会话关闭。"""
    global uia_ok
    if uia_ok is not None:
        return uia_ok
    if USE_UIAUTOMATOR is False:
        uia_ok = False
    elif USE_UIAUTOMATOR is True:
        uia_ok = True
    else:
        print("· 探测 uiautomator …")
        t = time.time()
        uia_ok = dump_nodes(timeout=UIA_TIMEOUT) is not None
        print(f"  {'✅ 可用' if uia_ok else '❌ 不可用（等不到 idle），改用 OCR'}"
              f"（{time.time() - t:.1f}s）")
    return uia_ok


# ------------------------- 点击 -------------------------
def save_debug(screen, x, y, target, label):
    if not SAVE_CLICK_DEBUG or screen is None:
        return
    try:
        import cv2
        os.makedirs(DEBUG_DIR, exist_ok=True)
        vis = screen.copy()
        cv2.drawMarker(vis, (x, y), (0, 0, 255), cv2.MARKER_CROSS, 60, 3)
        cv2.circle(vis, (x, y), 28, (0, 0, 255), 3)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe = re.sub(r"[^\w\u4e00-\u9fff]+", "_", target)
        # 文件名里的坐标用**设备真实坐标**（调 ROI 时要照着它算），
        # 图片本身再缩小，两者不要混。
        path = os.path.join(DEBUG_DIR, f"{ts}_{click_seq:04d}_{safe}_{x}_{y}.png")
        vh, vw = vis.shape[:2]
        if vw > DEBUG_MAX_WIDTH:
            ds = DEBUG_MAX_WIDTH / float(vw)
            vis = cv2.resize(vis, (int(vw * ds), int(vh * ds)), interpolation=cv2.INTER_AREA)
        # cv2.imwrite 在非 ASCII 路径下直接返回 False（本目录是中文，实测写不出文件），
        # 所以先 imencode 再自己写二进制。
        ok, buf = cv2.imencode(".png", vis)
        if ok:
            with open(path, "wb") as f:
                f.write(buf.tobytes())
            prune_debug()
    except Exception:
        pass


def prune_debug():
    """只保留最近 DEBUG_KEEP 张，避免挂机一夜写出几个 G。"""
    try:
        files = sorted(
            (os.path.join(DEBUG_DIR, n) for n in os.listdir(DEBUG_DIR) if n.endswith(".png")),
            key=lambda p: os.path.getmtime(p))
        for old in files[:-DEBUG_KEEP] if DEBUG_KEEP > 0 else files:
            try:
                os.remove(old)
            except OSError:
                pass
    except Exception:
        pass


def do_click(x, y, target, label, source, screen=None):
    """点击并抑制 3 秒内同一坐标的重复点击"""
    global click_seq
    now = time.time()
    if (target == last_click["target"]
            and abs(x - last_click["x"]) < 20
            and abs(y - last_click["y"]) < 20
            and now - last_click["ts"] < 3.0):
        return False

    click_seq += 1
    last_click.update(target=target, x=x, y=y, ts=now)
    print(f"  >>> 点击 #{click_seq} [{datetime.now():%H:%M:%S}] "
          f"{target} <- 「{label}」 @({x},{y}) via {source}")
    adb(["shell", "input", "tap", str(x), str(y)])
    save_debug(screen, x, y, target, label)
    return True


# 「xx秒后 / xx s 后进入直播间 [取消]」：数字 + 秒/s/S + 后，且同段含「进入直播间」
LIVE_ENTER_RE = re.compile(r"\d+\s*[秒sSｓＳ]\s*后")

# 「33秒后可领取奖励」/「15秒后可领取」：广告倒计时。实测 22.0.0 顶部就是这个文案，
# 倒计时期间屏幕一直在变（视频在播），每 2s 全屏 OCR 纯属浪费 CPU 和电。
REWARD_COUNTDOWN_RE = re.compile(r"(\d+)\s*[秒sSｓＳ]\s*后.{0,4}(领取|得|可)")


def parse_reward_countdown(nodes):
    """从 OCR 节点里读广告倒计时秒数，读不到返回 None"""
    for n in nodes or []:
        m = REWARD_COUNTDOWN_RE.search(re.sub(r"\s", "", n[0]))
        if m:
            try:
                v = int(m.group(1))
                if 0 < v <= 120:
                    return v
            except ValueError:
                continue
    return None


def try_cancel_live_enter(nodes, source, screen=None):
    """检测到「4s后进入直播间」这类倒计时时，点「取消」拦下来，避免被自动带进直播间。"""
    if not nodes:
        return False

    def is_countdown(lbl):
        return bool(LIVE_ENTER_RE.search(lbl)) and ("进入直播间" in lbl)

    if not any(is_countdown(n[0]) for n in nodes):
        return False

    # 优先找独立的「取消」节点
    for n in nodes:
        if normalize_text(n[0]) == "取消":
            print(f"  >>> 拦截「进入直播间」，点取消 <- 「{n[0]}」 @({n[1]},{n[2]})")
            do_click(n[1], n[2], "取消", n[0], source, screen)
            return True

    # 兜底：OCR 把「倒计时 + 取消」并成一段时，点该段右侧（取消在右边）
    for n in nodes:
        lbl = normalize_text(n[0])
        if "取消" in lbl and len(lbl) <= 12:
            x1, x2 = n[3], n[5]
            tx = int(x2 - (x2 - x1) * 0.12)
            print(f"  >>> 拦截「进入直播间」，点取消(合并段右侧) <- 「{n[0]}」 @({tx},{n[2]})")
            do_click(tx, n[2], "取消", n[0], source, screen)
            return True

    return False


def is_finale(nodes):
    """终点弹窗判定：必须同时出现「恭喜获得」和「权益截止」。
    只要求两个词是为了避免误判 —— 主界面常驻「免费听30天」，
    单靠一个词会在正常播放页乱按 BACK。"""
    if not nodes:
        return False
    joined = "".join(n[0] for n in nodes)
    return sum(1 for m in FINALE_MARKERS if m in joined) >= len(FINALE_MARKERS)


def try_extra_entry(nodes, source, screen=None):
    """满 30 天后，弹窗/主界面底部会出现「看2个视频享今日无损音质」。
    这是第二条链的入口，点进去还是同一套领奖循环。"""
    if not ENABLE_EXTRA_CHAIN or not nodes:
        return False
    global last_extra_ts
    sw, sh = screen_size()
    (x0, x1), (y0, y1) = EXTRA_ENTRY_ROI["x"], EXTRA_ENTRY_ROI["y"]
    for n in nodes:
        if not EXTRA_ENTRY_RE.search(re.sub(r"\s", "", n[0])):
            continue
        if not (x0 * sw <= n[1] <= x1 * sw and y0 * sh <= n[2] <= y1 * sh):
            continue
        if time.time() - last_extra_ts < EXTRA_ENTRY_COOLDOWN:
            return False
        last_extra_ts = time.time()
        print(f"  >>> 进入第二条链「无损音质」 <- 「{n[0]}」 @({n[1]},{n[2]})")
        do_click(n[1], n[2], "看视频享音质", n[0], source, screen)
        time.sleep(2.0)   # 等广告起来，否则会立刻又扫到同一个入口
        return True
    return False


def dismiss_finale():
    """终点弹窗没有领奖按钮，按一次 BACK 关掉（实测回到播放页，不退出 App）。"""
    global last_extra_ts, reenter_count
    if time.time() - last_extra_ts < EXTRA_ENTRY_COOLDOWN:
        return False
    last_extra_ts = time.time()
    # 如果这个终点弹窗是我们自己点「免费听30天」重开出来的，说明弹窗里
    # 并没有第二链入口（今日已领完）。再重开一次只会看到同一个页面，
    # 所以直接放弃重开，避免「点→BACK→点」空转到超时。
    if reenter_count > 0:
        reenter_count = REENTER_MAX
        print("  >>> 终点弹窗（本月已领满，且无第二链入口），不再重开，按 BACK 关闭")
    else:
        print("  >>> 终点弹窗（本月已领满），按 BACK 关闭")
    adb(["shell", "input", "keyevent", "4"])
    time.sleep(1.2)
    return True


def live_room_score(nodes):
    """返回命中的直播 UI 特征词个数"""
    if not nodes:
        return 0
    joined = "".join(n[0] for n in nodes)
    return sum(1 for m in LIVE_ROOM_MARKERS if m in joined)


def try_exit_live_room(nodes):
    """已经被直播广告带进直播间 → 按 BACK 退出去。
    实测单次 BACK 常常只是先拉起「为你精选以下直播」面板，要连按 2~3 次才回到广告页，
    所以这里按一次就返回，交给主循环下一轮重新判定；用 live_backs 限制总次数，
    避免在 App 外层一路退到桌面。"""
    global live_backs
    score = live_room_score(nodes)
    if score < LIVE_ROOM_MIN_HITS:
        return False
    if live_backs >= LIVE_ROOM_BACK_MAX:
        return False
    live_backs += 1
    print(f"  >>> 检测到直播间（命中 {score} 个特征），按 BACK 退出 [{live_backs}/{LIVE_ROOM_BACK_MAX}]")
    adb(["shell", "input", "keyevent", "4"])
    time.sleep(1.5)
    return True


def try_reopen_entry(nodes, source, screen=None):
    """主界面上的「免费听30天」是第二链入口开关：点它才弹出带
    「看2个视频享今日无损音质」的那个弹窗。实测（本设备 22.0.0）点它会打开
    「恭喜获得 第30日畅听」弹窗，弹窗底部正是第二链入口，所以这条路径安全。
    受 REENTER_MAX 次数限制，防止「点→BACK→点」无限循环。"""
    global reenter_count
    if not ENABLE_EXTRA_CHAIN or reenter_count >= REENTER_MAX or not nodes:
        return False
    sw, sh = screen_size()
    (x0, x1), (y0, y1) = MAIN_ENTRY_ROI["x"], MAIN_ENTRY_ROI["y"]
    for n in nodes:
        if MAIN_ENTRY_TEXT not in re.sub(r"\s", "", n[0]):
            continue
        if not (x0 * sw <= n[1] <= x1 * sw and y0 * sh <= n[2] <= y1 * sh):
            continue
        reenter_count += 1
        print(f"  >>> 主界面点「{MAIN_ENTRY_TEXT}」重开弹窗，找第二链入口 "
              f"[{reenter_count}/{REENTER_MAX}]")
        do_click(n[1], n[2], "重开弹窗", n[0], source, screen)
        time.sleep(2.0)
        return True
    return False


def match_and_click(nodes, source, screen=None):
    """在节点里找目标并点击。命中返回目标字符串，否则 None"""
    if not nodes:
        return None
    # 「xx秒后进入直播间 [取消]」优先拦下，别被带进直播间
    if try_cancel_live_enter(nodes, source, screen):
        return "取消"
    # 已经跳进直播间了（广告自己跳的，不是脚本误点）→ BACK 退出去，否则整条链卡死
    if try_exit_live_room(nodes):
        return "退出直播"
    sw, sh = screen_size()
    # 领奖优先，其次“领取成功 / 退出不看了”（关广告），最后才跳过
    targets = REWARD_TARGETS + CLOSE_TARGETS + (SKIP_TARGETS if ENABLE_SKIP else [])
    ad_nodes = [n for n in nodes if is_ad_copy(n[0])]

    for target in targets:
        scored = []
        for node in nodes:
            label, cx, cy = node[0], node[1], node[2]
            # 广告素材文案一律跳过，否则一点就跳落地页，奖励拿不到
            if node in ad_nodes:
                continue
            hit, conf = target_hit(label, target)
            if not hit:
                continue
            if not in_roi(cx, cy, sw, sh, target):
                continue
            # 领奖类按钮必须居中，进一步排除贴边的广告条
            if target in CENTER_TARGETS:
                (bx0, bx1), (by0, by1) = CENTER_BOX["x"], CENTER_BOX["y"]
                if not (bx0 * sw <= cx <= bx1 * sw and by0 * sh <= cy <= by1 * sh):
                    continue
            scored.append((conf, node))
        if not scored:
            continue

        # 置信度优先，其次按位置
        if target in CENTER_TARGETS:
            midx, midy = sw * 0.5, sh * 0.5
            scored.sort(key=lambda s: (-s[0], (s[1][1] - midx) ** 2 + (s[1][2] - midy) ** 2))
        else:
            scored.sort(key=lambda s: (-s[0], -s[1][1], s[1][2]))  # 同置信度偏右上
        conf, node = scored[0]
        label, cx, cy = node[0], node[1], node[2]
        # 「领取成功 ×」是同一个胶囊按钮，整个都能点，直接点中心最稳
        global live_backs
        live_backs = 0   # 正常领奖了，说明已离开直播间，BACK 次数计数归零
        do_click(cx, cy, target, label, source, screen)
        return target

    # 没有任何领奖目标 → 试试第二链入口，再不行就关终点弹窗 / 从主界面重开弹窗
    if try_extra_entry(nodes, source, screen):
        return "看视频享音质"
    if FINALE_DISMISS and is_finale(nodes):
        if dismiss_finale():
            return "终点关闭"
    if idle_seconds() > REENTER_AFTER and try_reopen_entry(nodes, source, screen):
        return "重开弹窗"
    return None


# ------------------------- 静音 -------------------------
def get_music_volume():
    """返回媒体音量索引；失败 None"""
    out = adb(["shell", "cmd", "media_session", "volume", "--stream", "3", "--get"]) or ""
    m = re.search(r"volume is (\d+)", out)
    return int(m.group(1)) if m else None


def toggle_mute():
    # KEYCODE_VOLUME_MUTE：在“原音量”和 0 之间切换
    adb(["shell", "input", "keyevent", "164"])


def mute_on_start():
    global muted, saved_volume
    if not MUTE_ON_START:
        return
    v = get_music_volume()
    if v is None:
        print("⚠️  读不到媒体音量，跳过自动静音（不影响点击）")
        return
    if v == 0:
        print("🔇 当前已是静音，跳过")
        return
    saved_volume = v
    toggle_mute()
    time.sleep(0.3)
    if get_music_volume() == 0:
        muted = True
        print(f"🔇 已静音（原音量 {v}，退出时恢复）")
    else:
        print("⚠️  静音未生效，继续运行")


def unmute():
    global muted
    if not muted:
        return
    # 只有当前确实是 0 才切回，避免把用户自己调过的音量又打开
    if get_music_volume() == 0:
        toggle_mute()
    muted = False
    print("🔊 已恢复音量")


# ------------------------- 主循环 -------------------------
def main():
    global uia_fails, productive_ts

    use_ocr = ocr_available()
    use_uia = uia_available()
    sw, sh = screen_size()

    print("🚀 汽水音乐自动看广告脚本启动")
    print(f"   逻辑分辨率: {sw}x{sh}")
    print(f"   主通道: {'OCR' if use_ocr else '（OCR 不可用）'}   "
          f"uiautomator: {'开' if use_uia else '关'}")
    print(f"   领奖目标: {REWARD_TARGETS}")
    print(f"   跳过目标: {SKIP_TARGETS if ENABLE_SKIP else '已禁用'}")
    print("   停止请按 Ctrl + C")
    print("-" * 50)

    if not use_ocr and not use_uia:
        print("❌ 没有可用通道：请 pip install -r requirements.txt")
        return

    mute_on_start()
    idle = 0
    last_hash = None
    same_frames = 0
    # 「最后一次有产出的时刻」：点到按钮、或读到广告倒计时都算有产出。
    # 超过 MAX_IDLE_SECONDS 没有产出 = 今日奖励已领完（实测会退回主界面空转），自动收工。
    productive_ts = time.time()
    try:
        while True:
            clicked = False

            # 主通道：OCR。奖励弹窗等覆盖层 uiautomator 抓不到，必须靠 OCR
            if use_ocr:
                screen, fh = screenshot_hash()
                if screen is not None:
                    unchanged = (fh == last_hash)
                    last_hash = fh
                    nodes = ocr_nodes(screen)

                    if match_and_click(nodes, "ocr", screen):
                        clicked = True
                        productive_ts = time.time()
                    else:
                        # 广告倒计时：知道还剩几秒就别每 1.6s 空转一次 OCR。
                        # 按 COUNTDOWN_CHUNK 分片睡，每片结束重读一次倒计时：
                        #   - 倒计时消失（广告提前结束 / 出现直播弹窗）立刻回到正常循环
                        #   - 数字读错也不至于整段错过领奖
                        # 每 5s 一次 OCR 代替每 1.6s 一次，这段省掉约 70% 的截图和识别。
                        cd = parse_reward_countdown(nodes)
                        if cd:
                            print(f"⏳ 广告倒计时 {cd}s，分片休眠（每片 ≤{COUNTDOWN_CHUNK:.0f}s）")
                            productive_ts = time.time()
                            while cd:
                                time.sleep(min(COUNTDOWN_CHUNK, max(cd - 1.0, 0.6)))
                                img2, _ = screenshot_hash()
                                if img2 is None:
                                    break
                                nodes2 = ocr_nodes(img2)
                                if match_and_click(nodes2, "ocr", img2):
                                    clicked = True
                                    productive_ts = time.time()
                                    break
                                cd = parse_reward_countdown(nodes2)
                                if cd:
                                    productive_ts = time.time()
                            # 倒计时分支结束（要么点掉了，要么倒计时消失）。
                            # 直接进下一轮：本帧的 unchanged 是倒计时开始前算的，
                            # 拿它来决定降频会误判，重算一次更准。
                            continue
                        # 画面一帧不差 = 弹窗静止，按钮不会自己冒出来，
                        # 没必要 1.6s 一次重扫同一张图；降频到 IDLE_HOLD 省 CPU/电。
                        if unchanged:
                            same_frames += 1
                        else:
                            same_frames = 0
                        if same_frames >= 2:
                            time.sleep(IDLE_HOLD)

            # 兜底：OCR 没找到时才用 uiautomator
            if not clicked and use_uia:
                nodes = dump_nodes(timeout=UIA_TIMEOUT)
                if nodes is None:
                    uia_fails += 1
                    if uia_fails >= UIA_MAX_FAIL:
                        print(f"⚠️  uiautomator 连续失败 {uia_fails} 次，本次会话关闭")
                        use_uia = False
                else:
                    uia_fails = 0
                    if match_and_click(nodes, "uia"):
                        clicked = True
                        productive_ts = time.time()

            if clicked:
                idle = 0
                same_frames = 0
                time.sleep(CLICK_COOLDOWN)
                continue

            # 长时间没有任何可点目标 → 今日已领完，收工退出，别挂机空转
            if MAX_IDLE_SECONDS > 0 and time.time() - productive_ts > MAX_IDLE_SECONDS:
                print(f"✅ 连续 {MAX_IDLE_SECONDS // 60} 分钟没有可点目标，"
                      f"今日奖励应已领完，自动退出（共点击 {click_seq} 次）")
                break

            idle += 1
            if idle % 10 == 0:
                print(f"· 等待中…（{idle} 轮，未发现可点按钮）")
            time.sleep(POLL_INTERVAL)

    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        unmute()


if __name__ == "__main__":
    main()
