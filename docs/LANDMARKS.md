# 可选云端视觉关键点 · MediaPipe Landmarks

开启视觉关键点分析后，会把视频画面发送至 Google Colab。上传的是按时间均匀抽样、缩小、去声的 MP4。**其中仍可能包含人脸、屏幕内容、文字或其他敏感信息。** 仅在拥有相应权限时启用。语音转写另行选择。只启用本地分析时，系统不会下载或加载 MediaPipe。

## 运行路径

1. [本机桥接程序](../backend/cloud.py) 通过 FFmpeg 提取唯一视频流，移除音频、字幕与源文件元数据。画面长边最多 640 像素，最多 1200 帧。采样率取视频帧率、每秒 10 帧、1200 除以视频秒数三者中的最小值。因此，2 分钟、10 分钟和 1 小时的常规视频分别最多保留每秒 10 帧、2 帧和每 3 秒 1 帧。
2. 后端通过 XichuColab MCP 在 Google Colab GPU 实例运行 [独立脚本](../scripts/colab_landmarks.py)。它要求存在 `COLAB_RELEASE_TAG`、`/content` 目录与 `nvidia-smi` 可见的 GPU。脚本校验输入 `/content/vision.mp4` 的流数、分辨率和帧数，并安装 [MediaPipe 1.3.0](https://pypi.org/project/mediapipe/1.3.0/)，该版本列有 Python 3.13 支持和 Linux x86-64 的 Python 3 wheel。
3. 脚本在实例内的独立进程中首先请求 [GPU 委托](https://developers.google.com/edge/api/mediapipe/python/mp/tasks/BaseOptions)。如果无图形界面的实例不支持 EGL 或首帧初始化失败，重试仍在同一台 Colab 实例内使用 MediaPipe 原生 CPU 委托。执行日志输出实际选择的委托名称。实例分配到 T4 不代表所有算子均在 GPU 上执行。没有本机推理路径。
4. [Face Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker?tab=Python) 和 [Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker?tab=Python) 均采用视频模式，每帧各自最多返回 4 组检测。脚本使用恒定采样率计算相对时间，按递增毫秒时间戳处理画面。视频解码不完整、模型文件校验不通过或处理失败时，不写入部分结果。
5. 脚本输出 `/content/landmarks.json`。后端取回文件，执行停机和余额复核，然后[校验并合并关键点](../backend/landmarks.py)。临时上传副本会从本机任务目录清理。原视频、预览和检测结果仍存储在本机任务目录。

## 输出字段

顶层为逐帧数组，每项含时间 `time`（秒）、人脸数组 `faces` 和姿态数组 `poses`。未检出时保留空数组。关键点坐标采用图像左上角原点，向右和向下为正，按图像宽高分别归一化至 0 至 1。

人脸的 `box` 顺序为左边、上边、宽度、高度。每张脸返回 26 个二维显示点。下表左列是返回数组的位置，右列是 MediaPipe 面部网格中的原始索引，均从 0 开始。

| 显示点位置 | 区域 | 面部网格索引 |
| --- | --- | --- |
| 0–5 | 右眼轮廓 | 33, 160, 158, 133, 153, 144 |
| 6–11 | 左眼轮廓 | 362, 385, 387, 263, 373, 380 |
| 12–15 | 嘴角及内唇 | 61, 13, 291, 14 |
| 16–17 | 鼻尖和鼻梁 | 1, 168 |
| 18–23 | 眉部 | 70, 105, 107, 336, 334, 300 |
| 24–25 | 额头和下颌 | 10, 152 |

- `roll_deg` 是图像中两眼外角连线的倾角。像素坐标系中顺时针为正。
- `yaw_deg` 和 `pitch_deg` 来自标准人脸至观测人脸的变换矩阵。先用奇异值分解去除缩放，再按 Z、Y、X 顺序取旋转角中的 Y、X 分量。结果为模型估算角度，未经实际相机内参标定。
- `eye_ratio` 先在每眼计算两条眼睑间距的平均值除以眼角宽度，再取双眼均值。`mouth_ratio` 为上下内唇间距除以嘴角间距。所有距离按原图像素宽高恢复后计算，保留比值原量纲。无可用矩阵、出现非有限值或基准间距不足一个像素时，跳过该人脸。
- 姿态的 `points` 保留 [官方 33 点顺序](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker)。每点依次是横坐标、纵坐标、可见度。画面外的外推坐标截到边缘，可见度置零。姿态数组和人脸数组独立，数组序号不能代表同一个人。

## 可复核性与局限

已固定 Google 发布的 float16 第 1 版模型包。下表为从 Google 存储读取的原始文件 SHA-256，代码在云端加载前逐份校验。仓库不包含模型权重。

| 模型下载 | SHA-256 |
| --- | --- |
| [Face Landmarker](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task) | `64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff` |
| [Pose Landmarker Lite](https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/pose_landmarker_lite.task) | `59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a` |

模型根据画面估计位置。遮挡、分辨率、侧脸、镜头切换和多人交错都会影响结果。长视频会降低采样率，可能漏掉眨眼等短时动作。每次检测的轨迹编号仅用于局部连续显示，不进行身份识别。关键点、动作和语音特征均不用于推断心理状态、意图或真假概率。联网核查独立使用陈述文本及外部数据。
