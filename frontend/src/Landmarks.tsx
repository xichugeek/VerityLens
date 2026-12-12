import { memo, useLayoutEffect, useRef } from 'react'
import { ScanFace } from 'lucide-react'
import { clamp, pretty, type LandmarkFrame, type Seek } from './api'
import { Pages } from './Evidence'
import { Stamp, useT } from './ui'

// MediaPipe's 33 pose landmarks. The face mesh is drawn separately.
const connections = [
  [0, 1],
  [1, 2],
  [2, 3],
  [3, 7],
  [0, 4],
  [4, 5],
  [5, 6],
  [6, 8],
  [9, 10],
  [11, 12],
  [11, 13],
  [13, 15],
  [15, 17],
  [15, 19],
  [15, 21],
  [17, 19],
  [12, 14],
  [14, 16],
  [16, 18],
  [16, 20],
  [16, 22],
  [18, 20],
  [11, 23],
  [12, 24],
  [23, 24],
  [23, 25],
  [25, 27],
  [27, 29],
  [29, 31],
  [27, 31],
  [24, 26],
  [26, 28],
  [28, 30],
  [30, 32],
  [28, 32],
]
function inside(p?: number[]) {
  return (
    !!p && Number.isFinite(p[0]) && Number.isFinite(p[1]) && p[0] >= 0 && p[0] <= 1 && p[1] >= 0 && p[1] <= 1
  )
}
function visible(p?: number[]) {
  return inside(p) && p![2] >= 0.5
}
function signed(n: number | null) {
  return n == null ? '—' : (n > 0 ? '+' : '') + pretty(n, '°')
}

export const LandmarkOverlay = memo(function LandmarkOverlay({ frame }: { frame: LandmarkFrame }) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const t = useT()
  useLayoutEffect(() => {
    const element = canvas.current!
    function draw() {
      const ctx = element.getContext('2d')
      if (!ctx) return
      const { width: w, height: h } = element.getBoundingClientRect()
      if (!w || !h) return
      const pixelRatio = Math.min(window.devicePixelRatio || 1, 2)
      const width = Math.round(pixelRatio * w),
        height = Math.round(pixelRatio * h)
      if (element.width !== width || element.height !== height) {
        element.width = width
        element.height = height
      }
      ctx.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0)
      ctx.clearRect(0, 0, w, h)
      const size = clamp(w / 850, 0.8, 1.6)
      const point = (p: number[], r: number) => {
        const x = w * p[0],
          y = h * p[1]
        ctx.moveTo(x + r, y)
        ctx.arc(x, y, r, 0, Math.PI * 2)
      }
      for (const { points } of frame.poses) {
        ctx.beginPath()
        for (const [i, j] of connections) {
          const a = points[i],
            b = points[j]
          if (!visible(a) || !visible(b)) continue
          ctx.moveTo(a[0] * w, a[1] * h)
          ctx.lineTo(b[0] * w, b[1] * h)
        }
        ctx.strokeStyle = '#08192285'
        ctx.lineWidth = 3.5 * size
        ctx.stroke()
        ctx.strokeStyle = '#90f5c9'
        ctx.lineWidth = 1.7 * size
        ctx.stroke()
        ctx.beginPath()
        for (const p of points) if (visible(p)) point(p, 2.3 * size)
        ctx.fillStyle = '#d3ffe8'
        ctx.fill()
      }
      for (const f of frame.faces) {
        const [x, y, bw, bh] = f.box
        ctx.beginPath()
        ctx.fillStyle = '#6cf3ffd6'
        const radius = clamp((bw * w) / 170, 0.65, 1.9)
        for (const p of f.points) if (inside(p)) point(p, radius)
        ctx.fill()
        ctx.lineWidth = 1.35 * size
        ctx.strokeStyle = '#35d6ee'
        ctx.strokeRect(x * w, y * h, bw * w, bh * h)
        const id = '#' + String(f.id).padStart(2, '0')
        const label =
          id + '  Y ' + signed(f.yaw_deg) + '  P ' + signed(f.pitch_deg) + '  R ' + signed(f.roll_deg)
        const font = clamp(11 * size, 10, 15)
        ctx.font = '500 ' + font + 'px "JetBrains Mono Variable",monospace'
        const width = ctx.measureText(label).width + 12
        const left = clamp(x * w, 0, Math.max(0, w - width))
        const top = y * h > font + 10 ? y * h - font - 8 : clamp((y + bh) * h, 0, h - font - 8)
        ctx.fillStyle = '#041825dc'
        ctx.fillRect(left, top, width, font + 8)
        ctx.fillStyle = '#86f8ff'
        ctx.fillText(label, left + 6, top + font + 3, w - 12)
      }
    }
    draw()
    const observer = new ResizeObserver(draw)
    observer.observe(element)
    return () => observer.disconnect()
  }, [frame])
  return (
    <canvas
      ref={canvas}
      className="landmark-overlay"
      data-testid="landmark-overlay"
      aria-label={t(
        'MediaPipe 面部与身体关键点，Y 偏航、P 俯仰、R 翻滚',
        'MediaPipe face and pose landmarks with yaw, pitch and roll',
      )}
    />
  )
})

