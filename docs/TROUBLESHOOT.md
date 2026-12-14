# 排错手册

先跑自检，它会把大部分环境问题一次性报出来：

```bat
python selftest.py
```

下面按**现象**组织，每条都给判断命令和修法。

---

## 「没有检测到设备」/ `adb devices` 列表为空

```bat
adb devices
```

```
List of devices attached
                    ← 空的
```

逐项排查：

1. **换数据线**。很多线只能充电不能传数据，这是最常见原因
2. 换一个 USB 口（优先主板后置口，避开前置面板和 Hub）
3. 手机 `设置 → 开发者选项 → USB 调试` 确认是开的
4. 手机上弹出的「允许 USB 调试」对话框 —— 勾选**一律允许**再点确定。弹窗可能被后台挡住，下拉通知栏找
5. 部分品牌要额外开 **「USB 安全调试」/「USB 调试（安全设置）」**（小米、OPPO、vivo、一加），否则 `input tap` 会被系统拒绝
6. 装手机厂商的 USB 驱动（或装个手机助手让它自动装）

验证驱动是否到位：

```bat
adb kill-server
adb start-server
adb devices
```

---

## `unauthorized`

```
List of devices attached
XXXXXXXX    unauthorized
```

手机上的授权弹窗没点，或者点了拒绝。

```bat
adb kill-server
:: 拔线重插，注意看手机屏幕上的弹窗，勾「一律允许」→ 确定
adb devices
```

---

## `offline`

adb 版本冲突（常见于同时装了 Android Studio / 各种手机助手 / 模拟器，它们各带一份不同版本的 adb）。

```bat
adb kill-server
taskkill /F /IM adb.exe 2>nul
adb devices
```

只保留一个 adb。查是谁在抢：

```bat
where adb
```

模拟器自带的那份（MuMu / 雷电）尤其容易冲突，建议统一用一个 `platform-tools`。

---

## 脚本一直打印「等待中…（N 轮，未发现可点按钮）」

**这是最高频的问题。** 按可能性排序：

### ① 手机锁屏了

锁屏后截到的是锁屏界面，OCR 读不到任何按钮。

```bat
adb shell "dumpsys power | findstr mWakefulness"
```

```
mWakefulness=Awake     ← 正常
mWakefulness=Asleep    ← 息屏了
```

修法：解锁，并把 `设置 → 显示 → 屏幕超时` 调到最长。开发者选项里有 **「充电时屏幕不休眠」**，挂机强烈建议打开。

### ② App 升级后文案变了

脚本靠文字匹配找按钮。汽水的运营活动文案换得很勤。

先确认 OCR 到底读到了什么（把下面整段存成 `peek.py` 放在 `qishui_auto.py` 旁边运行）：

```python
# peek.py
import sys; sys.path.insert(0, '.')
import qishui_auto as q
img, _ = q.screenshot_hash()
if img is None:
    print('截图失败：检查 adb devices / 是否锁屏'); sys.exit(1)
for n in sorted(q.ocr_nodes(img), key=lambda x: x[2]):
    print(n[1], n[2], repr(n[0]))
```

```bat
python peek.py
```

看到实际文字后，把它加进 `qishui_auto.py` 顶部的 `REWARD_TARGETS`：

```python
REWARD_TARGETS = ["立即领取", "领取奖励", "继续观看"]   # 新文案放最前面
```

### ③ 根本不在广告页面

脚本不会自己导航到活动页。手机得停在**看广告页面**上（「免费听30天」那个入口进去之后的弹窗/广告页）。

```bat
adb shell "dumpsys activity activities | findstr topResumedActivity"
```

正常应该看到 `com.luna.music/...ExcitingVideoActivity`（广告页）或带弹窗的主界面。

### ④ 已经领完了

领满后 App 回主界面，没有可点目标。本仓库版本会在 180 秒后自动收工退出：

```
✅ 连续 3 分钟没有可点目标，今日奖励应已领完，自动退出（共点击 N 次）
```

