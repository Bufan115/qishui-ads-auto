# -*- coding: utf-8 -*-
"""
环境自检 + 决策回归。

用法：
    python selftest.py            # 完整自检（需要连手机）
    python selftest.py --offline  # 只查 Python/依赖/决策用例，不碰设备

检查顺序：Python 版本 → 依赖 → adb → 设备 → 分辨率 → 三条通道耗时 → 决策用例。
任何一步失败都会打印可执行的修复建议，不会静默跳过。
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

OK = "[OK]"
BAD = "[!!]"
WARN = "[--]"
fails = []
warns = []


def good(msg):
    print(f"  {OK} {msg}")


def bad(msg, fix=""):
    print(f"  {BAD} {msg}")
    if fix:
        print(f"        → {fix}")
    fails.append(msg)


def warn(msg, fix=""):
    print(f"  {WARN} {msg}")
    if fix:
        print(f"        → {fix}")
    warns.append(msg)


def section(t):
    print(f"\n=== {t} ===")


# ---------------- 1. Python ----------------
section("Python")
v = sys.version_info
if v < (3, 10):
    bad(f"Python {v.major}.{v.minor} 过低", "装 3.10~3.12 并勾选 Add to PATH")
elif v >= (3, 13):
    warn(f"Python {v.major}.{v.minor} 偏新，onnxruntime 可能没有轮子",
         "装不上依赖就换 3.10~3.12")
else:
    good(f"Python {v.major}.{v.minor}.{v.micro}  {sys.executable}")


# ---------------- 2. 依赖 ----------------
section("依赖")
for mod, pipname in (("cv2", "opencv-python"), ("numpy", "numpy"),
                     ("rapidocr_onnxruntime", "rapidocr-onnxruntime"),
                     ("onnxruntime", "onnxruntime")):
    try:
        m = __import__(mod)
        ver = getattr(m, "__version__", None)
        if not ver:
            try:
                from importlib.metadata import version as _v
                ver = _v(pipname)
            except Exception:
                ver = "?"
        good(f"{mod} {ver}")
    except Exception as e:
        bad(f"{mod} 导入失败：{type(e).__name__}: {e}",
            f"pip install {pipname}   （整体：pip install -r requirements.txt）")

try:
    import cv2
    import numpy as np
    # cv2.imwrite 在中文路径下会静默失败，脚本已改用 imencode；这里顺手确认目录可写
    here = os.path.dirname(os.path.abspath(__file__))
    if not np or not hasattr(cv2, "imencode"):
        bad("cv2 缺少 imencode，版本异常", "pip install -U opencv-python")
    else:
        good("cv2.imencode 可用（debug 截图不依赖 imwrite，中文路径安全）")
except Exception:
    pass


# ---------------- 3. adb ----------------
section("ADB")
q = None
try:
    import qishui_auto as q
except Exception as e:
    bad(f"qishui_auto.py 导入失败：{type(e).__name__}: {e}",
        "确认本文件和 qishui_auto.py 在同一目录")

OFFLINE = "--offline" in sys.argv

if q:
    out = None
    try:
        import subprocess
        out = subprocess.run(["adb", "version"], capture_output=True,
                             timeout=10).stdout.decode("utf-8", "ignore")
    except FileNotFoundError:
        out = None
    except Exception:
        out = None

    if not out:
        local = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "platform-tools", "adb.exe")
        if os.path.exists(local):
            good(f"adb 在项目内：{local}（启动.bat 会自动用它）")
            os.environ["PATH"] = os.path.dirname(local) + os.pathsep + os.environ["PATH"]
            import importlib
            importlib.reload(q)
            out = (subprocess.run(["adb", "version"], capture_output=True,
                                  timeout=10).stdout.decode("utf-8", "ignore"))
        else:
            bad("找不到 adb 命令",
                "装 platform-tools 并加入 PATH，或解压到本目录的 platform-tools\\ 子目录")
    else:
        m = re.search(r"version (\S+)", out, re.I)
        good(f"adb {m.group(1) if m else out.splitlines()[0]}")

    if OFFLINE:
        warn("--offline：跳过设备相关检查")
        has_dev = False
    else:
        # ---------------- 4. 设备 ----------------
        section("设备")
        devs = q.adb(["devices"]) or ""
        lines = [l.strip() for l in devs.splitlines()[1:] if l.strip()]
        online = [l for l in lines if l.endswith("\tdevice") or " device" in l]
        has_dev = bool(online)
        if not lines:
            bad("没有检测到设备",
                "手机开 USB 调试并连电脑；模拟器先 adb connect 127.0.0.1:7555")
        elif not online:
            bad(f"设备状态异常：{lines}",
                "unauthorized=手机上点允许；offline=adb kill-server 后重开")
        else:
            good(f"在线设备 {len(online)} 台：{online[0].split()[0]}")
            model = (q.adb(["shell", "getprop", "ro.product.model"]) or "").strip()
            rel = (q.adb(["shell", "getprop", "ro.build.version.release"]) or "").strip()
            good(f"机型 {model or '?'} / Android {rel or '?'}")

            ver = (q.adb(["shell", "dumpsys", "package", "com.luna.music"]) or "")
            m = re.search(r"versionName=(\S+)", ver)
            if m:
                vv = m.group(1)
                good(f"汽水音乐 {vv}")
                if not vv.startswith(("19.", "20.", "21.", "22.")):
                    warn(f"版本 {vv} 未实测，按钮文案可能已变",
                         "不点就改 qishui_auto.py 的 REWARD_TARGETS")
            else:
                bad("未安装汽水音乐（com.luna.music）", "先在手机上装好并进到看广告页面")

            sz = (q.adb(["shell", "wm", "size"]) or "")
            ms = re.findall(r"(\d+)x(\d+)", sz)
            if ms:
                good(f"wm size 最后一组 = {ms[-1][0]}x{ms[-1][1]}（脚本取最后一组=逻辑分辨率）")

            # 关键：input tap 是否被系统拒绝（小米/OPPO 需要「USB 安全调试」）
            probe = q.adb(["shell", "input", "tap", "5", "5"])
            if probe is None:
                bad("input tap 被拒绝",
                    "开发者选项里再打开「USB 安全调试 / USB 调试（安全设置）」，否则脚本点不动")
            else:
                good("input tap 可用")

            # 锁屏检测
            pw = (q.adb(["shell", "dumpsys", "window"]) or "") + (q.adb(["shell", "dumpsys", "power"]) or "")
            if "mWakefulness=Asleep" in pw or "mShowingLockscreen=true" in pw:
                bad("手机处于锁屏/息屏", "解锁并保持亮屏，否则截到的是锁屏界面")
            else:
                good("屏幕点亮")

        # ---------------- 5. 通道耗时 ----------------
        section("通道耗时")
        if not has_dev:
            # 没设备就别再报一次「截图失败」，那只是上一条的连带结果
            warn("无在线设备，跳过截图/OCR/tap 实测")
        elif not q.ocr_available():
            bad("OCR 不可用", "pip install -r requirements.txt")
        else:
            try:
                q.get_ocr()
                ts, sizes = [], []
                for _ in range(3):
                    t = time.time()
                    img, fh = q.screenshot_hash()
                    cap = time.time() - t
                    if img is None:
                        bad("截图失败", "检查 adb devices / 是否锁屏 / 是否受保护页面")
                        break
                    t = time.time()
                    nodes = q.ocr_nodes(img)
                    ocr = time.time() - t
                    ts.append((cap, ocr))
                    sizes.append((img.shape, len(nodes)))
                if ts:
                    c = sum(x[0] for x in ts) / len(ts)
                    o = sum(x[1] for x in ts) / len(ts)
                    good(f"screencap {c:.2f}s   OCR {o:.2f}s   单轮约 {c+o:.2f}s")
                    good(f"分辨率 {sizes[0][0][1]}x{sizes[0][0][0]}，读到 {sizes[0][1]} 个文本块")
                    if o > 3.0:
                        warn(f"OCR 偏慢（{o:.2f}s）",
                             "可把 OCR_MAX_WIDTH 降到 560，或把 OCR_ZONES 设为 [(0.0,0.24),(0.28,0.82)]")
                    if sizes[0][1] == 0:
                        warn("没读到任何文字", "确认手机停在汽水音乐广告页面")
            except Exception as e:
                bad(f"通道测试异常：{type(e).__name__}: {e}")

        # debug 目录可写
        try:
            dd = os.path.join(os.path.dirname(os.path.abspath(__file__)), "debug_clicks")
            os.makedirs(dd, exist_ok=True)
            tp = os.path.join(dd, "_write_test.png")
            ok, buf = cv2.imencode(".png", np.zeros((8, 8, 3), np.uint8))
            with open(tp, "wb") as f:
                f.write(buf.tobytes())
            if os.path.getsize(tp) > 0:
                good(f"debug_clicks 可写（{dd}）")
            os.remove(tp)
        except Exception as e:
            bad(f"debug_clicks 不可写：{e}", "检查目录权限或磁盘空间")


# ---------------- 6. 决策回归（离屏，不需要设备） ----------------
section("决策回归（9 个离屏用例）")
if q:
    def mk(l):
        return [(t, x, y, x - 100, y - 25, x + 100, y + 25) for t, x, y in l]

    acted = []
    q.do_click = lambda x, y, t, l, s, scr=None: (acted.append(t), True)[1]
    adb_orig = q.adb
    q.adb = lambda a, **k: (acted.append("BACK") if ("keyevent" in a and "4" in a)
                            else adb_orig(a, **k))
    q.set_screen_size(1272, 2800)

    CASES = [
        ("广告落地页(致命)", [("领取成功×", 1056, 199), ("领取新人奖励>>", 635, 1007),
                        ("立即下载", 638, 2283), ("反馈", 779, 200)], "领取成功"),
        ("领奖弹窗", [("领取成功", 1019, 198), ("再看1个视频提前得", 636, 1103),
                   ("第14日免费听", 637, 1279), ("领取奖励", 637, 1547),
                   ("坚持退出", 636, 1722)], "领取奖励"),
        ("倒计时中", [("33秒后可领取奖励", 933, 200), ("反馈", 550, 200),
                  ("微信上可以借钱了", 636, 1103)], None),
        ("直播倒计时", [("4s后进入直播间", 462, 2133), ("取消", 866, 2134),
                   ("领取奖励", 637, 1547)], "取消"),
        ("退出面板", [("为你精选以下直播", 636, 1200), ("退出不看了", 636, 2350)], "退出不看了"),
        ("直播间兜底", [("欢迎来到直播间", 578, 2080), ("更多直播", 1075, 364),
                   ("说点什么", 183, 2651), ("人气榜", 137, 361)], "退出直播"),
        ("终点弹窗", [("恭喜获得", 636, 1826), ("权益截止2027年1月12日24:00", 636, 2128),
                  ("提醒我每天来", 637, 2379)], "终点关闭"),
        ("终点+第二链入口", [("恭喜获得", 636, 1826), ("权益截止", 636, 2128),
                      ("看2个视频享今日无损音质", 637, 2602)], "看视频享音质"),
        ("主界面(空闲)", [("听歌已赚300金币", 804, 217), ("免费听30天", 909, 2281),
                    ("会员", 890, 2602)], None),
    ]
    passed = 0
    for name, raw, exp in CASES:
        q.reenter_count = 0
        q.live_backs = 0
        q.last_extra_ts = 0.0
        q.productive_ts = time.time()
        acted.clear()
        try:
            got = q.match_and_click(mk(raw), "selftest")
        except Exception as e:
            bad(f"{name} 抛异常：{type(e).__name__}: {e}")
            continue
        if got == exp:
            passed += 1
            good(f"{name:16s} → {got}")
        else:
            bad(f"{name:16s} 期望={exp} 实际={got}",
                "决策逻辑被改动过，检查 match_and_click 与 TARGET_ROI")
    print(f"  —— {passed}/{len(CASES)} 通过")
    if passed < len(CASES):
        print("        用例失败通常意味着配置被改坏了（ROI 框、AD_NOISE、目标文字）")
    q.adb = adb_orig


# ---------------- 结论 ----------------
print("\n" + "=" * 52)
if fails:
    print(f"结论：{len(fails)} 项失败，先按上面的 → 提示修好再跑 启动.bat")
    for f in fails:
        print(f"  · {f}")
    sys.exit(1)
elif warns:
    print(f"结论：可以运行，但有 {len(warns)} 项提醒")
    for w in warns:
        print(f"  · {w}")
    sys.exit(0)
else:
    print("结论：环境正常，双击 启动.bat 即可开始")
    sys.exit(0)
