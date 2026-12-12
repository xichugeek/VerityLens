<img src="frontend/public/logo.svg" width="62" alt="VerityLens">

# VerityLens

[English](README.en.md) · [安装与配置](docs/INSTALL.md) · [架构](docs/ARCHITECTURE.md) · [API](docs/API.md) · [验收报告](docs/TEST_REPORT.md)

VerityLens 是 XichuGeek 开发的本机视频证据工作台。导入采访、演讲或辩论素材，沿时间轴核对原话、可能互相冲突的陈述和外部来源。点击证据即可返回对应画面。

![有字幕、证据和时间轴的工作台](demo/workspace.png)

## 第一次运行

Windows 需要 64 位 Python 3.12、Node.js 22.12+ 与 Chrome 或 Edge。双击 [Start-VerityLens.cmd](Start-VerityLens.cmd) 后打开 [本机工作台](http://127.0.0.1:8765)。首次运行需要联网下载开发依赖和 FFmpeg。已有运行环境时可离线使用。

也可以在已启动 Docker 的环境中执行 `docker compose up -d --build`。两种启动方式默认使用同一端口，数据目录互相独立。容器默认支持本地分析、已授权的联网核查与三种导出。

1. 将 [中文测试片](demo/zh.mp4) 和 [配套字幕](demo/zh.srt) 一起拖入工作台。也可用 [英文测试片](demo/en.mp4) 和 [原始 Whisper 转写](demo/en.asr.json)。
2. 默认离线。允许联网查证时，应用可向世界银行获取公开的国家数据集。在中文片中比较 4.882 秒的“十二名成员”和 8.960 秒的“二十名成员”，再检查巴黎、里昂和未注明来源的获奖说法。
3. 点击右侧原话、报告时间、波形或轨道条回看片段。选择两段已完成的视频对照陈述。可切换中英文、全屏和演示模式。
4. 报告支持 HTML、PDF 和 JSON。HTML 和 PDF 时间链接需要原工作台仍保存相应任务，并在导出时的端口运行。

[操作录屏](demo/walkthrough.mp4) · [演示素材说明](demo/README.md) · [矢量标志](frontend/public/logo.svg)

## 运行方式和数据边界

| 功能 | 数据去向 | 可见结果 |
| --- | --- | --- |
| 默认本地 | 文件保存在本机 | 解码、预览、分段、视觉轨迹、声音特征、字幕规则分析。无字幕时不虚构原话 |
| 联网核查 | 世界银行公开数据接口，可能透露语言、年份和指标 | 当前覆盖首都、指定年份国家总人口及美元计价的名义 GDP。来源不可用或不匹配时标为证据不足 |
| 自动转写 | 须单独勾选。向 Google Colab T4 传送单声道音频 | Faster-Whisper 多语言识别、词时间戳和字幕同步 |
| 精细关键点 | 须另行勾选。向 Google Colab 传送最多 1,200 帧低分辨率无声视频 | MediaPipe 面部关键点、头部角度和姿态。画面仍可能识别个人 |
| Astra 或兼容服务 | 需服务端配置、字幕、报价和确认。只发送字幕文字与分析提示 | 独立模型备注，保留对应原话。不会改写来源判定 |

Codex 用于开发。运行时不会继承开发会话额度。付费增强使用独立 API 账单，Colab 使用 CU。所有语音、神经网络视觉模型只在授权的云端运行，失败时不调用本机模型。

**阅读结果时需要保留语境。** 声学分组无法确认身份，动作与音调不说明意图或诚实程度。冲突可能来自不同年份、主体、说话人或字幕错误。软件不提供测谎分数。参阅 [媒体指标](docs/MEDIA.md)、[关键点](docs/LANDMARKS.md) 和 [语义规则](docs/SEMANTICS.md)。

## 项目状态

私有验收版。源代码与标志尚未指定公开许可。合成语音样片用于内部验收，公开前请复核素材权利和 [第三方许可](docs/THIRD_PARTY.md)。已实测范围、失败记录和使用限制以 [验收报告](docs/TEST_REPORT.md) 为准。
