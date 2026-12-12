import { useEffect, useRef, useState, type PointerEvent } from 'react'
import { clamp, indexAt, pretty, timecode, type Report, type Seek } from './api'
import { useT } from './ui'

export function SignalChart({ media, seek }: { media: Report['media']; seek: Seek }) {
  const t = useT()
  const canvas = useRef<HTMLCanvasElement>(null)
  const [at, setAt] = useState<number>()
  const { audio, duration } = media
  useEffect(() => {
    const el = canvas.current!
    const maxPitch = audio.reduce((max, s) => Math.max(max, s.pitch || 0), 0)
    const ceiling = Math.max(100, Math.ceil(maxPitch / 100) * 100)
    function draw() {
      const ctx = el.getContext('2d')
      if (!ctx) return
      const scale = Math.min(3, window.devicePixelRatio || 1)
      const { width, height } = el.getBoundingClientRect()
      if (!width || !height) return
      el.width = Math.round(scale * width)
      el.height = Math.round(scale * height)
      ctx.scale(scale, scale)
      const ticks = width < 450 ? 2 : width < 650 ? 4 : 6
      const baseline = height - 26
      const top = 23
      const middle = (baseline + top) / 2
      const lane = middle - top - 10
      const x = (time: number) => (width * time) / duration
      ctx.font = '10px "JetBrains Mono Variable", monospace'
      for (let i = 0; i <= ticks; i++) {
        const col = (width * i) / ticks
        ctx.fillStyle = '#25374c'
        ctx.fillRect(col, top, 1, baseline - top)
        ctx.fillStyle = '#899eb6'
        ctx.textAlign = i === 0 ? 'left' : i === ticks ? 'right' : 'center'
        ctx.fillText(timecode((duration * i) / ticks, duration < 10 ? 1 : 0), col, height - 6)
      }
      ctx.textAlign = 'left'
      ctx.fillStyle = '#69dcec'
      ctx.fillText('0 dBFS', 0, 13)
      ctx.fillStyle = '#ac9dfc'
      ctx.fillText(ceiling + ' Hz', 0, middle + 5)
      for (const y of [top, top + lane / 2, top + lane, baseline - lane, baseline - lane / 2, baseline]) {
        ctx.fillStyle = '#1e3249'
        ctx.fillRect(0, y, width, 1)
      }
      // Keep each measured interval. Unvoiced intervals leave a gap instead of
      // connecting the preceding and following pitches with an invented value.
      for (const s of audio) {
        const left = x(s.time)
        const w = Math.max(1, x(s.end) - left)
        const level = clamp(1 + s.db / 120, 0, 1) * lane
        ctx.fillStyle = '#248caa60'
        ctx.fillRect(left, top + lane - level, w, level)
        ctx.fillStyle = '#4ddbec'
        ctx.fillRect(left, top + lane - level, w, 1.5)
        if (s.pitch != null) {
          ctx.fillStyle = '#b5a4ff'
          ctx.fillRect(left, baseline - (s.pitch / ceiling) * lane, w, 2.5)
        }
      }
    }
    const observer = new ResizeObserver(draw)
    observer.observe(el)
    draw()
    return () => observer.disconnect()
  }, [audio, duration])
  const focus = audio[indexAt(audio, at || 0, (s) => s.time)]
  const sample = focus && focus.end >= (at || 0) ? focus : undefined
  function position(e: PointerEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect()
    return clamp((e.clientX - rect.left) / rect.width, 0, 1) * duration
  }
  return (
    <div className="signal">
      <div className="signal-key">
        <span>
          {t('音量', 'RMS level')} <code>{pretty(sample?.db, ' dBFS')}</code>
        </span>
        <span>
          {t('基频', 'Pitch')} <code>{pretty(sample?.pitch, ' Hz')}</code>
        </span>
        <code>{timecode(at || 0, 2)}</code>
      </div>
      <div
        role="slider"
        className="plot"
        tabIndex={0}
        aria-valuemin={0}
        aria-valuemax={duration}
        aria-valuenow={at || 0}
        aria-label={t(
          '移动查看测量值，按回车定位视频',
          'Move to inspect measurements. Press Enter to open the video.',
        )}
        onPointerMove={(e) => setAt(position(e))}
        onPointerDown={(e) => seek(position(e), undefined, false)}
        onKeyDown={(e) => {
          if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
            e.preventDefault()
            const i = indexAt(audio, at || 0, (s) => s.time)
            setAt(audio[clamp(i + (e.key === 'ArrowLeft' ? -1 : 1), 0, audio.length - 1)].time)
          }
          if (e.key === 'Enter') seek(at || 0, undefined, false)
        }}
      >
        <canvas ref={canvas} data-testid="signal-chart" />
        <i style={{ left: (100 * (at || 0)) / duration + '%' }} />
      </div>
      <small>
        {t(
          '音量范围 −120 至 0 dBFS。基频空白表示无可用估计。点击任意时刻回看原片。',
          'RMS scale −120 to 0 dBFS. Gaps indicate no pitch estimate. Select a time to open the source.',
        )}
      </small>
    </div>
  )
}