export function LandmarkReport({ frames, fps, seek }: { frames: LandmarkFrame[]; fps?: number; seek: Seek }) {
  const t = useT()
  const detected = frames.filter((f) => f.faces.length || f.poses.some((p) => p.points.some(visible)))
  const withFace = frames.filter((f) => f.faces.length).length
  const withPose = frames.filter((f) => f.poses.some((p) => p.points.some(visible))).length
  return (
    <div className="landmark-report" data-testid="landmark-report">
      <h3>
        <ScanFace />
        MediaPipe · {t('面部与身体关键点', 'Face and body landmarks')}
      </h3>
      <div className="details">
        <div>
          <span>{t('云端采样', 'Cloud sampling')}</span>
          <code>
            {pretty(fps, ' fps', 3)} · {frames.length} {t('帧', 'frames')}
          </code>
        </div>
        <div>
          <span>{t('含人脸的帧数', 'Frames with faces')}</span>
          <code>
            {withFace} / {frames.length}
          </code>
        </div>
        <div>
          <span>{t('含可见身体关键点的帧数', 'Frames with visible pose landmarks')}</span>
          <code>
            {withPose} / {frames.length}
          </code>
        </div>
      </div>
      <p>
        {t(
          '点击时间回看采样画面。Y、P、R 分别为偏航、俯仰和翻滚角估计值。仅显示可见度 ≥ 0.5 且位于画面内的身体关键点。编号仅用于区分跟踪区域。',
          'Select a timestamp to view a sample. Y, P and R are estimated yaw, pitch and roll. Only in-frame pose landmarks with visibility ≥ 0.5 are shown. Track IDs label regions only.',
        )}
      </p>
      {detected.length > 0 ? (
        <details>
          <summary>
            {t('逐帧测量', 'Frame measurements')} · {detected.length}
          </summary>
          <Pages
            items={detected}
            size={12}
            render={(frame, i) => (
              <article key={i} className="landmark-sample">
                <Stamp at={frame.time} seek={seek} />
                <div>
                  {frame.faces.map((f, j) => (
                    <button key={j} onClick={() => seek(frame.time)}>
                      <b>#{String(f.id).padStart(2, '0')}</b>
                      <code>
                        Y {signed(f.yaw_deg)}　P {signed(f.pitch_deg)}　R {signed(f.roll_deg)}
                      </code>
                      <small>
                        {f.points.filter(inside).length} {t('个面部点', 'facial points')} ·{' '}
                        {t('眼部比值', 'Eye ratio')} {pretty(f.eye_ratio, '', 3)} ·{' '}
                        {t('口部比值', 'Mouth ratio')} {pretty(f.mouth_ratio, '', 3)}
                      </small>
                    </button>
                  ))}
                  {frame.poses.map((p, j) => (
                    <button key={j} onClick={() => seek(frame.time)}>
                      <b>
                        {t('姿态', 'Pose')} {j + 1}
                      </b>
                      <small>
                        {t('可见关键点', 'Visible joints')} {p.points.filter(visible).length} /{' '}
                        {p.points.length}
                      </small>
                    </button>
                  ))}
                </div>
              </article>
            )}
          />
        </details>
      ) : (
        <p className="notice">
          {t('采样中未检测到可用的关键点。', 'No usable landmarks were detected in the samples.')}
        </p>
      )}
    </div>
  )
}