看到这条不是故障，是正常结束。想让它一直挂着就设 `MAX_IDLE_SECONDS = 0`。

---

## 点了，但没拿到奖励

### ① 误点了广告落地页

这是上游 22.0.0 上的**头号问题**（见 [FIXES.md 缺陷 1](FIXES.md#缺陷-1--广告文案被当成领奖按钮致命)）。本仓库已修，但如果你换了设备/版本，可能又冒出新的广告文案。

看 `debug_clicks/` 里的标注图：红十字画在哪、点完之后跳到了哪。如果点的是广告素材里的字（而不是 App 自己的绿色按钮），把那个文案的特征词加进 `AD_NOISE`：

```python
AD_NOISE = [..., "限时", "免费领"]     # 加广告专属词
```

> 别加「奖励」「领取」这种按钮本身会用的字，会让脚本彻底不工作。

### ② 提前点了「跳过」

跳过会拿不到奖励。本仓库默认已关：

```python
ENABLE_SKIP = False
```

如果你手动开了，关掉。

### ③ 点了「坚持退出」

「坚持退出」在「领取奖励」正下方（实测 y≈1722 vs 1547），点它等于放弃当日奖励。确认你没把它加进 `CLOSE_TARGETS`：

```python
CLOSE_TARGETS = ["领取成功", "退出不看了"]   # 没有坚持退出，正确
```

---

## 点偏了 / 点到别的地方

看 `debug_clicks/` 里的标注截图（文件名里的坐标就是设备真实坐标）：

```
20261214_100111_0006_领取奖励_636_1546.png
                    └目标─┘ └x┘ └─y┘
```

然后换算成相对坐标，调 `TARGET_ROI`：

```
x_rel = 636 / 1272 = 0.50
y_rel = 1546 / 2800 = 0.552
```

```python
"领取奖励": {"x": (0.20, 0.80), "y": (0.35, 0.72)},   # 0.552 在范围内，正常
```

如果目标位置落在框外 → 放宽对应边界。如果误点的位置落在框内 → 收紧。

**注意 `CENTER_BOX` 是第二道更严的框**，只作用于领奖按钮：

```python
CENTER_BOX = {"x": (0.28, 0.72), "y": (0.35, 0.75)}
```

某个版本领奖按钮不居中了，要同时改这两个。

---

## 卡在直播间不出来

日志特征：

```
>>> 检测到直播间（命中 6 个特征），按 BACK 退出 [1/4]
>>> 检测到直播间（命中 6 个特征），按 BACK 退出 [2/4]
...
```

按满 4 次还没出来就停手了（防止一路退到桌面）。

**手动救**：

```bat
adb shell input keyevent 4
adb shell input keyevent 4
adb shell input keyevent 4
```

**调整**：

```python
LIVE_ROOM_BACK_MAX = 6      # 多给几次
LIVE_ROOM_MIN_HITS = 2      # 更容易判定为直播间
LIVE_ROOM_MARKERS = [..., "本场人气", "主播"]   # 补充你遇到的直播 UI 特征词
```

---

## 「❌ 没有可用通道：请 pip install -r requirements.txt」

OCR 依赖没装上。

```bat
python -c "import cv2, numpy, rapidocr_onnxruntime; print('OK')"
```

报错的话：

```bat
pip install --upgrade pip
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

**Python 版本太新**是常见原因 —— 3.13/3.14 上 `onnxruntime` 经常没有预编译轮子。换 3.10~3.12：

```bat
py -3.12 -m pip install -r requirements.txt
py -3.12 qishui_auto.py
```

---

## 截图全黑

某些页面（支付、账号、 DRM 内容、部分登录页）会设 `FLAG_SECURE`，系统直接返回黑屏。

```bat
adb exec-out screencap -p > s.png
```

打开 `s.png` 看看。全黑的话：

- 确认手机没在锁屏/息屏
- 确认停在广告页而不是设置页
- 少数 ROM 有「禁止通过 USB 传输截图」的隐私开关，关掉它

---

## 太慢 / CPU 占用高

先看瓶颈在哪。`selftest.py` 会直接打印三段耗时：

```bat
python selftest.py
```

```
=== 通道耗时 ===
  [OK] screencap 0.44s   OCR 1.20s   单轮约 1.64s
```

要更细的逐轮数据，存成 `cost.py` 运行：

```python
# cost.py
import sys, time; sys.path.insert(0, '.')
import qishui_auto as q
q.get_ocr()                       # 先加载模型，排除首次开销
for i in range(3):
    t = time.time(); img, _ = q.screenshot_hash(); c = time.time() - t
    if img is None: print('截图失败：设备未连接'); break
    t = time.time(); n = q.ocr_nodes(img); o = time.time() - t
    print(f'cap {c:.2f}s  ocr {o:.2f}s  单轮 {c+o:.2f}s  节点 {len(n)}')
```

- **OCR > 3s** → 把 `OCR_ZONES` 改成分区扫描 `[(0.0, 0.24), (0.28, 0.82)]`，或把 `OCR_MAX_WIDTH` 降到 560
- **OCR 1~2s** → 这是正常水平，别调了（实测 480~720 宽、0/4/8 线程都无差别）
- 手机发热/掉电快 → 确认 `COUNTDOWN_CHUNK` 没被设成 0（那是关掉倒计时优化）

---

## 音量被改了 / 没恢复

```python
MUTE_ON_START = False    # 不想动音量就关掉
```

脚本只在**确认当前是静音**时才恢复，避免把你手动调过的音量又打开。

查当前状态：

```bat
adb shell "cmd media_session volume --stream 3 --get"
adb shell "dumpsys audio | findstr /A:2 \"STREAM_MUSIC\""
```

部分机型 `--get` 读不到（返回 None），脚本会打印「⚠️ 读不到媒体音量，跳过自动静音（不影响点击）」—— 这是正常降级，不影响主功能。

---

## `debug_clicks/` 是空的

本仓库已修（`cv2.imwrite` 在中文路径下静默失败，见 [FIXES.md 缺陷 2](FIXES.md#缺陷-2--debug-截图一张都写不出来)）。

如果你用的是上游原版且项目放在中文目录，把这段换成 `imencode` + 手写二进制。

确认开关是开的：

```python
SAVE_CLICK_DEBUG = True
```

---

## 磁盘被写满

```python
DEBUG_KEEP = 200          # 调小，比如 60
DEBUG_MAX_WIDTH = 720     # 调小，比如 540
SAVE_CLICK_DEBUG = False  # 或者直接关掉
```

已确认：26 次点击 = 23.3MB（未压缩宽度时）；加 `DEBUG_MAX_WIDTH` 后单张从 1.6MB 降到约 0.5MB。

---

## 想确认脚本到底点了什么

日志里每次点击都有完整记录：

```
>>> 点击 #23 [10:35:02] 领取奖励 <- 「领取奖励」 @(636,1548) via ocr
              └序号┘  └时间┘     └目标┘  └识别原文┘  └坐标┘  └通道┘
```

`via` 的取值：`ocr`（主通道）、`uia`（仅在 `USE_UIAUTOMATOR` 开启且 OCR 未命中时）。
倒计时分片休眠期间的识别同样显示 `ocr`。

统计点击分布（PowerShell）：

```powershell
Get-ChildItem debug_clicks -Filter *.png |
  ForEach-Object { if ($_.Name -match '_(领取奖励|领取成功|继续观看|取消|重开弹窗|终点关闭|看视频享音质|退出直播)_') { $Matches[1] } } |
  Group-Object | Sort-Object Count -Descending | Select-Object Count, Name
```

```
Count Name
----- ----
   46 领取成功
   32 领取奖励
   13 继续观看
```

CMD 下直接看文件名即可：

```bat
dir /b debug_clicks
```

---

## 彻底重置

```bat
adb kill-server
adb start-server
adb devices
:: 手机上重新授权
python selftest.py
```

脚本本身无状态，不写配置、不留缓存，删掉 `debug_clicks/` 就是全新开始。
