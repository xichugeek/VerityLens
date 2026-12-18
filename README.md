<img src="frontend/public/logo.svg" width="62" alt="VerityLens">

# VerityLens (v0.2.0)

[English](README.en.md) · [安装与配置](docs/INSTALL.md) · [架构](docs/ARCHITECTURE.md) · [API](docs/API.md) · [验收报告](docs/TEST_REPORT.md) · [MIT License](LICENSE)

**VerityLens** 是 XichuGeek 开源的本机**多模态视频证据与真相核查工作台**。把发布会、采访、演讲或辩论视频拖进工作台（或直接粘贴公开视频链接），自动沿时间轴提取关键陈述、标记未来预测与量化数字、比对前后矛盾与公开数据来源，并融合声音语调、画面动作与关键点变化，标出最值得优先复核的高信息量时刻。**点击任意证据即可秒跳回原视频画面，并一键导出带时间戳的 HTML / PDF / JSON 证据报告。**

![有字幕、证据和时间轴的工作台](demo/workspace.png)

## 核心能力（v0.2.0）

- **零门槛两种导入**：
  1. **粘贴公网视频链接导入**（内置 `yt-dlp` 自动拉取视频与现有英/中文字幕，支持截取前 N 秒快速核查）；
  2. **本地拖拽导入**（MP4 / MOV / WebM / MKV + `.srt` / `.vtt` / Whisper `.json` 字幕自动配对）。
- **多模态跨轨道对齐**：同步分析音频波形、响度与基频（语调半音偏移）、画面变化/OpenCV 或 MediaPipe 头部姿态与手势幅度变化，标出“高优先级复核时刻”。
- **多源结构化事实核查与冲突比对**：
  - 本地离线即可自动抓取**同片前后数字/地点矛盾**与**跨视频陈述对比**；
  - 授权联网后支持查询**世界银行开放数据**（首都、年度人口、名义 GDP）与**维基百科公开摘要**（开放域实体背景、创立年份、未来预测与量化陈述标注）。
- **可溯源三格式报告**：一键导出 **HTML、PDF、JSON**，报告中的时间戳可直接回链至本机工作台对应原画面。
- **数据主权与隐私默认留在本地**：原始视频与分析库全部存在本机 `data/`，严格限制仅监听 `127.0.0.1`、禁止跨站访问。

## 快速上手（Windows 观众推荐）

### 方式一：下载预构建 Windows Release 包（无需安装 Node.js）
1. 在 GitHub Releases 或配套网盘下载 `VerityLens-v0.2.0-win.zip` 并解压。
2. 确保本机已安装 64 位 **Python 3.12**（支持 3.11–3.13，安装时勾选 `Add python.exe to PATH`）与 Chrome / Edge。
3. 双击 [Start-VerityLens.cmd](Start-VerityLens.cmd)。首次启动会自动创建隔离 `.venv`、安装固定版本依赖并校验下载 FFmpeg 9.1（因为发布包已自带预构建前端 `frontend/dist`，**无需安装 Node.js**）。
4. 浏览器会自动打开 [http://127.0.0.1:8765](http://127.0.0.1:8765)。

### 方式二：从源码运行（开发者）
需要 64 位 Python 3.12（或 3.11–3.13）、Node.js 22.12+ 与 Chrome / Edge，直接双击 [Start-VerityLens.cmd](Start-VerityLens.cmd) 即可自动安装前后端依赖并启动。

### 方式三：Docker Compose
```powershell
docker compose up -d --build
```
启动后同样访问 [http://127.0.0.1:8765](http://127.0.0.1:8765)（已内置 FFmpeg、Chromium、Noto CJK 字体与 `yt-dlp`）。

## 30 秒体验示例
1. 将 [中文测试片](demo/zh.mp4) 和 [配套字幕](demo/zh.srt) 一起拖入工作台（或用 [英文测试片](demo/en.mp4) + [Whisper 转写](demo/en.asr.json)）。
2. 勾选联网核查后，查看工作台自动抓出的 `4.882s`（“十二名成员”）与 `8.960s`（“二十名成员”）数值冲突，以及“巴黎 / 里昂”与未注明来源的获奖陈述。
3. 也可以点击左侧“链接导入”按钮，直接粘贴带字幕的公开演讲/发布会视频链接进行多模态核查，并导出中文 PDF 证据报告。

[操作录屏](demo/walkthrough.mp4) · [演示素材说明](demo/README.md) · [矢量标志](frontend/public/logo.svg)

## 运行方式、数据去向与科学边界

| 功能 | 数据去向 | 可见结果 |
| --- | --- | --- |
| 默认本地（零配置） | 文件全部保存在本机 | 解码、预览、多轨波形、语调/响度、画面轨迹、字幕陈述分类、前后冲突与跨片比较 |
| 链接导入（可选） | 向用户输入的目标公网 HTTPS 地址拉取媒体与字幕 | 通过 `yt-dlp` 下载至本机任务目录并自动配对字幕（内置私网/回环地址 SSRF 防护） |
| 联网核查（可选） | 世界银行开放数据 / 维基百科公开 API | 核对首都、人口、GDP 及开放域公开百科背景，区分未来预测与量化表述；未匹配时标为证据不足 |
| 云端转写与精细关键点（可选进阶） | 需另行配置 [XichuColab](https://github.com/xichugeek) MCP 并单独勾选 | 在 Google Colab T4 上运行 Faster-Whisper 多语言词级转写与 MediaPipe 面部/姿态关键点，跑完自动关机核账 |
| 付费大模型备注（可选进阶） | 需服务端配置密钥、先报价再确认；仅发字幕文字 | 输出独立模型备注，保留对应原话，不会改写来源判定 |

> **科学边界声明**：阅读结果时必须结合原视频语境。声学分组无法确认说话人身份，手势幅度、头部姿态与语调偏移**仅用于标注高信息量复核时刻，不代表心理状态、意图或诚实程度**。本软件**不提供任何“测谎分数”**。详见 [媒体指标](docs/MEDIA.md)、[关键点](docs/LANDMARKS.md) 与 [语义规则](docs/SEMANTICS.md)。

## 开源许可

本项目源码采用 [MIT License](LICENSE) 开源。第三方依赖与素材许可清单见 [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md)，实测验收记录见 [docs/TEST_REPORT.md](docs/TEST_REPORT.md)。
