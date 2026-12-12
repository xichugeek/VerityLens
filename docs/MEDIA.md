# 本地媒体分析与实测 / Local media analysis

本地流程调用 FFmpeg、OpenCV 的传统级联检测与光流、NumPy 信号处理。它不会联网、调用本机深度学习或运行语音识别模型。输入的字幕或获授权的云端转写进入另一个分析阶段。画面与声音的变化只帮助定位原片，不能说明人物心理、意图或陈述真伪。

## 输入和时间轴

1. 服务将上传文件写入任务独立目录中的固定文件名 `source`，原文件名只用于展示。媒体引擎使用参数数组运行子进程。FFprobe 和 FFmpeg 限定本地 `file` 协议与 MOV/MP4、Matroska/WebM 解复用器。拒绝播放列表、缺少可解码视频轨或缺少有效时长的输入。安全边界还包括最大边长 8,192、最多 8,192 × 4,320 像素和默认时长上限 86,400 秒。可通过 `VERITY_MAX_DURATION_S` 调整时长限制。
2. 选择首条非封面视频轨和首条音轨。保留各轨相对起点，推迟开始的视频用黑帧补齐，推迟开始的音轨以静音补齐。预览最大长边 1,920、短边 1,080 像素，保留纵横比，处理旋转标记。符合条件的 H.264 及 AAC-LC 流直接封装，其余转码，完成后原子替换 `preview.mp4`。报告中的 `source` 保留原始尺寸、编码和时间偏移。顶层尺寸和时长描述播放器里的预览。
3. 所有时间均为相对预览起点的秒数。每隔约 30 秒或遇到明显切换时分段，时长超过两小时后增加常规切段间距。关键图像为对应采样时刻的 JPEG，例如 `key-00001.jpg`。读取文件的 HTTP 路由只提供预览和关键图像。JPEG 不等同于编码流中的 I 帧。
4. 任务回调检查暂停与取消。回调长时间阻塞时，守护线程挂起本任务的 FFmpeg 子进程，恢复后继续。回调抛出取消异常时终止并回收子进程。等待输出超过两分钟且没有进度时中断。服务器可以在媒体结果完整写入后复用结果，未完成媒体分析的任务重试时重新解析。

