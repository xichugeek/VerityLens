import { useState } from 'react'
import {
  ArrowLeft,
  Captions,
  CheckCheck,
  ChevronRight,
  Download,
  FileChartColumn,
  FileVideo2,
  GitCompareArrows,
  Globe,
  Info,
  LoaderCircle,
  ListChecks,
  ScanLine,
  ShieldCheck,
  Sparkles,
} from 'lucide-react'
import {
  api,
  type Conflict,
  type Job,
  jobUrl,
  mediaFile,
  pretty,
  type Report,
  type Seek,
  timecode,
} from './api'
import { CheckCard, ClaimCard, HighlightCard, Pages } from './Evidence'
import { SignalChart } from './SignalChart'
import { LandmarkReport } from './Landmarks'
import { Empty, Stamp, useT } from './ui'

function ConflictList({ items, seek }: { items: Conflict[]; seek: Seek }) {
  const t = useT()
  return items.length ? (
    <Pages
      items={items}
      size={15}
      render={(c, i) => (
        <div className="pair" key={i}>
          <h4>
            <GitCompareArrows size={15} />
            {t(c.reason, c.reason_en || c.reason)}
          </h4>
          <div>
            <ClaimCard item={c.first} seek={seek} />
            <ClaimCard item={c.second} seek={seek} />
          </div>
        </div>
      )}
    />
  ) : (
    <p className="notice">
      {t(
        '未发现符合规则的矛盾项，仍需结合语境人工复核。',
        'No conflicts matched the current rules. Review statements in context.',
      )}
    </p>
  )
}

