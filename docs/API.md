# 本机 HTTP API · v0.1

默认地址为 [http://127.0.0.1:8765](http://127.0.0.1:8765)。运行后可读取 [OpenAPI 定义](http://127.0.0.1:8765/openapi.json)。除媒体和导出文件外，响应为 UTF-8 JSON。所有起止时间使用相对预览开始位置的秒数。此服务面向单一受信本机用户，没有远程身份认证。使用同源界面或本机命令行，勿将其暴露到网络。

| 方法与路径 | 用途 |
| --- | --- |
| GET /api/health | status 和 version |
| GET /api/config | 模式、可用性、计费服务主机、Colab 配置状态、文件上限。配置存在不保证账单有效 |
| GET /api/transcription | 转写、关键点与隐私说明 |
| POST /api/quote | multipart 的 mode、subtitles。返回 token、usd_max、host、model。此步在本机完成 |
| POST /api/jobs | 创建任务，成功为 HTTP 201。参数见下表 |
| GET /api/jobs | 最新任务优先。按 project 在浏览器侧分组 |
| GET /api/jobs/{id} | 任务状态、阶段、进度、错误、时间、输入摘要、授权选项和可选 cloud_note |
| POST /api/jobs/{id}/pause 或 resume | 暂停、恢复本地队列或活动任务 |
| POST /api/jobs/{id}/cancel 或 retry | 取消当前任务、重试已失败或取消的任务。重试不重新调用收费服务 |
| POST /api/jobs/{id}/subtitles | multipart 的 subtitles。终态任务覆盖当前字幕，保留原视频，重新进行本地语义分析和已有授权范围内的来源核查 |
| GET /api/jobs/{id}/report | 预览完成后可读取，进行中的报告可能不完整。最终使用 completed 状态 |
| GET /api/jobs/{id}/files/{filename} | preview.mp4 或报告列出的 key-00001.jpg 等关键图像。支持 Range。无法读取源文件、数据库或其他任意路径 |
| GET /api/jobs/{id}/export/{kind} | kind 为 html、pdf、json。可选 ?lang=en。JSON 保留原始双语字段 |
| POST /api/compare | JSON 请求对象包含 ids 数组，2 至 12 个已完成的不同任务。返回 conflicts，每端含 video_id 与 video_name |
| DELETE /api/jobs/{id} | 永久删除本机任务目录及索引，任务须已停止 |

## 创建任务

使用 multipart/form-data。布尔值为 true 或 false。程序调用者必须在用户明确同意数据去向与费用后才传入相应授权项。

| 参数 | 默认值 | 含义 |
| --- | --- | --- |
| file | 必填 | MP4、MOV、MKV 或 WebM，本机默认上限 8192 MiB |
| subtitles | 空 | SRT、WebVTT 或有时间信息的 JSON，最大 12 MiB。没有时仍分析媒体 |
| project | 默认项目 | 项目显示名，最多 100 字符 |
| online | false | 允许向世界银行获取公开数据 |
| transcribe | false | 允许上传音频到 Colab，不能同时提供字幕 |
| landmarks | false | 独立授权上传缩小的无声视频到 Colab |
| mode | local | local、astra 或 custom。两个 Colab 开关只允许在 local 工作流中显式选择 |
| confirm_cost | 空 | 付费模式必须携带同一模式和字幕的一次性报价 token |

```powershell
$base = 'http://127.0.0.1:8765/api'
$job = curl.exe -fsS "$base/jobs" -F "file=@demo/zh.mp4" -F "subtitles=@demo/zh.srt" | ConvertFrom-Json
do {
  Start-Sleep -Seconds 1
  $state = Invoke-RestMethod "$base/jobs/$($job.id)"
} while ($state.status -in 'queued','running')
if ($state.status -eq 'completed') {
  Invoke-RestMethod "$base/jobs/$($job.id)/report" | Select-Object coverage, language_quality
} else {
  $state | Select-Object status, error, cloud_note
}
```

## 返回字段

- 任务包含 id、name、project、created_at、sha256、status、stage、progress、has_preview、has_subtitles、error、duration、mode 等。状态依次可能是 queued、running、paused、canceled、failed 和 completed。进度为阶段估计百分比，不能视为剩余秒数。
- 报告在任务之上追加 media、cues、coverage、claims、conflicts、checks、repetitions、language_quality 和可选 enhancement。media 含流信息、quality、segments、waveform、audio、pauses、frames、tracks、events 与可选 landmarks。原始响应可由 JSON 导出下载。
- 陈述类型为 fact、opinion、speculation、insufficient。每组冲突保留 first、second、reason、reason_en。外部判定为 supported、contradicted 或 insufficient。来源包含 URL、标题、原始记录摘录、抓取时间与整份响应的 SHA-256。模型备注仅含允许的引文位置、摘要和用量。
- 错误响应包含 detail。403 表示跨站访问被拒绝，404 为缺失任务或文件，409 为状态冲突，411 需要 Content-Length，413 超限，415 格式不支持，422 为参数、字幕或报价错误。排队后出现的错误在任务 error 中返回。
