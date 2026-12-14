# 原理与二次开发

面向想改代码、换目标 App、或理解每个决策为什么这么写的人。

---

## 整体架构

```
┌─────────────────────────────────────────────┐
│  主循环 main()                               │
│                                             │
│   screenshot_hash()   → (BGR图, md5)        │
│        ↓                                    │
│   ocr_nodes(img)      → 文本块+中心坐标+包围盒│
│        ↓                                    │
│   match_and_click()   → 决策并点击           │
│        ↓                                    │
│   无动作? → parse_reward_countdown() → 分片休眠│
└─────────────────────────────────────────────┘
```

三个 adb 原语支撑一切：

| 命令 | 用途 | 实测耗时 |
|---|---|---|
| `adb exec-out screencap -p` | 拿 PNG 截图 | 0.44s |
| `adb shell input tap X Y` | 点击 | 0.07s |
| `adb shell input keyevent 4/164` | BACK / 静音切换 | ~0.05s |

没有 socket、没有守护进程、没有 App 侧改动。手机只是一块可截图可点击的屏幕。

---

## 为什么不用 uiautomator

上游 README 说「视频广告是持续渲染的 SurfaceView，uiautomator 等不到 idle，实测必失败」。本仓库实测补充了更重要的原因。

实测一加 PLC110：

```
uiautomator dump  2.41s  → 成功（上游说不行，这台机器能用）
```

**能用，但依然不能用。** 因为：

```python
# 广告结束页 —— uiautomator 能读到
"领取成功，关闭，按钮"

# 奖励弹窗 —— 覆盖层，不在它的活动窗口里，读不到
"再看1个视频提前得" / "第14日免费听" / "领取奖励"
```

把 uiautomator 放在 OCR 前面，它只能看到「领取成功」，于是**永远优先点「领取成功」而不点「领取奖励」**，卡死循环。

所以 `USE_UIAUTOMATOR = False`，OCR 是唯一主通道，uiautomator 只在 OCR 没命中时兜底。

---

## 数据结构

OCR 节点统一是 7 元组，两个通道产出同构数据，决策层不用关心来源：

```python
(label, cx, cy, x1, y1, x2, y2)
#  文字  中心x 中心y  └── 包围盒 ──┘
```

- `ocr_nodes()` 从 RapidOCR 的 4 点多边形取均值当中心，min/max 当包围盒
- `dump_nodes()` 从 XML 的 `bounds="[x1,y1][x2,y2]"` 解析

坐标一律是**设备真实像素**（不是缩放后的）。`_ocr_region` 内部按 `OCR_MAX_WIDTH` 缩放送进 OCR，出来后用 `inv = 1/scale` 乘回去，并加上裁剪偏移 `oy`。

---

## 文字匹配：`normalize_text` → `text_match` → `target_hit`

### 第一层：归一化

OCR 输出很脏，先洗一遍：

```python
def normalize_text(s):
    s = s.strip().replace(" ", "").replace("\u3000", "")
    s = re.sub(r"[×xX✕✖·•\|丨\[\]【】()（）\d:：，,。.]+$", "", s)   # 去尾部装饰
    s = re.sub(r"^[×xX✕✖·•\|丨]+", "", s)                          # 去首部装饰
    s = s.replace("领収", "领取").replace("领职", "领取").replace("领敢", "领取")
    s = s.replace("奨", "奖").replace("奬", "奖").replace("勵", "励")
    return s
```

尾部清理很关键：「领取成功 ×」这个胶囊按钮，OCR 经常把 × 读成 `×` / `x` / `X` / `✕`，或者和文字并成一段。清掉尾部后统一成「领取成功」，然后**点整个胶囊中心**（实测中心比点 × 稳）。

错字映射是长期积累的：RapidOCR 对「取」字有几种稳定的误识别（収/职/敢），「奖」「励」同理。遇到新的错字就往这里加，比调 `OCR_SCORE` 安全。

### 第二层：宽松匹配

```python
def text_match(recognized, target):
    a, b = normalize_text(recognized), normalize_text(target)
    if a == b or b in a: return True
    if len(a) >= 3 and a in b: return True     # 识别结果比目标短时，只允许 3 字以上子串
    if not FUZZY: return False
    hit = sum(1 for ch in b if ch in a)        # 字符重合度兜底
    return hit >= max(2, len(b) - 1)
```

