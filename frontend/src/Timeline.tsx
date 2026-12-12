import { memo, useEffect, useRef, useState, type PointerEvent } from 'react'
import {
  AudioLines,
  ChevronsLeftRight,
  GitCompareArrows,
  ListVideo,
  MessageSquareQuote,
  Minus,
  Plus,
  ScanFace,
} from 'lucide-react'
import { clamp, timecode, type Report, type Seek } from './api'
import { IconButton, useT } from './ui'

const Tracks = memo(function Tracks({ r, start, span }: { r?: Report; start: number; span: number }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    const el = canvas.current!
    function draw() {
      const ctx = el.getContext('2d')
      if (!ctx) return
      const scale = Math.min(window.devicePixelRatio || 1, 3)
      const { width: w, height: h } = el.getBoundingClientRect()
      if (!w || !h) return
      el.width = Math.round(w * scale)
      el.height = Math.round(h * scale)
      ctx.scale(scale, scale)
      const unit = (h - 25) / 4.5
      const y = [25, 25 + unit * 1.5, 25 + unit * 2.5, 25 + unit * 3.5, h]
      for (let i = 0; i < y.length - 1; i++) {
        ctx.fillStyle = i % 2 ? '#0c1521' : '#0a121e'
        ctx.fillRect(0, y[i], w, y[i + 1] - y[i])
        ctx.fillStyle = '#1b2839'
        ctx.fillRect(0, y[i], w, 1)
        if (!r) {
          ctx.fillStyle = ['#164357', '#252b48', '#153038', '#362a28'][i]
          ctx.fillRect(0, Math.floor((y[i + 1] + y[i]) / 2), w, 1)
        }
      }
      const duration = span || 60
      const x = (s: number) => Math.floor(((s - start) * w) / duration)
      const step =
        [0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 20, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400].find(
          (n) => n >= duration / (w / 88),
        ) || Math.ceil((96 / w) * duration)
      ctx.font = '10px "JetBrains Mono Variable", monospace'
      const first = Math.floor(start / step) * step
      for (let n = 0; n <= Math.ceil(duration / step) * 5 + 5; n++) {
        const at = first + (n * step) / 5
        const a = x(at)
        if (n % 5) {
          ctx.fillStyle = '#344254'
          ctx.fillRect(a, 20, 1, 5)
          continue
        }
        ctx.fillStyle = '#20314888'
        ctx.fillRect(a, 18, 1, h - 18)
        ctx.fillStyle = '#475973'
        ctx.fillRect(a, 16, 1, 9)
        ctx.fillStyle = r ? '#9aacbf' : '#586c82'
        if (a < w - 45) ctx.fillText(timecode(at, step < 1 ? 1 : 0), a + 5, 14)
      }
      if (!r) return
      const wave = r.media.waveform
      const amp = y[1] - y[0] - 8
      const mid = y[0] + (y[1] - y[0]) / 2
      const gradient = ctx.createLinearGradient(0, y[0], 0, y[1])
      gradient.addColorStop(0, '#2b8ef9')
      gradient.addColorStop(0.5, '#62ece7')
      gradient.addColorStop(1, '#327def')
      ctx.fillStyle = gradient
      const sampleScale = wave.length / r.media.duration
      if (r.media.has_audio && wave.length)
        for (let a = 0; a < w; a += 2) {
          const left = Math.floor((start + (a / w) * duration) * sampleScale)
          const right = Math.min(wave.length, Math.ceil((start + ((a + 2) / w) * duration) * sampleScale))
          let peak = 0
          for (let i = left; i < right; i++) peak = Math.max(peak, wave[i])
          const height = Math.max(1, peak * amp)
          ctx.fillRect(a, mid - height / 2, 1.5, height)
        }
      const clip = (t: number, end: number | undefined, row: number, color: string) => {
        if ((end ?? t) < start || t > start + span) return
        const width = Math.max(2, x(end ?? t) - x(t) - 1)
        ctx.fillStyle = color + '4D'
        ctx.fillRect(x(t), y[row] + 5, width, unit - 9)
        ctx.fillStyle = color
        ctx.fillRect(x(t), y[row] + 5, 2, unit - 9)
      }
      for (const c of r.claims) clip(c.start, c.end, 1, '#a395ff')
      for (const e of r.media.events) if (e.type !== 'pause') clip(e.time, e.end, 2, '#34deb6')
      for (const e of r.conflicts) {
        clip(e.first.start, e.first.end, 3, '#f6ad5e')
        clip(e.second.start, e.second.end, 3, '#f6ad5e')
      }
    }
    const observer = new ResizeObserver(draw)
    observer.observe(el)
    draw()
    return () => observer.disconnect()
  }, [r, start, span])
  return <canvas ref={canvas} />
})

