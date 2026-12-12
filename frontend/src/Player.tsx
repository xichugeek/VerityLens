import { memo, useCallback, useEffect, useRef, useState } from 'react'
import {
  Captions,
  Clapperboard,
  Expand,
  FileVideo2,
  Focus,
  Minimize,
  Pause,
  Play,
  RotateCcw,
  ScanFace,
  SkipBack,
  SkipForward,
  Square,
  Upload,
  Volume2,
  VolumeX,
} from 'lucide-react'
import {
  clamp,
  indexAt,
  type Job,
  mediaFile,
  pretty,
  type Report,
  type Seek,
  stages,
  statusNames,
  timecode,
  type Action,
} from './api'
import { IconButton, label, useT } from './ui'
import { LandmarkOverlay } from './Landmarks'

export function TaskTools({ job, act }: { job: Job; act: (job: Job, a: Action) => void }) {
  const t = useT()
  return (
    <>
      {['queued', 'running'].includes(job.status) && (
        <IconButton
          label={t('暂停任务', 'Pause analysis')}
          disabled={job.status === 'running' && ['transcribe', 'landmarks', 'model'].includes(job.stage)}
          onClick={() => act(job, 'pause')}
        >
          <Pause />
        </IconButton>
      )}
      {job.status === 'paused' && (
        <IconButton label={t('继续分析', 'Resume analysis')} onClick={() => act(job, 'resume')}>
          <Play />
        </IconButton>
      )}
      {['queued', 'running', 'paused'].includes(job.status) && (
        <IconButton label={t('取消任务', 'Cancel analysis')} onClick={() => act(job, 'cancel')}>
          <Square />
        </IconButton>
      )}
      {['failed', 'canceled'].includes(job.status) && (
        <button className="retry" onClick={() => act(job, 'retry')}>
          <RotateCcw size={14} />
          {job.external_started ? t('仅本机重试', 'Retry locally') : t('重试', 'Retry')}
        </button>
      )}
    </>
  )
}

const Lens = memo(function Lens() {
  return (
    <svg className="lens" viewBox="0 0 520 190" aria-hidden="true" fill="none">
      <defs>
        <linearGradient id="edge">
          <stop stopColor="#0088ff" stopOpacity="0" />
          <stop offset=".34" stopColor="#00b3ff" stopOpacity=".6" />
          <stop offset=".50" stopColor="#a2fcff" />
          <stop offset=".66" stopColor="#00b3ff" stopOpacity=".6" />
          <stop offset="1" stopColor="#0088ff" stopOpacity="0" />
        </linearGradient>
        <linearGradient id="glass" x2="1" y2="1">
          <stop stopColor="#10768d" />
          <stop offset=".3" stopColor="#123146" />
          <stop offset=".6" stopColor="#0a1f33" />
          <stop offset="1" stopColor="#124974" />
        </linearGradient>
        <radialGradient id="glow">
          <stop stopColor="#1ce9ff" stopOpacity=".39" />
          <stop offset=".6" stopColor="#009bdb" stopOpacity=".18" />
          <stop offset="1" stopColor="#007cee" stopOpacity="0" />
        </radialGradient>
      </defs>
      <ellipse cx="260" cy="95" rx="260" ry="38" fill="url(#glow)" />
      <path d="M0 95H520" stroke="url(#edge)" />
      <g transform="translate(260 95)">
        <circle r="92" stroke="#34dffc" opacity=".3" strokeDasharray="1 5.02" />
        <circle r="82" stroke="#34dffc" opacity=".13" />
        <circle
          r="81.5"
          stroke="#42e9ff"
          strokeWidth="1.5"
          strokeDasharray="34 216.04 45 217.04"
          transform="rotate(129)"
        />
        {Array.from({ length: 96 }, (_, i) => (
          <path
            key={i}
            d={'M0 -76v' + (i % 8 ? 4 : 8)}
            transform={'rotate(' + i * 3.75 + ')'}
            stroke={i % 8 ? '#156789' : '#46e4f7'}
            opacity={i % 8 ? 0.58 : 1}
            strokeWidth={i % 8 ? 1 : 1.8}
          />
        ))}
        {[0, 90, 180, 270].map((a) => (
          <path key={a} d="M-3 -89h6l-3 4Z" transform={'rotate(' + a + ')'} fill="#97f5ff" />
        ))}
        <circle r="64" fill="#0a1727" stroke="#185673" />
        <circle r="60.5" fill="url(#glass)" stroke="#53dcf7" strokeOpacity=".46" />
        <circle r="52" fill="#071b2b" stroke="#06101c" strokeWidth="3" />
        <circle r="50" stroke="#287396" />
        {Array.from({ length: 8 }, (_, i) => (
          <path
            d="M0 -50 Q21 -49 35 -35 L33 -13 L18 -30 Z"
            transform={'rotate(' + i * 45 + ')'}
            fill="#265676"
            opacity=".45"
            key={i}
          />
        ))}
        <circle r="47" fill="url(#glow)" />
        <path
          d="M-9 -17a3 3 0 0 0-4 3v28a3 3 0 0 0 4 3L17 2.8a3 3 0 0 0 0 -5.6Z"
          stroke="#70f5ff"
          fill="#1db9dd"
          fillOpacity=".22"
          strokeWidth="2.4"
        />
      </g>
    </svg>
  )
})

