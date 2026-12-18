# 安装与部署 · Installation

## Windows 直接运行

- **使用预构建 Release 压缩包（推荐普通观众）**：只需 64 位 **Python 3.12**（支持 3.11–3.13，安装时勾选 `Add python.exe to PATH`）与 Chrome / Edge，**无需安装 Node.js**。解压 `VerityLens-v0.2.0-win.zip` 后双击 `Start-VerityLens.cmd` 即可自动创建 `.venv`、安装固定依赖（含 `yt-dlp`）并下载校验 FFmpeg 9.1。
- **从源码运行（开发者）**：另需 Node.js 22.12+ 与 npm。建议至少预留原始素材大小三倍的空间。上传过程中系统临时目录还会暂存一份大文件。首次安装需要能访问 PyPI、FFmpeg 发行站点（源码模式还需访问 npm）。

1. 在仓库根目录双击 [Start-VerityLens.cmd](../Start-VerityLens.cmd)。脚本使用项目内 `.venv` 和 `.tools`，不修改系统网络配置。首次启动安装依赖、校验并解压 FFmpeg、构建网页。
2. 访问 [http://127.0.0.1:8765](http://127.0.0.1:8765)。在工作台选择视频与字幕。拖入一段视频与一份字幕可自动配对。已运行时再次启动会打开现有实例。
3. 若浏览器未打开，可手动访问地址。在命令窗口按 Ctrl+C 可以正常退出。等待云端任务显示 0 台实例后再关闭电脑。

```powershell
.\Start-VerityLens.cmd -Check
.\Start-VerityLens.cmd -NoBrowser
```

手工安装或开发时，在项目根目录执行以下命令。手工方式需要自备 FFmpeg 和 FFprobe，且 FFmpeg 带有 libx264 和 AAC 编码器。若未安装 Chrome 或 Edge，可在虚拟环境中执行 `python -m playwright install chromium`。开发前端可单独运行 `npm --prefix frontend run dev`，Vite 会将 API 转发给 8765 端口。

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run build
.venv\Scripts\python -m backend.serve
```

## Docker Compose

```powershell
docker compose up -d --build
docker compose ps
docker compose logs --tail=50
docker compose down
```

镜像含 FFmpeg、Chromium 与 Noto CJK 字体。服务以非 root 身份运行，只将端口映射到宿主机环回地址。Windows 本机服务也运行时，可在执行 Compose 前设置 `$env:VERITY_PORT='18765'`。容器使用名为 `evidence` 的卷。普通 down 保留数据，删除卷会丢失全部容器任务。默认 Compose 不挂载 Windows 配置、OAuth 或用户视频目录，不提供 Colab 转写。容器可导入现成字幕。若需要模型增强，在个人 Compose 覆盖配置中引用外部秘密，避免把密钥写入仓库、镜像层或命令历史。

## 本机配置

服务进程在启动时继承操作系统提供的环境。项目不自动加载 .env，不要求填写密钥即可运行。更换配置后重启服务。密钥只供后端使用，切勿在 Vite 变量、浏览器、仓库或日志里保存它们。

| 变量 | 作用及默认值 |
| --- | --- |
| VERITY_DATA | 本机任务路径，默认项目下的 data，Docker 使用 /data。仅允许受信用户写入 |
| VERITY_MAX_MIB / VERITY_MAX_DURATION_S | 单文件 8192 MiB，媒体最长 86,400 秒 |
| FFMPEG_BIN / FFPROBE_BIN | 两个程序的完整路径。优先于 .tools 与 PATH |
| VERITY_BROWSER | PDF 渲染使用的 Chrome、Edge 或 Chromium 可执行文件 |
| VERITY_CODEX_CONFIG | 可信 Codex config.toml 路径。默认使用 CODEX_HOME 或用户目录下的 .codex。仅查找 mcp_servers.xichu_colab |
| OPENAI_API_KEY | OpenAI Responses API 可选凭据，使用 gpt-6.3-astra |
| VERITY_MODEL_URL / VERITY_MODEL_ID / VERITY_MODEL_KEY | 可信第三方 HTTPS Chat Completions 完整端点、模型 ID 与服务端密钥 |
| VERITY_INPUT_USD_M / VERITY_OUTPUT_USD_M | 第三方每百万输入和输出 token 的美元价格。两项均需显式填写，报价依赖管理员提供的数据 |

## Colab 工作流

先在本机独立安装并授权 XichuColab MCP。应用使用已配置的 stdio 程序，凭据仍由该程序管理。不要将 OAuth 加入项目。服务可在识别配置后展示选择框，授权有效性和余额在实际请求前核验。

```powershell
.venv\Scripts\python -m scripts.check_colab
```

导入时分开确认音频转写和画面关键点。前者上传同步的单声道 FLAC，后者上传小尺寸无声视频。两项都选时共用一台 T4。单任务云端输入合计不超过 200 MiB，执行超时设为 30 分钟。运行前读取余额和临期批次。若已有实例或可用余额低于 1 CU，跳过开卡并保留本地预览。下载后或发生异常时，服务请求释放本任务专属实例并复查计费面板。关机信息会显示在任务中。遇到断电、进程被强杀或关机未确认，请立即在 XichuColab 面板核对实例并释放本任务的运行时。程序不会停止其他任务的实例。

## 排查与备份

- 无法预览时检查文件解码器、封装、磁盘余量和 8K 限制。使用 `-Check` 检查工具版本。
- 视频无字幕时仍可看波形、抽样帧和动作事件。导入已校正字幕可重新比较。付费模型必须先有字幕，建议校正后单独提交。
- 出现 HTTP 429 时检查当前密钥所属项目的额度或限流。服务不会自动重复付费调用。重试按钮只做本地处理并保留原联网核查选项。若要重提付费服务，需要新建任务并重新确认。
- 停机后一起备份 SQLite 文件与任务目录。任务在本机明文保存。删除任务会移除其工作副本，不会删除原始导入路径或已导出的文件。仅面向单用户桌面，勿映射到公网或不受信局域网。
