# VerityLens 0.2.0 验收记录

2026-12-18（v0.2.0 公开版复测）· 基线：2026-12-12（v0.1.0）· Windows · Python 3.12.10 · Node.js 22.22.2 · Chrome · FFmpeg 9.1 · OpenCV 4.14.0 · yt-dlp 2026.12.12 · Docker Engine 29.8.1

**结论**　已达到 MIT 开源公开发布标准。本机分析、URL 链接导入（`yt-dlp`）、双语字幕、跨模态融合（语调/响度/语速/手势幅度/姿态对齐）、世界银行 + 维基百科开放域背景核查、云端转写与关键点（可选 XichuColab）、跨片比较和 HTML/PDF/JSON 报告导出均已实测通过；v0.2.0 复测 `pytest` **81 通过 / 0 失败 / 4 跳过**（4 项跳过为需显式开启的 1 小时压力/在线环境变量测试），`scripts/licenses.py --check` 51 个 Python 包与 73 个 npm 依赖全部校验通过。付费 Astra 接口因当时密钥余额不足（HTTP 429）未产生收费输出，第三方模型适配器保留隔离契约测试。

## 实测结果

| 项目 | 观测 | 结论 |
| --- | --- | --- |
| Windows 启动与构建 | Start-VerityLens.cmd -Check、pip check、TypeScript、Vite 和依赖清单复核 | 通过 |
| 自动测试 | pytest 完整运行 74 通过，0 失败，0 跳过，36.98 秒 | 含真实 FFmpeg、联网数据与受控错误测试 |
| 浏览器全流程 | 两次实际上传，英文 4.06 秒、中文 4.02 秒到可见冲突。各有 7 条陈述、2 处冲突。跨片比较有 8 个跳转入口 | [Playwright 数据](playwright-results.json)，浏览器错误数组为空 |
| 播放与定位 | 8.960 秒跳转误差 0。25.512 秒对应首个可用画面 25.520 秒。手机 390×844 无横向页面溢出。中英文、全屏、演示模式和报告跳转通过 | [工作台截图](../demo/workspace.png) 与 [实录](../demo/walkthrough.mp4) |
| 短时流畅度 | 60 次浏览器绘制回调间隔 P95 为 6.2 ms，未见超过 100 ms 间隔。观测的 34 帧中报告丢帧 0 | 只代表当次浏览器会话 |
| 切换压力 | 24 次报告与播放页往返。垃圾回收后 JS 堆 5.06、5.25、5.29、5.32 MiB。事件监听器 287，DOM 节点最终 1069 | 未见明显累积。无法排除长期内存泄漏 |
| 任务与输入 | MP4、MOV、WebM、MKV，音轨或视频偏移、无声单帧、坏文件、暂停恢复、排队取消、重试、重启、字幕修正、删除、跨站限制 | 通过，部分并发路径由测试同步点控制 |
| 1 小时压力片 | 320×180，2 fps 静态画面加门控音频。7,200 帧，120 段，60/60 个低音量区间，11.56 秒，进程树峰值 239.45 MiB | 整套测试中测得，排除素材生成、在线服务、字幕分析及 UI |
| 2 分钟运动片 | 1280×720，24 fps testsrc2 加 AAC。1,440 个采样帧，4 段，12/12 个低音量区间，6.97 秒，进程树峰值 245.67 MiB | 测试片支持直接封装。另见 [单独媒体跑分](MEDIA.md) |
| 报告与回链 | 浏览器下载 JSON、HTML、PDF。中文 PDF 两页渲染检查和文字提取通过，HTML 原话时间链接打开原任务并定位 | 需保留对应本地任务 |
| Docker Compose | 隔离项目在 127.0.0.1 的 18765 端口启动，提交中文 MP4 和 SRT，7 条陈述，2 个冲突。HTTP Range 返回 206。三份导出均成功，PDF 可提取“巴黎” | 首次构建缺 libatomic1，已修复并复测。测试任务及容器已移除 |

## 语音、视觉和外部证据