type Props = {
  job?: Job
  report?: Report
  at: number
  seek: Seek
  target?: { at: number; align?: boolean }
  onTime: (s: number) => void
  choose: () => void
  act: (job: Job, a: Action) => void
  notify: (s: string) => void
}
export function Player({ job, report, at, seek, target, onTime, choose, act, notify }: Props) {
  const t = useT()
  const shell = useRef<HTMLElement>(null)
  const screen = useRef<HTMLDivElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  const [playing, setPlaying] = useState(false)
  const [muted, mute] = useState(false)
  const [cc, setCC] = useState(true)
  const [detect, setDetect] = useState(true)
  const [fs, setFs] = useState(false)
  const [speed, setSpeed] = useState(1)
  const [ratio, setRatio] = useState(0)
  const [wide, setWide] = useState(false)
  const [length, setLength] = useState(0)
  const media = report?.media
  const fps = media?.fps || 0
  // Seeking to a cue between frames otherwise displays the preceding shot.
  const destination =
    target?.align && fps >= 10
      ? Math.min(media!.duration, (Math.ceil(target.at * fps - 1e-7) + 0.001) / fps)
      : target?.at
  const showVideo = Boolean(job?.has_preview || report)
  const duration = media?.duration || length || job?.duration || 0
  const frames = media?.frames || []
  const frame = frames[indexAt(frames, at, (f) => f.time)]
  const samples = media?.landmarks
  const sample = samples?.[indexAt(samples, at, (f) => f.time)]
  // Avoid lingering geometry on a later shot when sampling sparsely.
  const sampleLifetime = Math.min(0.75, 1.05 / (media?.landmark_fps || 1))
  const cue = report?.cues[indexAt(report.cues, at, (c) => c.start)]
  const audio = media?.audio[indexAt(media.audio, at, (a) => a.time)]
  const toggle = useCallback(() => {
    const el = video.current
    if (!el) return
    if (el.paused)
      el.play().catch((e) => {
        if (e.name !== 'AbortError') notify(t('预览播放失败', 'Preview playback failed'))
      })
    else el.pause()
  }, [notify, t])
  const fullscreen = useCallback(async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen()
      else await shell.current?.requestFullscreen()
    } catch {
      notify(t('无法进入全屏', 'Fullscreen unavailable'))
    }
  }, [notify, t])
  useEffect(() => {
    const resize = () => setFs(document.fullscreenElement === shell.current)
    const key = (e: KeyboardEvent) => {
      if (
        !video.current ||
        (e.target instanceof HTMLElement &&
          e.target.closest('input, select, textarea, dialog, [contenteditable]')) ||
        document.querySelector('dialog[open]') ||
        e.altKey ||
        e.ctrlKey ||
        e.metaKey
      )
        return
      if (e.code === 'Space' && !(e.target instanceof HTMLButtonElement)) {
        e.preventDefault()
        toggle()
      }
      if (e.code === 'ArrowLeft' || e.code === 'ArrowRight') {
        e.preventDefault()
        seek(
          clamp(video.current.currentTime + (e.code === 'ArrowRight' ? 5 : -5), 0, video.current.duration || 0),
        )
      }
      if (e.code === 'KeyF') fullscreen()
    }
    window.addEventListener('keydown', key)
    document.addEventListener('fullscreenchange', resize)
    return () => {
      window.removeEventListener('keydown', key)
      document.removeEventListener('fullscreenchange', resize)
    }
  }, [toggle, fullscreen, seek])
  useEffect(() => {
    const v = video.current
    if (!v || !showVideo || !ratio) return
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect
      setWide(width > height * ratio)
    })
    observer.observe(screen.current!)
    return () => observer.disconnect()
  }, [ratio, showVideo])
  useEffect(() => {
    if (video.current && destination != null && showVideo) video.current.currentTime = destination
  }, [target, destination, showVideo])
  useEffect(() => {
    if (!playing) return
    let handle = 0,
      prev = 0
    const tick = (now: number) => {
      if (video.current && now - prev > 66) {
        prev = now
        onTime(video.current.currentTime)
      }
      handle = requestAnimationFrame(tick)
    }
    handle = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(handle)
  }, [playing, onTime])
  const task = job && job.status !== 'completed'
  return (
    <section className="player" ref={shell}>
      <div className="section-head">
        <Clapperboard size={17} />
        <h2 title={job?.name}>{job?.name || t('视频预览', 'Video monitor')}</h2>
        <div className="spacer" />
        {media && (
          <code>
            {media.width} × {media.height} <span>·</span> {pretty(media.fps, ' FPS', 2)}
          </code>
        )}
        <IconButton
          label={samples?.length ? t('面部和身体标注', 'Face and pose overlay') : t('人物标注', 'Face overlay')}
          aria-pressed={!!media && detect}
          disabled={!media}
          onClick={() => setDetect(!detect)}
        >
          <ScanFace />
        </IconButton>
        <IconButton label={t('导入视频', 'Import video')} onClick={choose}>
          <Upload />
        </IconButton>
      </div>
      {task && (
        <div className={'task ' + job.status} data-testid="task-status">
          <span>
            {job.status === 'running' && stages[job.stage]
              ? label(stages[job.stage], t)
              : label(statusNames[job.status], t)}
          </span>
          <progress value={job.progress} max="100" />
          <code>{Math.round(job.progress)}%</code>
          <TaskTools job={job} act={act} />
        </div>
      )}
      <div ref={screen} className={'screen ' + (!showVideo ? 'no-video' : '')}>
        {!job ? (
          <div className="drop-area">
            <Lens />
            <h1>{t('拖入视频，开始分析', 'Drop a video to analyze')}</h1>
            <p>
              MP4 <i /> MOV <i /> MKV <i /> WebM
            </p>
            <button className="primary" onClick={choose} data-testid="choose-video">
              <Upload size={17} />
              {t('选择视频文件', 'Choose video')}
            </button>
          </div>
        ) : showVideo ? (
          <div
            className="viewport"
            style={{
              aspectRatio: ratio || 'auto',
              width: wide ? 'auto' : '100%',
              height: wide ? '100%' : 'auto',
            }}
            onDoubleClick={fullscreen}
          >
            <video
              data-testid="player"
              playsInline
              muted={muted}
              preload="metadata"
              ref={video}
              src={mediaFile(job.id, 'preview.mp4')}
              onClick={toggle}
              onPlay={() => setPlaying(true)}
              onPause={(e) => {
                onTime(e.currentTarget.currentTime)
                setPlaying(false)
              }}
              onSeeked={(e) => onTime(e.currentTarget.currentTime)}
              onLoadedMetadata={(e) => {
                const v = e.currentTarget
                setRatio(v.videoWidth / v.videoHeight)
                setLength(v.duration)
                if (destination != null || at > 0) v.currentTime = destination ?? at
              }}
              onError={() =>
                notify(t('无法加载预览，请检查视频文件', 'Unable to load the preview. Check media files.'))
              }
            />
            {detect && sample && at - sample.time < sampleLifetime && <LandmarkOverlay frame={sample} />}
            {detect &&
              !samples?.length &&
              frame &&
              at - frame.time < 1 &&
              frame.faces.map((face, i) => (
                <div key={face.id + '-' + i}>
                  <div
                    className="face-box"
                    style={{
                      left: face.box[0] * 100 + '%',
                      top: face.box[1] * 100 + '%',
                      width: face.box[2] * 100 + '%',
                      height: face.box[3] * 100 + '%',
                    }}
                  >
                    <code>
                      #{String(face.id).padStart(2, '0')} {face.roll_deg != null && pretty(face.roll_deg, '°')}
                    </code>
                  </div>
                  {face.points?.map(([x, y], n) => (
                    <i className="point" style={{ left: x * 100 + '%', top: y * 100 + '%' }} key={n} />
                  ))}
                </div>
              ))}
            {cc && cue && at < cue.end && (
              <div className="subtitle" data-testid="onscreen-cue">
                <span>
                  {cue.speaker && (
                    <b>
                      {cue.speaker}
                      {cue.speaker_source === 'acoustic_cluster' ? '?' : ''} ·{' '}
                    </b>
                  )}
                  {cue.text}
                </span>
              </div>
            )}
            {detect && audio && audio.end >= at && (
              <div className="telemetry">
                <code>{pretty(audio.db, ' dB')}</code>
                <code>{pretty(audio.pitch, ' Hz', 0)}</code>
              </div>
            )}
          </div>
        ) : (
          <div className="awaiting">
            {job.status === 'running' ? <Focus size={46} className="spin" /> : <FileVideo2 size={46} />}
            <b>{job.name}</b>
            <p>{job.error || label(statusNames[job.status], t)}</p>
          </div>
        )}
      </div>
      {showVideo && job?.error && <div className="video-error">{job.error}</div>}
      <div className="controls">
        <IconButton
          label={t('后退 5 秒', 'Back 5 seconds')}
          disabled={!showVideo}
          onClick={() => seek(Math.max(at - 5, 0))}
        >
          <SkipBack />
        </IconButton>
        <IconButton
          className="icon play"
          data-testid="play"
          label={playing ? t('暂停', 'Pause') : t('播放', 'Play')}
          disabled={!showVideo}
          onClick={toggle}
        >
          {playing ? <Pause fill="currentColor" /> : <Play fill="currentColor" />}
        </IconButton>
        <IconButton
          label={t('前进 5 秒', 'Forward 5 seconds')}
          disabled={!showVideo}
          onClick={() => seek(Math.min(at + 5, duration))}
        >
          <SkipForward />
        </IconButton>
        <code>
          <strong>{timecode(at, 1)}</strong>
          <span>/</span>
          {timecode(duration, 1)}
        </code>
        <input
          className="scrub"
          type="range"
          aria-label={t('跳转时间', 'Seek')}
          min="0"
          max={duration || 1}
          value={at}
          step="0.01"
          disabled={!showVideo}
          onChange={(e) => seek(+e.target.value, undefined, false)}
          style={{ backgroundSize: (duration ? (100 * at) / duration : 0) + '% 100%' }}
        />
        <IconButton
          label={muted ? t('打开声音', 'Unmute') : t('静音', 'Mute')}
          disabled={!showVideo || media?.has_audio === false}
          onClick={() => mute(!muted)}
        >
          {muted ? <VolumeX /> : <Volume2 />}
        </IconButton>
        <label className="speed">
          {speed}×
          <select
            aria-label={t('倍速', 'Speed')}
            disabled={!showVideo}
            value={speed}
            onChange={(e) => {
              const rate = +e.target.value
              setSpeed(rate)
              if (video.current) video.current.playbackRate = rate
            }}
          >
            {[0.5, 0.75, 1, 1.25, 1.5, 2].map((r) => (
              <option key={r} value={r}>
                {r}×
              </option>
            ))}
          </select>
        </label>
        <IconButton
          label={t('字幕', 'Captions')}
          disabled={!report?.cues.length}
          aria-pressed={!!report?.cues.length && cc}
          onClick={() => setCC(!cc)}
        >
          <Captions />
        </IconButton>
        <IconButton
          label={fs ? t('离开全屏', 'Exit fullscreen') : t('全屏', 'Fullscreen')}
          disabled={!showVideo}
          onClick={fullscreen}
        >
          {fs ? <Minimize /> : <Expand />}
        </IconButton>
      </div>
    </section>
  )
}
