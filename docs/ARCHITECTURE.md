# 系统架构

VerityLens 将媒体观测、陈述、外部证据和生成式备注分开保存。可核查结论只能来自与陈述直接匹配的公开记录。音量、面部动作、基频、说话人候选组不会参与事实判定。

```mermaid
flowchart LR
  UI[React + TypeScript] --> API[FastAPI]
  API --> DB[(SQLite)]
  API --> Storage[本机独立任务目录]
  DB --> Worker[单个后台工作线程]
  Worker --> FF[FFmpeg 与 FFprobe]
  FF --> CV[OpenCV 视觉轨迹]
  FF --> DSP[NumPy 声学测量]
  FF -->|单独授权| Colab[XichuColab T4]
  Colab --> ASR[多语言 Whisper]
  Colab --> Mesh[MediaPipe]
  ASR --> Text[同步字幕]
  Storage --> Text
  Text --> Claims[陈述与矛盾候选]
  Claims -->|联网授权| WB[世界银行数据]
  Text -->|报价确认| Model[模型备注]
  CV --> R[证据报告]
  DSP --> R
  Mesh --> R
  Claims --> R
  WB --> R
  Model --> R
  R --> UI
```

## 数据生命周期

- 上传接口仅接受指定媒体类型，写入随机任务目录并计算原文件 SHA-256。源文件名只用于展示。字幕解析后保存时间段数组。任务出现前先完成文件落盘。
- [队列](../backend/jobs.py) 使用 SQLite 持久化元数据。一个进程、一个工作线程，按创建先后顺序执行，避免多个解码器抢占电脑。正在执行的本地任务暂停时会占用工作线程，取消或恢复后后续任务才会继续。已暂停的未启动任务可被跳过。外部服务调用中不可暂停，取消不能撤回已发送的请求。
- 媒体阶段写入预览、关键图像和 media.json，字幕与来源记录写入 analysis.json。文件以临时文件加原子更名方式提交。工作台先显示本地结果，再显示字幕和证据。服务启动后重新排队被中断的本地阶段。外部请求已经开始的任务会转为失败，避免重复计费。重试仅重用已有文件并做本地分析。字幕修正也不会触发新的推理收费。
- 前端通过短轮询读取轻量任务列表，仅在任务或状态变化时获取完整报告。视频使用 HTTP Range。轨迹按时间二分定位。图表和多轨时间轴使用 SVG 或 Canvas，列表分页，避免长片产生数万个 DOM 节点。报告中的原话保留视频 ID、字幕索引或时间。导出使用 HTML 转义和无联网权限的 Chromium 打印。JSON 提供完整数据。
- 扩展到 PostgreSQL 时可替换 Queue 的数据库访问，使用原生 JSONB 列与带租约的任务领取事务。当前实现依赖 SQLite rowid 和进程内互斥，不支持多副本、分布式队列或多租户。

## AI 适配器

[OpenAI 模型页](https://developers.openai.com/api/docs/models/gpt-6.3-astra) 确认标识 `gpt-6.3-astra`。Responses API 可直接输入音频，视频使用 [video understanding 工具](https://developers.openai.com/api/docs/guides/tools-video-understanding)。本项目只接入文字，避免增强功能隐式传送视频。开发会话不提供运行时凭据。

[模型适配器](../backend/models.py) 对 Astra 使用 Responses 和 [JSON 模式](https://developers.openai.com/api/docs/guides/structured-outputs)，对第三方使用兼容的 Chat Completions。最大输出 4096 token。报价使用 UTF-8 提示字节数加 512 的保守输入估算，并计入最大输出。2026-12-12 核对的 [OpenAI 标准价格](https://developers.openai.com/api/docs/pricing) 为每百万输入 8 美元和输出 40 美元。估算不含税、汇率、独立工具或服务商附加费，不能替代账单。模型输入限 120,000 估算单位。报价在 30 分钟内有效，仅可使用一次，绑定服务、模型、价格与字幕内容。确认后只发送字幕文字和固定提示，响应中的时间引用必须能回链到现有字幕，备注仍可能出错。

## 信任边界

本地服务限制 Host 和跨站浏览器访问，不提供账户权限隔离。不要共享可写数据目录、暴露端口或运行不受信的 MCP 配置。OpenAPI 位于 `/openapi.json`。默认离线处理不请求外部数据。查证服务固定为世界银行，忽略字幕中任意网址，不跟随重定向。可选模型端点只接受管理员配置的 HTTPS 地址。应用不向前端返回认证密钥。报告可能含个人信息，应按原素材同等保护。

参见 [媒体](MEDIA.md)、[语义](SEMANTICS.md)、[关键点](LANDMARKS.md) 与 [运行参数](INSTALL.md)。