export function Timeline({ report: r, at, seek }: { report?: Report; at: number; seek: Seek }) {
  const t = useT()
  const [zoom, setZoom] = useState(1)
  const [hover, setHover] = useState<number>()
  const duration = r?.media.duration || 0
  const span = duration / zoom
  const start = span ? Math.min(duration - span, Math.floor(at / span) * span) : 0
  const x = span ? clamp((at - start) / span, 0, 1) : 0
  function position(e: PointerEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect()
    return clamp((e.clientX - rect.left) / rect.width, 0, 1)
  }
  function locate(e: PointerEvent<HTMLDivElement>, snap = false) {
    if (!r) return
    const ratio = position(e)
    const time = start + span * ratio
    if (snap) {
      const rect = e.currentTarget.getBoundingClientRect()
      const y = ((e.clientY - rect.top - 25) / (rect.height - 25)) * 4.5
      const points =
        y >= 3.5
          ? r.conflicts.flatMap((c) => [c.first.start, c.second.start])
          : y >= 2.5
            ? r.media.events.filter((e) => e.type !== 'pause').map((e) => e.time)
            : y >= 1.5
              ? r.claims.map((c) => c.start)
              : []
      const near = points.reduce(
        (prev, num) => (Math.abs(num - time) < Math.abs(prev - time) ? num : prev),
        Infinity,
      )
      if (Math.abs(near - time) < (8 * span) / rect.width) {
        seek(near)
        return
      }
    }
    seek(time)
  }
  return (
    <section className="timeline" data-testid="timeline">
      <div className="section-head">
        <ListVideo size={18} />
        <h2>{t('多轨时间轴', 'Timeline')}</h2>
        <code className="cursor-clock">{timecode(at, 2)}</code>
        <div className="spacer" />
        <IconButton
          label={t('缩小', 'Zoom out')}
          disabled={!duration || zoom === 1}
          onClick={() => setZoom(zoom / 2)}
        >
          <Minus />
        </IconButton>
        <code>{zoom}×</code>
        <IconButton
          label={t('放大', 'Zoom in')}
          disabled={!duration || span < 2 || zoom >= 512}
          onClick={() => setZoom(zoom * 2)}
        >
          <Plus />
        </IconButton>
        <IconButton label={t('适配时间轴', 'Fit timeline')} disabled={zoom === 1} onClick={() => setZoom(1)}>
          <ChevronsLeftRight />
        </IconButton>
      </div>
      <div className="tracks">
        <div className="lane-key">
          <span />
          <span>
            <AudioLines />
            {t('音频波形', 'Audio')}
          </span>
          <span>
            <MessageSquareQuote />
            {t('关键陈述', 'Claims')}
          </span>
          <span>
            <ScanFace />
            {t('画面变化', 'Vision')}
          </span>
          <span>
            <GitCompareArrows />
            {t('潜在冲突', 'Conflicts')}
          </span>
        </div>
        <div
          className="lanes"
          role="slider"
          aria-label={t('定位时间轴', 'Seek timeline')}
          aria-valuemin={0}
          aria-valuemax={duration}
          aria-valuenow={at}
          aria-disabled={!r}
          tabIndex={r ? 0 : -1}
          onKeyDown={(e) => {
            if (r && e.key === 'Home') seek(0)
            if (r && e.key === 'End') seek(duration)
          }}
          onPointerDown={(e) => {
            if (r) {
              e.currentTarget.setPointerCapture(e.pointerId)
              locate(e, true)
            }
          }}
          onPointerMove={(e) => {
            if (r) {
              setHover(position(e))
              if (e.currentTarget.hasPointerCapture(e.pointerId) && e.buttons === 1) locate(e)
            }
          }}
          onPointerLeave={() => setHover(undefined)}
        >
          <Tracks r={r} start={start} span={span} />
          <i className="cursor" style={{ left: x * 100 + '%' }} />
          {hover != null && (
            <b className="crosshair" style={{ left: hover * 100 + '%' }}>
              <code style={{ right: hover > 0.7 ? 0 : 'auto' }}>{timecode(start + span * hover, 2)}</code>
            </b>
          )}
        </div>
      </div>
    </section>
  )
}