`len(a) >= 3` 这个限制是为了防止「广告」误配「关闭广告」——OCR 把按钮读成只剩两个字时，宁可放过不要点错。

### 第三层：嵌词约束（本仓库新增）

```python
def target_hit(label, target):
    a, b = normalize_text(label), normalize_text(target)
    if not text_match(a, b): return False, 0.0
    if len(a) > len(b) + MAX_EXTRA_CHARS:      # 多出 2 字以上 = 广告文案嵌字
        return False, 0.0
    if a == b: return True, 3.0                # 精确
    if b in a: return True, 2.0                # 包含
    return True, 1.0                           # 模糊
```

返回**置信度**，让决策层能排序。真按钮的文字就是那四个字，OCR 至多多读一个符号；多出两个字符以上必然是别的东西嵌了这几个字（「领取**新人**奖励」）。

---

## 决策链：`match_and_click`

优先级从高到低，**命中即停**：

```python
# 1. 直播跳转拦截（最高优先级，被带进直播间整条链就断了）
try_cancel_live_enter(nodes, source, screen)   → "取消"

# 2. 已进直播间兜底
try_exit_live_room(nodes)                       → "退出直播"

# 3. 按目标列表逐个尝试
targets = REWARD_TARGETS + CLOSE_TARGETS + (SKIP_TARGETS if ENABLE_SKIP else [])
for target in targets:
    for node in nodes:
        if node in ad_nodes: continue           # AD_NOISE 拦住
        hit, conf = target_hit(label, target)   # 文字 + 嵌词约束
        if not in_roi(...): continue            # 相对坐标框
        if target in CENTER_TARGETS and not in CENTER_BOX: continue   # 二次收紧
    scored.sort(...)                            # 置信度优先，再按位置
    do_click(...)

# 4. 没有领奖目标 → 第二链入口
try_extra_entry(nodes, source, screen)          → "看视频享音质"

# 5. 终点弹窗
is_finale(nodes) and dismiss_finale()           → "终点关闭"

# 6. 空闲久了 → 从主界面重开弹窗探一次
idle_seconds() > REENTER_AFTER and try_reopen_entry(...)  → "重开弹窗"
```

排序规则：

```python
if target in CENTER_TARGETS:
    scored.sort(key=lambda s: (-s[0], (cx-midx)**2 + (cy-midy)**2))   # 置信度↓，离中心近↑
else:
    scored.sort(key=lambda s: (-s[0], -cx, cy))                        # 置信度↓，偏右上↑
```

「领取成功 ×」在右上角，所以非居中目标按 `-cx` 排序（偏右优先）。

---

## 防重复点击

两层：

```python
# 层 1：同目标同坐标 3 秒内不重复点
if (target == last_click["target"]
        and abs(x - last_click["x"]) < 20
        and abs(y - last_click["y"]) < 20
        and now - last_click["ts"] < 3.0):
    return False

# 层 2：全局冷却
CLICK_COOLDOWN = 1.0
```

层 1 解决「点了但界面没变，下一轮又扫到同一个按钮」。层 2 解决连续多个不同目标之间的动画过渡期。

上游 `CLICK_COOLDOWN = 0.4` 在红米等中低端机上会重复点击（issue #5），本仓库改 1.0。

---

## 分辨率处理

```python
def screen_size():
    out = adb(["shell", "wm", "size"]) or ""
    ms = re.findall(r"(\d+)x(\d+)", out)
    screen_cache = (int(ms[-1][0]), int(ms[-1][1])) if ms else (1080, 2400)
```

`wm size` 可能同时输出两行：

```
Physical size: 1272x2800
Override size: 1080x2400      ← 用户开了显示大小缩放
```

`screencap` 和 `input tap` 用的是 **Override（逻辑分辨率）**，所以取**最后一个**匹配值。改成第一个会在有缩放的设备上点偏。

更稳的是 `screenshot_hash()` 里的这行：

```python
set_screen_size(w, h)   # 以真实截图尺寸为准
```

截图多大就是多大，绕开 `wm size` 的一切歧义。

