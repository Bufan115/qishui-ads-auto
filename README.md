# 汽水音乐自动看广告 · Qishui Ads Auto

自动完成汽水音乐「看广告领免费听时长」的全流程挂机脚本。纯 UI 自动化：截图 + OCR + 点击真实存在的按钮。

**不修改 App、不伪造观看进度、不加速播放、不抓包、不注入。** 广告该播多久还是多久，脚本只替你把「领取奖励 / 领取成功 / 取消」这几个按钮点掉。

> 上游：[cvabm/qishui](https://github.com/cvabm/qishui)（适用 19.1.0，最后更新 2026-11-11）。
> 本仓库在其基础上适配 **汽水音乐 22.0.0**，修掉 5 个会导致「奖励拿不到 / 脚本卡死」的真实缺陷，并补齐文档。
> 上游未声明许可证，原始代码版权归 `cvabm` 所有，本仓库仅以修复与文档形式公开，详见 [docs/UPSTREAM.md](docs/UPSTREAM.md)。

---

## 30 秒上手

```bat
git clone https://github.com/Bufan115/qishui-ads-auto.git
cd qishui-ads-auto
pip install -r requirements.txt
:: 手机开 USB 调试并连电脑，确认能看到设备
adb devices
:: 手机打开汽水音乐，进到看广告页面，保持亮屏
启动.bat
```

停止：窗口里按 `Ctrl + C`（会自动恢复音量）。

完整环境准备（含 ADB 缺失、Python 版本、模拟器）见 **[docs/INSTALL.md](docs/INSTALL.md)**。

---

## 它做什么

一条完整的广告链长这样：

![状态机](docs/flow.png)

脚本每轮做一次「截图 → OCR → 匹配 → 点击」，按优先级决策：

```
取消（拦直播跳转） > 领取奖励 / 继续观看 > 领取成功 / 退出不看了 > 第二链入口 > 终点页兜底 > 跳过
```

弹窗和广告结束页同时可见时，**永远先点「领取奖励」**，不会去点背后那个「领取成功」。

## 为什么 OCR 是主通道

视频广告是持续渲染的 `SurfaceView`，画面一直在变：

- `uiautomator dump` 等不到 idle 状态，实测每次卡 2~11 秒；
- 就算 dump 成功，奖励弹窗是覆盖层，**不在它的活动窗口里**，它只能读到广告结束页的「领取成功」——放在前面会抢在领奖之前误点，直接卡死循环。

所以 `USE_UIAUTOMATOR = False` 是默认且推荐值，OCR 才是主通道。

## 点击范围（ROI）

每个目标文字都有允许点击的区域，框外即使 OCR 认出来了也不点。这是防误点的核心：

![ROI 示意](docs/roi-map.png)

所有坐标都是 **相对值（0~1）**，和设备真实分辨率无关 —— 换手机不用改框，只有 App 改了文案才需要动配置。

---

## 实测效果

设备：一加 PLC110 / Android 14 / 1272×2800 / 汽水音乐 **22.0.0**

| 指标 | 数值 |
|---|---|
| 单轮耗时 | 约 1.6s（截图 0.44s + OCR 1.2s + 点击 0.07s） |
| 5 分钟 | 26 次点击 / 7 个完整循环 / 零误点 |
| 16 分钟 | 93 次点击 / 0 异常 / stderr 干净 |
| 免费听进度 | 第 15 日 → **第 30 日全部领满** |
| 第二链（无损音质） | 第 1 日 → 第 27 日 |
| 领完后 | 自动收工退出，不挂机空转 |

---

## 相比上游修了什么

上游针对 19.1.0。在 22.0.0 上实测有 5 个真实缺陷，其中前两个会直接让当天奖励拿不到：

| # | 问题 | 后果 | 修法 |
|---|---|---|---|
| 1 | **广告文案被当成领奖按钮** | 滴滴代驾广告里的「领取新人奖励>>」被 `b in a` 判成「领取奖励」，且正好落在屏幕中央 ROI 内 → 一点就跳广告落地页，**当日奖励直接拿不到** | `AD_NOISE` 语义黑名单 + `MAX_EXTRA_CHARS` 嵌词长度约束 + `CENTER_BOX` 中心框，三层拦截 |
| 2 | **debug 截图一张都写不出来** | 目录是中文时 `cv2.imwrite` 直接返回 `False`，上游教的「看 debug_clicks 排错」根本无图可看 | 改 `cv2.imencode` + 手写二进制；加 `DEBUG_KEEP` / `DEBUG_MAX_WIDTH` 防写满磁盘 |
| 3 | **直播广告把手机自己带进直播间** | 广告链会**自动**跳进直播间（不是脚本误点），进去后屏幕上没有任何领奖目标 → 无限空转，整条链断掉 | `LIVE_ROOM_MARKERS` 特征词命中 ≥3 个就按 BACK；`LIVE_ROOM_BACK_MAX` 封顶防止退到桌面 |
| 4 | **满 30 天后卡在终点弹窗** | 「恭喜获得 第30日畅听」里没有领奖按钮（「提醒我每天来」是订阅提醒），脚本只会空转 | `FINALE_MARKERS` 判定 + 自动识别「看N个视频享今日无损音质」进第二条链 |
| 5 | **倒计时期间疯狂空转** | 广告 30~40s，每轮 1.6s，整段白跑 20 多次全屏识别 | 解析「N秒后可领取奖励」分片休眠；帧哈希不变时降频；领完自动退出 |

详细复现过程和逐条分析 → [docs/FIXES.md](docs/FIXES.md)

---

## 配置速查

全部配置集中在 `qishui_auto.py` 顶部「配置区」，改完直接重跑，不用重装。

| 配置 | 默认 | 作用 |
|---|---|---|
| `REWARD_TARGETS` | `["领取奖励","继续观看"]` | 领奖按钮文字。**App 升级后一直不点，先改这里** |
| `CLOSE_TARGETS` | `["领取成功","退出不看了"]` | 关广告类按钮 |
| `AD_NOISE` | 见代码 | 广告素材噪声词，命中就不点（防跳落地页） |
| `TARGET_ROI` | 见代码 | 各目标允许点击的区域，防误点 |
| `ENABLE_SKIP` | `False` | 22.0.0 上点跳过会把奖励点没，**别开** |
| `USE_UIAUTOMATOR` | `False` | 只作兜底，开启会抢占 OCR |
| `CLICK_COOLDOWN` | `1.0` | 点击后冷却，中低端机别设太小 |
| `COUNTDOWN_CHUNK` | `5.0` | 倒计时期间每几秒重读一次 |
| `MAX_IDLE_SECONDS` | `180` | 多久没目标就自动收工，`0` = 永不退出 |
| `MUTE_ON_START` | `True` | 广告期间静音，退出恢复 |
| `SAVE_CLICK_DEBUG` | `True` | 命中时保存标注截图到 `debug_clicks/` |

完整逐项说明（含每个值怎么来的、什么情况下该改）→ [docs/CONFIG.md](docs/CONFIG.md)

---

## 排错

先跑自检，它会一次性告诉你环境哪里不对：

```bat
python selftest.py
```

| 现象 | 原因 / 处理 |
|---|---|
| 一直打印「等待中…」 | 手机锁屏了，或 App 文案变了改 `REWARD_TARGETS` |
| 点了但没拿到奖励 | 开 `ENABLE_SKIP` 或误点了广告文案，看 `debug_clicks/` 标注图 |
| 提示「没有可用通道」 | `pip install -r requirements.txt` 没装成功（多为 Python 3.14 无 onnxruntime 轮子，换 3.10~3.12） |
| 截图全黑 | 受保护页面或锁屏；部分机型需要关闭「禁止截屏」 |
| 点偏了 | 看 `debug_clicks/` 里十字位置，调 `TARGET_ROI` |
| 卡在直播间不出来 | 调低 `LIVE_ROOM_MIN_HITS`，或加直播特征词 |

完整排错手册（含每条命令的输出示例）→ [docs/TROUBLESHOOT.md](docs/TROUBLESHOOT.md)

---

## 项目结构

```
qishui-ads-auto/
├─ qishui_auto.py      主脚本（826 行，配置全在顶部）
├─ 启动.bat            Windows 一键启动（自动定位 adb、检查设备与依赖）
├─ selftest.py         环境自检 + 决策回归用例
├─ requirements.txt    opencv-python / numpy / rapidocr-onnxruntime
├─ debug_clicks/       标注截图（自动滚动清理，不提交）
└─ docs/
   ├─ INSTALL.md         从零装环境
   ├─ CONFIG.md          配置项逐项详解
   ├─ FIXES.md           5 个缺陷的复现与修复
   ├─ TROUBLESHOOT.md    排错手册
   ├─ DEV.md             原理与二次开发
   ├─ UPSTREAM.md        上游与致谢
   ├─ flow.png           状态机图
   └─ roi-map.png        ROI 示意图
```

---

## 风险提示

- 这是**自动化点击工具**，本质是替人手点按钮。平台若判定为异常行为，可能影响账号权益，风险自负。
- 脚本只点界面上真实存在的按钮，不修改 App 数据、不伪造观看时长、不绕过任何校验。
- 挂机时请保持手机在旁，`LIVE_ROOM_BACK_MAX` / `REENTER_MAX` 等上限就是为了防止它在异常页面一路乱退。
- 仅供学习与自动化技术交流，请勿用于任何违反平台条款的商用用途。

## 许可与致谢

- 原始项目与思路：[cvabm/qishui](https://github.com/cvabm/qishui) — 上游未声明许可证，原始代码版权归作者 `cvabm` 所有。
- OCR 引擎：[RapidOCR](https://github.com/RapidAI/RapidOCR)（onnxruntime 后端）。
- 本仓库的修改与文档以「保留上游署名」为前提公开，详见 [docs/UPSTREAM.md](docs/UPSTREAM.md)。
