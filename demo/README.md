# 双语验收素材

[操作录屏](walkthrough.mp4) 是 Playwright 驱动桌面版 Chrome 生成的无声实录。内容包括导入、字幕定位、核查、报告、跨视频对照与演示模式。它是软件验收素材，未制作正式节目。

| 语言 | 视频 | 对照字幕 | Colab 返回的原始转写 |
| --- | --- | --- | --- |
| 中文 | [zh.mp4](zh.mp4) | [zh.srt](zh.srt) | [zh.asr.json](zh.asr.json) |
| English | [en.mp4](en.mp4) | [en.srt](en.srt) | [en.asr.json](en.asr.json) |

每组有 7 句合成台词。巴黎和里昂用于外部来源对照，团队人数分别说 12 和 20，另有一条项目获奖陈述、一条主观看法和一条天气推测。字幕记录预定时间，实际转写保留原始识别结果。样片故意包含冲突与不实陈述，不能当作新闻材料。请使用两份独立任务比较手工时间轴和自动转写的差异。

[分析界面](workspace.png) · [报告页面](report.png) · [逐句验收数据](../docs/asr-results.json)

语音由 [Colab 测试程序](../scripts/colab_fixtures.py) 调用 gTTS 合成，随后在同一台 T4 上识别。开发时将云端返回的 samples.zip 解压到 output/fixtures，再执行 `python -m scripts.make_demo`，用 FFmpeg 和本地浏览器生成插图卡与视频。复测无需重新合成，可以直接使用这里的文件。带声音的样片仅限本次私有验收，公开前需审查授权或替换成自有录音。