---

## 静音

```python
def toggle_mute():
    adb(["shell", "input", "keyevent", "164"])   # KEYCODE_VOLUME_MUTE
```

在「原音量」和 0 之间**切换**，不是设置。所以恢复时先确认当前真的是 0：

```python
def unmute():
    if get_music_volume() == 0:
        toggle_mute()
```

否则会把用户中途手动调过的音量又关掉。

上游说「本机没有 `/system/bin/media`，`cmd media_session volume --set` 不生效」—— 实测一加 PLC110 上 `--get` 能读（`volume is 0 in range [0..160]`），`--set` 确实不生效，所以只能走 keyevent。

---

## 加一个新的广告类型

以「优惠券弹窗」为例，假设它有个「开心收下」按钮需要点掉：

1. **确认文案**：截图跑 OCR，拿到精确文字和坐标
2. **加目标**：

   ```python
   REWARD_TARGETS = ["领取奖励", "继续观看"]        # 如果它是领奖按钮
   CLOSE_TARGETS  = ["领取成功", "退出不看了"]      # 如果它是关闭按钮
   ```

3. **加 ROI**（关键，不加就用默认全屏框，容易误点）：

   ```python
   TARGET_ROI = {
       ...,
       "开心收下": {"x": (0.30, 0.70), "y": (0.55, 0.70)},
   }
   ```

4. **加回归用例**到 `selftest.py` 的 `CASES`：

   ```python
   ("优惠券弹窗", [("恭喜您获得一张惊喜券",636,900),("开心收下",637,1547)], "开心收下"),
   ```

5. `python selftest.py --offline` 确认 10/10

**如果那个弹窗不该点**（比如有的是「不用了」才是正确选择），把它的特征词加进 `AD_NOISE`。

---

## 换到别的 App

这套框架对任何「弹窗按钮 + 广告倒计时」型 App 都适用。需要改的：

| 项 | 说明 |
|---|---|
| `REWARD_TARGETS` / `CLOSE_TARGETS` / `SKIP_TARGETS` | 目标文字 |
| `TARGET_ROI` / `CENTER_BOX` | 按钮位置 |
| `AD_NOISE` | 该 App 的广告素材词 |
| `LIVE_ROOM_MARKERS` | 异常页面特征（每个 App 不同） |
| `FINALE_MARKERS` | 终点页特征 |
| `EXTRA_ENTRY_RE` | 附加链入口 |

不用改的：截图/OCR/点击/坐标换算/防重复/静音/帧哈希降频 —— 这些是通用的。

---

## 性能画像（一加 PLC110）

```
screencap -p          0.44s  (min 0.41 / max 0.46)
RapidOCR W=640        1.20s
  ├ 模型首次加载       额外 1~3s（只一次）
  ├ W=480/560/720     1.24~1.38s，无实质差别
  └ 线程 0/4/8        1.41~1.46s，无差别
input tap             0.07s  (min 0.06 / max 0.10)
screencap + md5       0.51s  (md5 算 PNG 字节，几乎零成本)
uiautomator dump      2.41s  (能跑但读不到弹窗，不用)
```

单轮 ≈ 1.6s。倒计时期间优化到每 5s 一轮，省掉约 70%。

**瓶颈在 OCR 检测网络，不在算力。** 12 核机器上调线程数完全无效 —— 想快只能减少 OCR 次数（本仓库的做法），而不是让 OCR 本身更快。

---

## 测试

```bat
python selftest.py --offline
```

9 个离屏用例覆盖所有决策分支，不需要连手机。改任何配置或决策逻辑后先跑这个。

用例数据来源是**真实截图的 OCR 结果**（不是编的），所以能反映真实的识别噪声：

```python
("广告落地页(致命)", [("领取成功×",1056,199), ("领取新人奖励>>",635,1007), ...], "领取成功"),
```

注意第一条是 `'领取成功×'`（× 和文字并成一段），第二条是广告文案 —— 正好覆盖错字清理和 AD_NOISE 两个逻辑。

改完配置后建议再连真机跑 3~5 分钟，看日志有没有：
- 误点（点了广告文案）
- 空转（该点的不点）
- 异常（stderr 有 Traceback）
