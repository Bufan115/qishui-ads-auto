# 安装与环境准备

目标：从零到 `启动.bat` 能跑起来。全程只需要 **Python + ADB + 一根数据线**。

---

## 0. 检查现状

打开 PowerShell 或 CMD：

```bat
python --version
adb version
adb devices
```

三条都有正常输出就可以直接跳到 [第 3 步 连手机](#3-连手机)。

---

## 1. Python 3.10 ~ 3.12

> ⚠️ **不要用 Python 3.13/3.14**。`onnxruntime` 在新版本上常常没有预编译轮子，`pip install` 会失败或退化成源码编译（极慢且大概率报错）。

Windows 安装：

1. 去 <https://www.python.org/downloads/> 下载 3.12.x
2. 安装时**必须勾选 `Add python.exe to PATH`**（第一个界面最下面）
3. 装完重开一个终端验证：

```bat
python --version
:: 期望 Python 3.12.x
```

已经装了 3.13/3.14 怎么办？不用卸载，装个 3.12 并存即可。`启动.bat` 里用的是 `python`，如果它指向高版本，改用 `py -3.12` 启动：

```bat
py -3.12 -m pip install -r requirements.txt
py -3.12 qishui_auto.py
```

macOS / Linux：

```bash
brew install python@3.12        # macOS
sudo apt install python3.12     # Debian/Ubuntu（可能需 deadsnakes PPA）
```

脚本本身跨平台，只是 `启动.bat` 是 Windows 专用；其他系统直接 `python3 qishui_auto.py`。

---

## 2. ADB（platform-tools）

### 方案 A：官方 platform-tools（推荐）

1. 下载 <https://developer.android.com/tools/releases/platform-tools>
2. 解压到任意目录，例如 `C:\platform-tools`
3. 加入 PATH：

   **图形界面**：`Win + R` → `sysdm.cpl` → 高级 → 环境变量 → 编辑用户 `Path` → 新建 → 填 `C:\platform-tools`

   **命令行**（PowerShell，一次性搞定）：

   ```powershell
   $dir = "C:\platform-tools"
   $p = [Environment]::GetEnvironmentVariable("Path","User")
   if (($p -split ';') -notcontains $dir) {
     [Environment]::SetEnvironmentVariable("Path", "$($p.TrimEnd(';'));$dir", "User")
   }
   ```

4. **重开终端**验证：

   ```bat
   adb version
   :: Android Debug Bridge version 1.0.41
   ```

### 方案 B：放在项目目录里（免配 PATH）

`启动.bat` 会自动找**脚本同级目录下的 `platform-tools\adb.exe`** 并临时加进 PATH：

```
qishui-ads-auto/
├─ platform-tools/
│  └─ adb.exe          ← 放这里就能直接用
├─ qishui_auto.py
└─ 启动.bat
```

本仓库开发时用的就是这个方式，适合不想动系统环境变量的场景。

### 方案 C：已装安卓模拟器

MuMu / 雷电 / 夜神 / BlueStacks 都自带 adb，可以直接借用：

```bat
:: MuMu 示例
"C:\Program Files\Netease\MuMu\nx_main\adb.exe" version
```

但**模拟器跑汽水音乐经常拿不到真实广告填充**（广告 SDK 会看设备指纹），实测真机 USB 最稳。

---

## 3. 连手机

### 真机（推荐）

1. 手机 `设置 → 关于本机` 连点 **版本号 7 次** 打开开发者模式
2. `设置 → 开发者选项` 打开 **USB 调试**
3. 数据线连电脑，手机上弹出的「允许 USB 调试」勾选**一律允许** → 确定
4. 验证：

```bat
adb devices
```

```
List of devices attached
3B6F5SE8GCL2SQ3E        device          ← 出现这行且是 device 就 OK
```

常见异常：

| 输出 | 含义 | 处理 |
|---|---|---|
| 列表为空 | 驱动没装 / 线是充电线 / 未授权 | 换数据线，装手机助手驱动，手机上点允许 |
| `unauthorized` | 授权弹窗没点 | 拔插一次，注意看手机弹窗 |
| `offline` | adb 版本冲突 | `adb kill-server` 后重开 |
| `device` 但命令报错 | 多设备 | 用 `adb -s 序列号 shell ...` |

部分品牌（小米/OPPO/vivo）还需要额外打开 **「USB 安全调试」/「USB 调试（安全设置）」**，否则 `input tap` 会被系统拒绝——这是脚本点不动的最常见原因。

### 模拟器

```bat
adb connect 127.0.0.1:7555      :: MuMu 12
adb connect 127.0.0.1:16384     :: MuMu 15
adb connect 127.0.0.1:5555      :: 雷电/夜神 常见端口
adb devices
```

---

## 4. Python 依赖

```bat
pip install -r requirements.txt
```

三个包缺一不可（OCR 是主通道）：

```
opencv-python          截图解码、图像缩放、标注画框
numpy                  数组运算
rapidocr-onnxruntime   OCR 引擎（含 PaddleOCR 转出的 onnx 模型）
```

国内网络慢可以换源：

```bat
pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

装完验证（`selftest.py` 会自动做这件事）：

```bat
python -c "import cv2, numpy, rapidocr_onnxruntime; print('OK')"
```

> RapidOCR 首次调用会加载模型，多花 1~3 秒，属正常现象，之后每轮约 1.2s。

---

## 5. 自检

**强烈建议第一次跑之前先执行这个**，它会把环境问题一次性全报出来：

```bat
python selftest.py
```

输出示例（全绿就可以直接 `启动.bat`）：

```
=== Python ===
  [OK] Python 3.12.10  C:\Users\...\python.exe

=== 依赖 ===
  [OK] cv2 5.1.0
  [OK] numpy 2.5.3
  [OK] rapidocr_onnxruntime 1.4.4
  [OK] onnxruntime 1.32.0
  [OK] cv2.imencode 可用（debug 截图不依赖 imwrite，中文路径安全）

=== ADB ===
  [OK] adb 1.0.41

=== 设备 ===
  [OK] 在线设备 1 台：3B6F5SE8GCL2SQ3E
  [OK] 机型 PLC110 / Android 14
  [OK] 汽水音乐 22.0.0
  [OK] wm size 最后一组 = 1272x2800（脚本取最后一组=逻辑分辨率）
  [OK] input tap 可用
  [OK] 屏幕点亮

=== 通道耗时 ===
  [OK] screencap 0.44s   OCR 1.20s   单轮约 1.64s
  [OK] 分辨率 1272x2800，读到 11 个文本块
  [OK] debug_clicks 可写（...\debug_clicks）

=== 决策回归（9 个离屏用例） ===
  [OK] 广告落地页(致命)        → 领取成功
  [OK] 领奖弹窗               → 领取奖励
  [OK] 倒计时中               → None
  [OK] 直播倒计时             → 取消
  [OK] 退出面板               → 退出不看了
  [OK] 直播间兜底             → 退出直播
  [OK] 终点弹窗               → 终点关闭
  [OK] 终点+第二链入口         → 看视频享音质
  [OK] 主界面(空闲)           → None
  —— 9/9 通过

====================================================
结论：环境正常，双击 启动.bat 即可开始
```

没连手机时只想验证代码本身，加 `--offline`（跳过设备段，不需要 adb 也能跑）：

```bat
python selftest.py --offline
```

---

## 6. 开跑

1. 手机打开汽水音乐，进入看广告页面（「免费听30天」那个入口）
2. **保持亮屏、别锁屏**（锁屏后截到的是锁屏界面，脚本会一直「等待中」）
   建议：`设置 → 显示 → 屏幕超时` 调到最长，或开发者选项里开「充电时屏幕不休眠」
3. 双击 `启动.bat`
4. 停止：`Ctrl + C`（会自动恢复音量）

领满后脚本会自己打印「今日奖励应已领完，自动退出」并收工，不用一直盯着。

---

## 卸载 / 清理

删掉整个目录即可，脚本不写注册表、不留服务、不改系统配置。唯一可能残留的是你自己加过的 PATH 条目。