type Props = {
  report?: Report
  job?: Job
  seek: Seek
  sync: () => void
  back: () => void
  reanalyze?: (job: Job) => void
}
export function ReportView({ report: r, job, seek, sync, back, reanalyze }: Props) {
  const t = useT()
  const title = t('证据报告', 'Evidence report')
  if (!r || !job)
    return (
      <>
        <div className="section-head">
          <FileChartColumn size={18} />
          <h2>{title}</h2>
        </div>
        <Empty
          icon={<FileChartColumn />}
          title={job ? t('报告尚未就绪', 'Report unavailable') : t('未选择分析记录', 'No analysis selected')}
          body={t('请从项目库选择已完成的视频。', 'Choose an analyzed video from the library.')}
          action={
            <button onClick={back}>
              <ArrowLeft />
              {t('返回工作台', 'Back to workspace')}
            </button>
          }
        />
      </>
    )
  const m = r.media
  const q = m.quality
  const language = r.language_quality
  const supported = r.checks.filter((c) => c.status === 'supported').length
  const insufficient = r.checks.filter((c) => c.status === 'insufficient').length
  const contextFound = r.checks.filter((c) => c.status === 'insufficient' && c.sources.length > 0).length
  const contradicted = r.checks.filter((c) => c.status === 'contradicted').length
  const summary = r.truth_summary
  const highlights = r.multimodal_highlights || []
  const stats = [
    [t('字幕时间覆盖率', 'Transcript coverage'), pretty(r.coverage * 100, '%')],
    [t('关键陈述', 'Claims'), r.claims.length],
    [t('未来预测 / 量化', 'Predictions / Metrics'), `${summary?.claim_breakdown.prediction ?? 0} / ${summary?.claim_breakdown.with_metrics ?? 0}`],
    [t('跨模态聚焦 / 冲突', 'Highlights / Conflicts'), `${highlights.length} / ${r.conflicts.length}`],
  ]
  const details = [
    [t('时长', 'Duration'), timecode(m.duration, 1)],
    [t('预览分辨率', 'Preview'), m.width + ' × ' + m.height],
    [t('视觉采样率', 'Vision sampling'), pretty(q.visual_fps, ' fps', 2)],
    [t('清晰度（拉普拉斯方差）', 'Laplacian variance'), pretty(q.sharpness)],
    [t('亮度', 'Brightness'), pretty(q.brightness, ' / 255')],
    [t('人脸可见采样占比', 'Samples with faces'), pretty(q.face_coverage_pct, '%')],
    [t('眨眼候选', 'Blink candidates'), pretty(q.blink_candidates)],
    [t('每分钟眨眼候选', 'Blink candidates / min'), pretty(q.blink_candidates_per_min)],
    [t('采样率', 'Sample rate'), m.has_audio ? pretty(q.audio_sample_rate, ' Hz') : '—'],
    [t('音量均方根', 'RMS level'), pretty(q.rms_db, ' dBFS')],
    [t('峰值', 'Peak'), pretty(q.peak_db, ' dBFS')],
    [t('削波占比', 'Clipping'), pretty(q.clipping_pct, '%', 3)],
    [t('基频中位数', 'Median pitch'), pretty(q.pitch_median_hz, ' Hz')],
    [t('停顿区间', 'Pauses'), m.has_audio ? m.pauses.length : '—'],
    [
      t('停顿总时长', 'Pause time'),
      m.has_audio
        ? pretty(
            m.pauses.reduce((s, p) => s + p.end - p.start, 0),
            ' s',
          )
        : '—',
    ],
  ]
  return (
    <>
      <div className="section-head">
        <FileChartColumn size={18} />
        <h2>{title}</h2>
        <div className="spacer" />
        {job.status === 'completed' &&
          ['html', 'pdf', 'json'].map((fmt) => (
            <a
              key={fmt}
              data-testid={'export-' + fmt}
              href={jobUrl(job.id, 'export/' + fmt) + t('', '?lang=en')}
              download
            >
              <Download size={14} />
              {fmt.toUpperCase()}
            </a>
          ))}
      </div>
      <div className="report-scroll">
        <div className="report-inner">
          <div className="row between wrap">
            <div>
              <small>
                {job.project}　/　{new Date(job.created_at).toLocaleString(t('zh-CN', 'en-US'))}
              </small>
              <h1>{job.name}</h1>
            </div>
            <button onClick={back}>
              <ArrowLeft />
              {t('返回工作台', 'Workspace')}
            </button>
          </div>
          {job.status !== 'completed' && (
            <p className="notice partial" role="status">
              {t('部分报告，分析尚未全部完成。', 'Partial report. Some analysis steps are incomplete.')}{' '}
              {job.error}
            </p>
          )}
          <div className="stats">
            {stats.map(([name, value]) => (
              <div key={name}>
                <span>{name}</span>
                <strong>{value}</strong>
              </div>
            ))}
          </div>
          {summary && (
            <div className="truth-banner" data-testid="truth-summary">
              <div className="row between wrap">
                <b>
                  <Sparkles size={15} />
                  {t('多模态真相核查摘要', 'Multimodal Truth Briefing')}
                </b>
                {reanalyze && job.status === 'completed' && r.cues.length > 0 && !job.open_verify && (
                  <button type="button" onClick={() => reanalyze(job)}>
                    <Globe size={14} />
                    {t('启用公开百科复核', 'Run public Wikipedia verification')}
                  </button>
                )}
              </div>
              <p>{t(summary.headline_zh, summary.headline_en)}</p>
              {!!summary.top_entities.length && (
                <div className="chips entity-list">
                  {summary.top_entities.map((e) => (
                    <span className="tag context" key={e.name}>
                      {e.name} × {e.count}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
          <div className="notice">
            <Info size={16} />
            {t(
              '所有结果均需回看原片确认。画面与声音变化不代表心理状态或诚实程度，规则未匹配也不表示陈述已被证实。',
              'Review each result against the source. Motion and audio cannot establish intent or honesty. Unmatched claims remain unverified.',
            )}
          </div>
          {!!highlights.length && (
            <>
              <h3>
                <Sparkles />
                {t('跨模态聚焦复核时刻', 'Cross-modal review highlights')} · {highlights.length}
              </h3>
              <div className="grid-cards">
                <Pages
                  items={highlights}
                  size={16}
                  render={(item, i) => <HighlightCard key={item.claim_id + '-' + i} item={item} seek={seek} />}
                />
              </div>
            </>
          )}
          {job.cloud_note && <p className="notice">{job.cloud_note}</p>}
          {!r.cues.length && (
            <div className="row between wrap">
              <p>{t('无时间轴字幕，语义分析不可用。', 'Timed text is needed for semantic analysis.')}</p>
              <button onClick={sync}>
                <Captions />
                {t('添加字幕', 'Import subtitles')}
              </button>
            </div>
          )}
          <h3>
            <GitCompareArrows />
            {t('一致性复核', 'Consistency review')}
          </h3>
          {r.cues.length ? (
            <ConflictList items={r.conflicts} seek={seek} />
          ) : (
            <p>{t('字幕证据不足', 'Insufficient transcript evidence')}</p>
          )}
          <h3>
            <ShieldCheck />
            {t('事实核查', 'Source review')}
          </h3>
          <div className="review-sum">
            <span className="supported">
              {t('来源支持', 'Supported')} {supported}
            </span>
            <span className="contradicted">
              {t('来源不符', 'Contradicted')} {contradicted}
            </span>
            {contextFound > 0 && (
              <span className="context-text">
                {t('附百科参考', 'Reference attached')} {contextFound}
              </span>
            )}
            <span>
              {t('证据不足', 'Insufficient evidence')} {insufficient}
            </span>
            {language && (
              <span>
                {t('可判定事实占比', 'Facts with determinate checks')}{' '}
                {language.evidence_coverage == null ? '—' : pretty(language.evidence_coverage * 100, '%')}
              </span>
            )}
          </div>
          {!job.online && !job.open_verify && (
            <p>{t('本次分析未启用联网核查。', 'Online checking was disabled.')}</p>
          )}
          <div className="grid-cards">
            <Pages
              items={r.checks}
              size={20}
              render={(check, i) => <CheckCard item={check} seek={seek} key={i} />}
            />
          </div>
          {!!r.claims.length && (
            <>
              <h3>
                <ListChecks />
                {t('陈述索引', 'Statement index')}
              </h3>
              <div className="grid-cards">
                <Pages
                  items={r.claims}
                  size={20}
                  render={(claim, i) => <ClaimCard item={claim} seek={seek} key={i} />}
                />
              </div>
            </>
          )}
          {!!r.repetitions?.length && (
            <>
              <h3>
                <Captions />
                {t('重复表达', 'Repeated expressions')}
              </h3>
              <Pages
                items={r.repetitions}
                render={(rep, i) => (
                  <article className="card" key={i}>
                    <Stamp at={rep.start} seek={seek} />
                    <button className="quote" onClick={() => seek(rep.start)}>
                      {rep.text} × {rep.count}
                    </button>
                  </article>
                )}
              />
            </>
          )}
          {!!r.enhancement?.observations?.length && (
            <>
              <h3>
                <ScanLine />
                {t('模型补充观察（待复核）', 'Model observations for review')}
              </h3>
              <p>
                {r.enhancement.model} · {r.enhancement.host} ·{' '}
                {t('提交时预估上限', 'Estimated cap at submission')} ${r.enhancement.usd_max.toFixed(5)} USD
              </p>
              <Pages
                items={r.enhancement.observations}
                render={(item, i) => (
                  <article className="card" key={i}>
                    <Stamp at={item.start} seek={seek} />
                    {item.quote && (
                      <button className="quote verbatim" onClick={() => seek(item.start)}>
                        “{item.quote}”
                      </button>
                    )}
                    <button className="quote" onClick={() => seek(item.start)}>
                      {item.text}
                    </button>
                  </article>
                )}
              />
            </>
          )}
          <h3>
            <FileVideo2 />
            {t('关键帧与分段', 'Keyframes and segments')}
          </h3>
          <div className="filmstrip">
            <Pages
              items={m.segments}
              size={16}
              render={(segment, i) => (
                <button key={i} onClick={() => seek(segment.start)}>
                  <img
                    loading="lazy"
                    alt={timecode(segment.start)}
                    src={mediaFile(job.id, segment.thumbnail)}
                  />
                  <code>
                    {timecode(segment.start, 1)} – {timecode(segment.end, 1)}
                  </code>
                </button>
              )}
            />
          </div>
          {m.landmarks && <LandmarkReport frames={m.landmarks} fps={m.landmark_fps} seek={seek} />}
          <h3>
            <ScanLine />
            {t('本机信号质量与采样', 'Local signal quality and sampling')}
          </h3>
          {!!m.audio.length && <SignalChart media={m} seek={seek} />}
          <div className="details">
            {details.map(([name, value]) => (
              <div key={name}>
                <span>{name}</span>
                <code>{value}</code>
              </div>
            ))}
          </div>
          <p>
            {t(
              '采样间隔、遮挡、剪辑、压缩或背景噪声可能导致漏检和误检。眨眼候选与其他变化仅供定位复核。',
              'Sampling, occlusion, cuts, compression and noise may produce false positives or misses. Treat blink candidates and other changes as review markers.',
            )}
          </p>
          {!!m.tracks?.length && (
            <>
              <h3>
                <ScanLine />
                {t('本机画面跟踪片段', 'Local face tracks')}
              </h3>
              <p>
                {t(
                  '编号仅在当前片段内追踪区域，不代表人物身份。',
                  'Track IDs refer to regions within a shot. They do not identify people.',
                )}
              </p>
              <Pages
                items={m.tracks}
                size={15}
                render={(tr) => (
                  <article className="card row wrap" key={tr.id}>
                    <code>#{String(tr.id).padStart(2, '0')}</code>
                    <Stamp at={tr.start} seek={seek} /> – <Stamp at={tr.end} seek={seek} />
                    <small>
                      {tr.observations} {t('次采样', 'samples')} · {t('眨眼候选', 'Blink candidates')}{' '}
                      {pretty(tr.blink_candidates)}
                    </small>
                  </article>
                )}
              />
            </>
          )}
          <h3>
            <ListChecks />
            {t('原始证据与覆盖范围', 'Provenance and coverage')}
          </h3>
          {job.sha256 && <p className="digest">SHA-256 · {job.sha256}</p>}
          <p>
            {t('字幕来源', 'Transcript source')} ·{' '}
            {job.transcript_source === 'import'
              ? t('导入字幕', 'Imported subtitles')
              : job.transcript_source || '—'}
          </p>
          {language && (
            <p>
              {t('字幕时长', 'Timed text')} {pretty(language.covered_seconds, ' s')} · {t('截短', 'Clipped')}{' '}
              {language.clipped_count} · {t('超出时长丢弃', 'Excluded after video end')}{' '}
              {language.discarded_count}
            </p>
          )}
          {r.cues.some((c) => c.speaker_source === 'acoustic_cluster') && (
            <p>
              {t(
                'A?、B? 表示暂定的声学分组。同一说话人可能被拆分，不同说话人也可能合并。',
                'A? and B? indicate tentative acoustic groups. One speaker may span groups and several speakers may share a group.',
              )}
            </p>
          )}
          {(language?.conflict_limit_reached || language?.repetition_limit_reached) && (
            <p className="notice">
              {t(
                '已达冲突或重复表达显示上限，请分段分析。',
                'The conflict or repetition limit was reached. Analyze shorter sections for a complete review.',
              )}
            </p>
          )}
        </div>
      </div>
    </>
  )
}

export function Compare({ jobs, active, seek }: { jobs: Job[]; active: string; seek: Seek }) {
  const t = useT()
  const eligible = jobs.filter((j) => j.status === 'completed' && j.has_subtitles)
  const [selection, setSelection] = useState<string[]>(eligible.find((j) => j.id === active) ? [active] : [])
  const [conflicts, setConflicts] = useState<Conflict[]>()
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const ids = selection.filter((id) => eligible.some((j) => j.id === id))
  async function compare() {
    setError('')
    setLoading(true)
    try {
      const response = await api<{ conflicts: Conflict[] }>('/compare', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ids }),
      })
      setConflicts(response.conflicts)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setLoading(false)
    }
  }
  return (
    <>
      <div className="section-head">
        <GitCompareArrows size={18} />
        <h2>{t('视频对比', 'Compare videos')}</h2>
      </div>
      <div className="report-scroll">
        <div className="report-inner compare">
          <h1>{t('跨视频一致性检查', 'Cross-video consistency')}</h1>
          <p>
            {t(
              '选择 2–12 段已完成且包含字幕的视频。检查结果会保留两侧原片的时间位置。',
              'Select 2–12 analyzed videos with timed text. Results link to timestamps in both originals.',
            )}
          </p>
          <div className="compare-list">
            {eligible.map((j) => (
              <label key={j.id}>
                <input
                  type="checkbox"
                  data-testid={'compare-' + j.id}
                  disabled={loading || (!ids.includes(j.id) && ids.length >= 12)}
                  checked={ids.includes(j.id)}
                  onChange={() => {
                    setSelection(ids.includes(j.id) ? ids.filter((x) => x !== j.id) : [...ids, j.id])
                    setConflicts(undefined)
                    setError('')
                  }}
                />
                <span>
                  {j.name}
                  <small>{j.project}</small>
                </span>
                <code>{timecode(j.duration || 0)}</code>
              </label>
            ))}
          </div>
          {eligible.length < 2 && (
            <p className="notice">
              {t(
                '可对比的素材不足，请在工作台添加带时间轴字幕的视频。',
                'More videos with timed transcripts are required.',
              )}
            </p>
          )}
          <button
            className="primary"
            data-testid="run-compare"
            onClick={compare}
            disabled={ids.length < 2 || loading}
          >
            {loading ? <LoaderCircle className="spin" /> : <CheckCheck />}
            {t('开始对比', 'Compare')} · {ids.length}
            <ChevronRight size={15} />
          </button>
          {error && (
            <p role="alert" className="warning">
              {error}
            </p>
          )}
          {conflicts && (
            <div data-testid="comparison-results">
              <h3>
                {t('待复核冲突', 'Potential conflicts')} · {conflicts.length}
              </h3>
              <ConflictList items={conflicts} seek={seek} />
            </div>
          )}
        </div>
      </div>
    </>
  )
}