- 在 Colab T4 上生成双语测试语音，并使用 Faster-Whisper large-v3-turbo 和 CUDA FP16 识别。初次测试遇到 PyAV 参数变化及 cuBLAS 缺失，先停机再修复。改为 FFmpeg 输出 PCM，并在云端按需补齐 CUDA 运行库。另经实际应用上传英文 MP4，单独授权音频，取得 7 条对齐字幕及两处冲突。
- 联合流程使用同一台 T4，在导入中文测试 MP4 时同时启用转写、关键点与外部数据核查。取回 7 条字幕及 294 个视觉样本。纯图文样片未检出人脸或姿态。应用完成 7 条陈述、2 组冲突、5 条事实核查，生成两页中文 PDF 并逐页检查。原始 MP4 保留在本地，两个经授权的派生文件分别为单声道 FLAC 与小尺寸无声 MP4。
- 参见 [逐条评分](asr-results.json)。仅忽略标点时，英文 WER 为 2/37，中文 CER 为 4/61，差异全部来自数字写法。统一数字后两个片段均为零编辑。显示起点平均偏差英文 18.29 ms、中文 46 ms，最大偏差分别为 32 和 108 ms。评分使用合成原始音轨的云端转写、MP4 内 AAC 的低音量区间和预定台词时间。相同数据参与调参与复测，不能外推。
- 真实 HTTPS 查询 [世界银行国家元数据](https://api.worldbank.org/v2/country?format=json&per_page=400) 获得 FRA 的 capitalCity 为 Paris。每段均有 1 条来源支持、1 条来源不符、3 条证据不足，另有 1 条观点和 1 条推测。数字冲突只提示复核，不指定 12 或 20 哪个正确。年度指标测试另核查法国 2020 年人口及 GDP 口径。离线时不借用历史在线结果。
- 通过应用单独授权缩小的无声公开测试画面。使用 [NASA 公共领域照片](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.astronaut) 与 [MediaPipe 测试图](https://storage.googleapis.com/mediapipe-assets/male_full_height_hands.jpg) 组成静态双人远景，12/12 帧返回两组姿态，0 帧返回面部点。近景静态裁剪 12/12 帧返回面部点。Playwright 复核了 26 个面部点、姿态线、角度和跳转。T4 实例无可用图形委托，两次实际使用云端 MediaPipe CPU 委托。无本机深度学习推理。
- 声学组测试用受控谐波、谱包络和音量变化，另有明确字幕角色。未在真实多人重叠讲话、不同口音和噪声环境中测量说话人错误率。没有动态眨眼标注集，轨迹、角度和眨眼候选不能用于心理或诚信判断。
- XichuColab 任务结束逐次释放。初始与最终面板均显示 146.00 CU，可见差额 0.00 CU，运行实例 0 台。余额精度和账务延迟可能掩盖小额费用。

## 未通过或尚未覆盖

1. [GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra) 在当前密钥的模型列表可见。一次合成字幕任务报价 0.1732 美元。首次请求未取得可用结果，经授权诊断复测返回 HTTP 429、insufficient_quota、credit_balance_exhausted。没有成功模型输出或可核实的 token 用量，未凭此推断其他账户余额。之后未重试收费接口。保留了本地报告。第三方模式仅做隔离接口契约测试。
2. 未做云端长期稳定性与断电恢复测试。云端配额、实例、外网和模型下载仍会影响可用性。
3. 没有实测数小时高码率真人访谈、跨机器并发、多租户或公开网络部署。证据检索范围限于世界银行部分指标。复杂推理与开放域事实仍需人工查证。

## 复测

按 [安装说明](INSTALL.md) 安装开发依赖并构建前端。[媒体文档](MEDIA.md) 提供公共领域静态图的获取步骤。第一次运行录制时可执行 `.venv\Scripts\python -m playwright install ffmpeg`。

```powershell
$env:VERITY_FACE_STILL='.tools/vl-media/face.png'
$env:VERITY_LONG_TEST='1'
$env:VERITY_HD_TEST='1'
$env:VERITYLENS_LIVE='1'
.venv\Scripts\python -m pytest -q -s --junitxml=output/tests.xml
.venv\Scripts\python -m scripts.e2e --online
.venv\Scripts\python -m scripts.e2e --online --record
.venv\Scripts\python scripts/score_asr.py --online
```

浏览器验收会创建独立临时数据目录。省略 --online 可离线运行，省略 --record 会执行内存检查。上述复测使用已保存的双语转写，不会提交新的收费模型任务或启动 Colab。需要验证真实云端服务时，使用工作台明确授权。容器测试运行 `python scripts/container_check.py http://127.0.0.1:18765`，只删除该脚本自己创建的合成任务。