FFmpeg 的时间戳与解复用参数参见 [FFmpeg CLI](https://ffmpeg.org/ffmpeg.html)、[协议白名单](https://ffmpeg.org/ffmpeg-protocols.html) 和 [滤镜文档](https://ffmpeg.org/ffmpeg-filters.html)。Windows 启动脚本优先检查用户显式提供的 `FFMPEG_BIN`、`FFPROBE_BIN`，再检查项目内的 `.tools/ffmpeg/bin` 和系统 PATH。缺失时使用 Gyan 的 [9.1 essentials 归档](https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip)，校验 [SHA-256](https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip.sha256) 后提取所需可执行文件及许可证。

## 指标解释与边界

| 字段 | 获取方法 | 阅读提示 |
| --- | --- | --- |
| `quality.sharpness` 和 `brightness` | 最大边长 544 像素的预览样本，分别取灰度拉普拉斯方差的中位数和平均亮度 | 受场景纹理、缩放和压缩影响，不能直接比较不同素材的真实分辨率 |
| `quality.visual_fps` | 取视频平均帧率、12 fps 与 9,000 除以时长三者的最小值 | 长片会漏掉短时动作。跳转后以原片为准 |
| `segments` 和 `events` | 颜色直方图距离与灰度变化提示切换。像素灰度差超过 24 计入区域变化率 | 闪光、转场和摄像机移动都可能触发事件 |
| `frames[].faces` | Haar 正脸和双眼检测，Shi–Tomasi 角点与双向 Lucas–Kanade 光流跟踪，按矩形交并比匹配短时轨迹。框以归一化左上角与宽高表示，点坐标相对整幅图像 | 单次检测最多取八张较大的正脸。角点没有固定解剖学含义。遮挡、侧脸、快速切换会造成丢失或换号。轨迹编号只在片段内有意义 |
| `roll_deg` 和区域运动 | 双眼连线相对水平线的角度。下半脸和脸部下方区域分别计算变化率 | 仅估计二维倾斜。衣物、背景和字幕也会影响区域变化，不能确认某一具体肢体动作 |
| `blink_candidates` | 采样率至少 8 fps 且定位到双眼时，两眼水平梯度同时降至动态基线的 62% 以下，在约 70–420 ms 内恢复至 84% 以上，记一次候选 | 无可观测区间时为 null。累计双眼可见时长达到 10 人秒后才计算每分钟候选数。双眼纹理变化无法确认真实闭眼，眼镜与光照会干扰 |
| `waveform`、`rms_db`、`peak_db`、`clipping_pct` | 原文件音轨同步转为 16 kHz 单声道 PCM，以 50 ms 为基本窗口。波形按绝对峰值归一化，电平单位 dBFS，数值下限 −120。统计绝对样值达到满幅 99.9% 的比例 | 混音与重采样可能改变峰值，不能据此证明原始录制发生削波 |
| `audio[].pitch` 和 `pauses` | 归一化自相关估计约 65–450 Hz 的周期峰，无稳定值时为 null。电平第 90 百分位减 28 dB 后限制在 −55 至 −34 dBFS，低于阈值至少 350 ms 标为低音量区间 | 音乐、背景声、轨道起点填充也可触发。音量低不等同于语言停顿 |
| `acoustic_groups` 和 `speaker_source` | 仅当基频与频谱包络的分组相互支持、且与字幕重叠充分时才标记 `acoustic_cluster`。保留已有字幕说话人标签 | A/B 表示本条视频中的声学候选组。单人改变音色和音高也可能被拆分，声音相近的人可能合并 |

OpenCV 的算法说明见[级联检测](https://docs.opencv.org/4.x/db/d28/tutorial_cascade_classifier.html)、[Shi–Tomasi 角点](https://docs.opencv.org/4.x/d4/d8c/tutorial_py_shi_tomasi.html)和[光流](https://docs.opencv.org/4.x/d4/dee/tutorial_optical_flow.html)。本地使用附带级联文件的 OpenCV 4.x。

## 声学候选组的接受与弃判

音轨分析只使用 NumPy 数值运算。下面的阈值用于筛选可供回听的区间，未以真实说话人语料校准。系统不保存声纹模板，也不跨文件追踪身份。

1. 对检测到周期性的 50 ms 窗使用 Hann 窗、1,024 点频谱和 26 个覆盖 160–5,600 Hz 的 Mel 三角滤波器。先检查频带宽度，排除单频波。对频谱沿频率方向作约 160 Hz 标准差的高斯平滑，以降低谐波间距的影响。取对数能量的正交 DCT-II 第 1–8 阶系数，省略反映整体电平的第 0 阶。方法背景见 [MFCC 文档](https://librosa.org/doc/main/api/generated/librosa.feature.mfcc.html)。中间系数只在当前分析进程内保留。
2. 聚合到音频时间轴的观测区间，每个区间需至少两个满足频带条件的周期窗，电平至少 −48 dBFS。区间长度超过 0.75 秒或合格区间不足 16 个时弃判。先用基频的对数值迭代求出高低两组的中位数。中位数间隔至少 2.5 个半音，每组至少 6 个区间、占比至少 15%，另检查分位数间的间隔及组内离散程度。
3. 每组按时间顺序每两个区间交替划入两份。每次用其中一份计算两组的频谱包络中位向量，用另一份验证，再交换两份。两组向量之差的范数除以 √26 需至少为 0.9。验证区间到本组向量的距离需小于到另一组距离的 80%，每组每轮至少 70% 的区间须达标。相邻区间仍可能相关，这种内部一致性检查不代表样本外准确率。
4. 保留通过验证的区间，合并同组且间隔不超过 0.30 秒的相邻观测。每段至少一秒、至少三个观测，整条记录至少有两次组间切换。候选段与一条字幕重叠的总时长达到字幕时长的 40%，且单组占重叠时长至少 85%，才给未标注的字幕补充候选标签。

JSON 的 `media.acoustic_grouping.status` 解释是否输出候选组。结果为 `candidate_groups` 时可回听 `acoustic_groups` 中的时间段。其他结果包括无声轨、采样过疏、周期性观测不足、音高不易区分、包络差异小、包络分组不稳定或轮次不足。没有标签不能说明只有一个说话人。多人重叠、背景音乐、剪辑、麦克风或房间变化都会干扰结果。仅支持两组候选，不能推断视频里真实的说话人数。

## 实测与复现

2026-12-12 在 Windows、Python 3.12.10、OpenCV 4.14.0、NumPy 2.5.5、FFmpeg 9.1 环境运行 `tests/test_media.py`，启用下述三个可选测试后，共 11 项通过，用时 27.04 秒。测试包含 1 秒音频偏移的 MKV、1 秒视频偏移的 VP9 WebM、单帧无音频 MOV 与 MP4、无效输入、FFmpeg 挂起与取消、声学分组、双脸静态测试和两个时长测试。

声学正例为三段各 3 秒的谐波叠加信号，基频分别为 150、180、150 Hz，两个共振包络不同，三段增益比为 1、0.5、0.2。实测候选组为 A、B、A，分界在 3 秒与 6 秒。预先标注的字幕保持原标签，跨组的混合字幕未补标签。纯音、单独调节音量、只改变包络、只改变基频、只有一次交替和基频与音色变化不一致的对照都未产生候选组。该测试未使用真人语音，不能据此给出真实访谈的分离准确率。

| 合成测试输入 | 媒体分析与校验耗时 | Python / 含子进程峰值 RSS | 采样帧 | 分段 | 实测 / 预设低音量区间 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 小时，320×180，2 fps，静态 H.264，16 kHz AAC，每分钟有 2 秒 220 Hz 正弦音 | 9.34 秒 | 169.83 / 205.77 MiB | 7,200 | 120 | 60 / 60 |
| 2 分钟，1280×720，24 fps，动态 testsrc2 H.264，48 kHz AAC，每 10 秒有 8 秒 186 Hz 正弦音 | 7.91 秒 | 171.62 / 218.02 MiB | 1,440 | 4 | 12 / 12 |

计时包含预览、媒体分析、关键图像校验、预览探测和 JSON 序列化。RSS 每 50 ms 采样，包含 pytest 基础进程。计时排除素材生成、云端语音识别、语义分析、联网核查、报告排版和浏览器渲染。以上是单次合成素材运行结果，两条样片的视频轨都可直接封装。复杂访谈、频繁出现人脸的素材和需要重新编码的高清源文件可能耗时更多。未在有人工标注的真人眨眼数据集上测量识别准确率。

默认运行 `./.venv/Scripts/python.exe -m pytest -q tests/test_media.py` 不访问网络。完整复现时，在已安装 pytest 的项目环境中用 PowerShell 执行以下命令。下载的文件是 [scikit-image 文档介绍的 NASA 公共领域静态照片](https://scikit-image.org/docs/stable/api/skimage.data.html#skimage.data.astronaut)。测试并排放置两份静态裁剪，检查六次采样的轨迹编号与特征点，不验证身份区分能力。

```powershell
New-Item -ItemType Directory -Path .tools/vl-media -Force | Out-Null
$env:VERITY_FACE_STILL = '.tools/vl-media/face.png'
Invoke-WebRequest -UseBasicParsing -Uri 'https://raw.githubusercontent.com/scikit-image/scikit-image/v0.25.2/skimage/data/astronaut.png' -OutFile $env:VERITY_FACE_STILL
if ((Get-FileHash -LiteralPath $env:VERITY_FACE_STILL).Hash -ne '88431CD9653CCD539741B555FB0A46B61558B301D4110412B5BC28B5E3EA6CB5') { throw 'Unexpected image hash' }
$env:VERITY_LONG_TEST = '1'
$env:VERITY_HD_TEST = '1'
./.venv/Scripts/python.exe -m pytest -q -s tests/test_media.py
```

## Interpretation in English

Media processing stays local. Default analysis uses FFmpeg, classical OpenCV detection and optical flow, and signal processing. Neural transcription needs separate authorization. Time values use seconds relative to the preview. Coordinates are fractions of the displayed frame. Seek to the source to inspect any candidate event.

The two performance rows measure a one-hour low-frame-rate static fixture and a two-minute moving 720p test pattern. Both used H.264 streams that could be remuxed. The timer includes preview creation, feature extraction and output checks. Memory samples include pytest and its children at 50 ms intervals. These measurements exclude fixture creation and every later cloud, semantic, reporting and UI step. Real interviews and transcoding can be slower.

Eye-line tilt is two-dimensional. Face points are image corners and optional eye centers. Region changes can include camera motion or background. Blink counts are unvalidated candidates and need visible eyes at 8 fps or higher.

Audio grouping compares pitch bands against low-order mel cepstral coefficients computed from smoothed spectral envelopes. It checks held-out windows and requires two sustained group changes before tagging eligible cues. Existing labels are preserved. The controlled test recovered three alternating harmonic blocks and abstained on several ambiguous controls. This does not measure diarization accuracy on real speech. Music, recording changes, overlap and speaking style can split a single voice or merge different speakers. The two candidate groups do not establish speaker identity or count. Missing measurements remain unavailable. None of these observations measures credibility, intent, emotion or deception.
