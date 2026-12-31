<img src="docs/images/hero.svg" alt="KeepHz：荣耀设备录屏时屏幕保持 120 Hz。系统录屏和 scrcpy 会把屏幕降到 60 Hz，KeepHz 不会。" width="100%">

# KeepHz

[English](README.md) · **中文**

荣耀手机和平板一开始录屏，MagicOS 就会把屏幕从 120 Hz 降到 60 Hz，正在玩的游戏也跟着变卡。KeepHz 是一个安卓录屏应用，录制时屏幕保持 120 Hz。**不需要 root，不需要电脑，不需要数据线。**

[**下载安卓版**](../../releases/latest) · [报告你的机型](../../issues/new/choose)

<img src="docs/images/app.png" alt="KeepHz 应用界面：待机和录制中" width="100%">

*界面截图使用演示数据。*

## 怎么用

1. 在 [Releases](../../releases/latest) 下载 `KeepHz-Android.apk` 并安装。
2. 点 **Record**，允许录制屏幕和声音。
3. 开始游戏。视频保存在 `Movies/KeepHz`。

目前界面为英文。

## 特点

- **游戏不降速。** 视频可选 30 到 120 FPS、720p 到原始分辨率、码率、H.265 或 H.264，声音可选全部、单个应用或无声。
- **显示屏幕的真实刷新率。** 每一次掉帧都会留下记录。
- **中断会提醒。** 如果视频停止保存，手机会振动并提醒你。

## 已测试的机型

| 机型 | 用 KeepHz 录制时 | 同样的录制，不用这个方法 | 测试 |
|---|---|---|---|
| **荣耀 MagicPad 2**（ROD2-W09），MagicOS 10 | **120 Hz**，120 FPS | 60 | 作者，2026年12月 |
| **HONOR 200 Pro**（ELP-NX9），MagicOS 11 | **120 Hz**，120 FPS | 60 | 作者，2026年12月 |
| **HONOR 200**（ELI-NX9），MagicOS 11 | **120 Hz**，117 FPS | 60 | 作者，2026年12月 |
| **HONOR 400 Smart**（LGN-LX1），MagicOS 9 | **90 Hz**，89 FPS | 60 | 作者，2026年12月 |
| **荣耀 MagicPad 4**（YLE-W09），MagicOS 11 | **120 FPS**，原生分辨率 | — | 用户反馈，2026年12月 |

作者的数据由电脑版引擎测得，安卓版使用同样的方法。用户反馈来自安卓版。在 HONOR 200 Pro 上用安卓版以 120 FPS、原生分辨率录制约一分钟，屏幕保持 120 Hz，6437 帧中只丢了 2 帧。安卓版还没有在 MagicOS 9 上测试过，可能会降到 60 Hz。

**作者测试的都是海外型号，目前还没有确认的国行机型结果。** 如果你愿意录一分钟试试，不管成功还是失败，都请[告诉我机型和 MagicOS 版本](../../issues/new/choose)，可以用中文写。其他品牌不支持。

## 需要知道的

- 同样的方法在 MagicOS 9、10 和 11 上都有效。如果系统更新后失效，请[告诉我](../../issues/new/choose)。
- 长时间以 120 FPS 录制可能会让设备发热。选 60 FPS 负担更小，游戏仍以 120 Hz 运行。
- 可以选择每 5、15 或 30 分钟自动生成一个新文件，录制不会中断。

需要用 OBS 直播，可以看[电脑版说明](docs/PC.md)（英文）。原理见[英文文档](docs/HOW_IT_WORKS.md)。
