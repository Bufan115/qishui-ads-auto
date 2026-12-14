# 上游与致谢

## 上游项目

| | |
|---|---|
| 仓库 | [cvabm/qishui](https://github.com/cvabm/qishui) |
| 作者 | [`cvabm`](https://github.com/cvabm)（GitHub user id 13964916） |
| 描述 | 汽水音乐自动看广告 |
| 创建 | 2026-07-14 |
| 最后 push | 2026-11-11（commit `a65a035`） |
| 语言 | Python（单文件 `qishui_auto.py`） |
| Stars / Forks | 74 / 17 |
| **许可证** | **未声明** |

上游提交历史（共 5 个提交，本仓库 fork 自 `a65a035`）：

```
a65a035 2026-11-11  chore: add .gitattributes so .bat stays CRLF on checkout
aac5a01 2026-11-11  fix: OCR 主通道 + 领取成功/取消/退出不看了 + 提速
bf8cd02 2026-07-14  feat: add Windows launcher and enable click debug dumps
07a6bb9 2026-07-14  docs: note supported Qishui Music app version 19.1.0
2919f68 2026-07-14  first commit
```

## 本仓库与上游的关系

本仓库 fork 自上游 `main`（HEAD `a65a035`），保留完整提交历史，在此之上做了：

- **5 个缺陷修复** —— 见 [FIXES.md](FIXES.md)
- **适配汽水音乐 22.0.0**（上游针对 19.1.0）
- **性能优化** —— 倒计时分片休眠、帧哈希降频、领完自动收工
- **完整文档** —— README / INSTALL / CONFIG / FIXES / TROUBLESHOOT / DEV + 2 张示意图
- **自检工具** —— `selftest.py`，含 9 个从真实截图提取的决策回归用例

核心思路、通道选型（OCR 主通道 + uiautomator 兜底）、按钮优先级设计、`normalize_text` 错字映射、ROI 防误点机制，全部来自上游。本仓库是在其上针对新版本做的修复与工程化补全。

## 关于许可证（重要）

上游仓库**没有声明任何许可证文件**。

按著作权法默认规则，「无许可证」意味着**版权所有人保留所有权利**（all rights reserved），而不是「公共领域」或「可自由使用」。GitHub 上无 LICENSE 的公开仓库，公开≠授权。

因此本仓库：

- **不添加 LICENSE 文件**，不声称对本项目拥有完整授权，也不代替上游授予任何人任何权利
- **不移除、不修改上游代码中的任何作者信息**
- 明确标注原始代码版权归 `cvabm` 所有
- 本仓库的修改与文档部分，仅以「保留上游署名、供学习交流」的方式公开

如果你要使用、二次分发或商用，请**先联系上游作者 `cvabm` 确认可行性**（上游已开启 Issues：<https://github.com/cvabm/qishui/issues>）。

## 上游的已知 Issue 与处理情况

截至本仓库整理时，上游有 3 个 open issue：

| # | 标题 | 本仓库处理 |
|---|---|---|
| [#5](https://github.com/cvabm/qishui/issues/5) | 建议将 CLICK_COOLDOWN 设置默认值为 1 | ✅ 已采纳，`CLICK_COOLDOWN = 1.0`。同时采纳该 issue 提到的 `MUTE_ON_START = True` |
| [#4](https://github.com/cvabm/qishui/issues/4) | ios 可以使用吗？ | ❌ 不适用。脚本依赖 `adb`，只支持 Android |
| [#3](https://github.com/cvabm/qishui/issues/3) | 开发手机版 App | 未跟进。另有社区分支 [niezhenhao/qishui-auto](https://github.com/niezhenhao/qishui-auto) 在做优化 |

## 其他致谢

- **[RapidOCR](https://github.com/RapidAI/RapidOCR)** —— OCR 引擎（`rapidocr-onnxruntime`），把 PaddleOCR 模型转成 ONNX 跑在 onnxruntime 上，本地推理、不联网、不上传截图
- **[opencv-python](https://opencv.org/)** / **[numpy](https://numpy.org/)** —— 图像处理
- **[Microsoft ONNX Runtime](https://onnxruntime.ai/)** —— 推理后端
- **Android platform-tools（adb）** —— 设备交互

## 依赖许可提示

本仓库使用的第三方库各自有许可证（Apache-2.0 / MIT / BSD 等）。打包分发前请自行核对各依赖的许可证要求。

## 免责声明

这是一个**自动化点击工具**，本质是替人手点界面上真实存在的按钮：不修改 App、不伪造观看进度、不加速播放、不抓包、不注入、不绕过任何校验。

但自动化行为本身可能违反目标平台的服务条款，导致账号权益受影响。使用者需自行承担全部风险。仅供学习与 Android 自动化技术交流，请勿用于任何违反平台条款的商用用途。
