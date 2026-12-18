import { memo, type ReactNode, useEffect, useRef, useState } from 'react'
import {
  Activity,
  AudioLines,
  Captions,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  ExternalLink,
  FileChartColumn,
  FileSearch,
  GitCompareArrows,
  Link2,
  ListFilter,
  MessageSquareQuote,
  Plus,
  ScanFace,
  SearchCheck,
  ShieldCheck,
} from 'lucide-react'
import {
  checkStatuses,
  claimKinds,
  indexAt,
  pretty,
  type Check,
  type Claim,
  type Job,
  type MultimodalHighlight,
  type Report,
  type Seek,
  timecode,
} from './api'
import { Empty, IconButton, label, Stamp, useT } from './ui'

export const ClaimCard = memo(function ClaimCard({
  item,
  seek,
  active = false,
  detail,
}: {
  item: Claim
  seek: Seek
  active?: boolean
  detail?: string
}) {
  const t = useT()
  return (
    <article className={'card ' + (active ? 'highlight' : '')}>
      <div className="meta">
        <Stamp at={item.start} id={item.video_id} seek={seek} />
        <span className={'tag ' + item.kind}>{label(claimKinds[item.kind], t)}</span>
        {item.is_prediction && <span className="tag prediction">{t('预测', 'Prediction')}</span>}
        {item.is_superlative && <span className="tag superlative">{t('极值', 'Superlative')}</span>}
        {item.metrics?.[0] && <span className="tag metric">{item.metrics[0]}</span>}
        {item.speaker && (
          <small>
            {item.speaker_source === 'acoustic_cluster'
              ? t('声学分组 ', 'Acoustic group ') + item.speaker + '?'
              : item.speaker}
          </small>
        )}
      </div>
      {item.video_name && <small>{item.video_name}</small>}
      <button className="quote" onClick={() => seek(item.start, item.video_id)}>
        {item.text}
      </button>
      {detail && <small>{detail}</small>}
    </article>
  )
})

export const CheckCard = memo(function CheckCard({ item, seek }: { item: Check; seek: Seek }) {
  const t = useT()
  return (
    <article className="card">
      <div className="meta">
        <Stamp at={item.start} seek={seek} />
        <span className={'tag ' + item.status}>{label(checkStatuses[item.status], t)}</span>
      </div>
      <button className="quote" onClick={() => seek(item.start)}>
        {item.text}
      </button>
      <p>{t(item.reason, item.reason_en || item.reason)}</p>
      {item.sources.map(
        (s, i) =>
          /^https?:\/\//i.test(s.url) && (
            <div className="source" key={i}>
              <a href={s.url} target="_blank" rel="noopener noreferrer">
                <Link2 size={15} />
                {s.title || s.url}
                <ExternalLink size={13} />
              </a>
              {s.excerpt && <small>{s.excerpt}</small>}
              {s.retrieved_at && (
                <details>
                  <summary>
                    {t('取证时间', 'Retrieved')} ·{' '}
                    {new Date(s.retrieved_at).toLocaleString(t('zh-CN', 'en-US'))}
                  </summary>
                  <small>SHA-256 · {s.sha256}</small>
                </details>
              )}
            </div>
          ),
      )}
    </article>
  )
})

export const HighlightCard = memo(function HighlightCard({
  item,
  seek,
}: {
  item: MultimodalHighlight
  seek: Seek
}) {
  const t = useT()
  return (
    <article className="card highlight-card">
      <div className="meta">
        <Stamp at={item.start} seek={seek} />
        <span className={'tag ' + item.kind}>{label(claimKinds[item.kind], t)}</span>
        {item.check_status && item.check_status !== 'insufficient' && (
          <span className={'tag ' + item.check_status}>{label(checkStatuses[item.check_status], t)}</span>
        )}
      </div>
      <button className="quote" onClick={() => seek(item.start)}>
        {item.text}
      </button>
      <div className="chips">
        {item.tags.map((tag, i) => (
          <span key={i} className={'tag ' + tag.kind}>
            {t(tag.zh, tag.en)}
          </span>
        ))}
      </div>
    </article>
  )
})

export function Pages<T>({
  items,
  render,
  size = 50,
  follow = -1,
}: {
  items: T[]
  render: (item: T, i: number) => ReactNode
  size?: number
  follow?: number
}) {
  const t = useT()
  const [current, setCurrent] = useState(0)
  const pages = Math.ceil(items.length / size)
  const page = Math.max(0, Math.min(current, pages - 1))
  const target = Math.floor(follow / size)
  const top = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (target >= 0) setCurrent(target)
  }, [target])
  function change(n: number) {
    setCurrent(n)
    top.current?.scrollIntoView({ block: 'start', behavior: 'instant' })
  }
  return (
    <div className="entries" ref={top}>
      {items.slice(page * size, (page + 1) * size).map((item, i) => render(item, page * size + i))}
      {pages > 1 && (
        <div className="pager">
          <IconButton
            label={t('上一页', 'Previous page')}
            disabled={page === 0}
            onClick={() => change(page - 1)}
          >
            <ChevronLeft />
          </IconButton>
          <code>
            {page + 1} / {pages}
          </code>
          <IconButton
            label={t('下一页', 'Next page')}
            disabled={page >= pages - 1}
            onClick={() => change(page + 1)}
          >
            <ChevronRight />
          </IconButton>
        </div>
      )}
    </div>
  )
}

type EvidenceProps = {
  job?: Job
  report?: Report
  at: number
  seek: Seek
  sync: () => void
  showReport: () => void
}
export function Evidence({ report: r, job, at, seek, sync, showReport }: EvidenceProps) {
  const t = useT()
  const [tab, setTab] = useState('claims')
  const list = useRef<HTMLDivElement>(null)
  const cueIndex = r ? indexAt(r.cues, at, (c) => c.start) : -1
  const claimIndex = r ? indexAt(r.claims, at, (c) => c.start) : -1
  const focusIndex = tab === 'claims' ? claimIndex : tab === 'cues' ? cueIndex : -1
  useEffect(() => {
    const pane = list.current
    const entry = pane?.querySelector('.highlight')
    if (!pane || !entry) return
    const y = entry.getBoundingClientRect()
    const p = pane.getBoundingClientRect()
    if (y.top < p.top || y.bottom > p.bottom) pane.scrollTop += y.top - p.top - p.height * 0.25
  }, [focusIndex, tab])
  const tabs = [
    ['claims', t('陈述', 'Claims'), r?.claims.length],
    ['fusion', t('融合', 'Fusion'), r?.multimodal_highlights?.length ?? 0],
    ['cues', t('字幕', 'Captions'), r?.cues.length],
    ['events', t('观察', 'Events'), r?.media.events.length],
    ['checks', t('核查', 'Checks'), r?.checks.length],
  ] as const
  const empty =
    tab === 'claims'
      ? t('没有提取到关键陈述', 'No claims extracted')
      : tab === 'fusion'
        ? t('暂无跨模态聚焦时刻', 'No cross-modal highlights')
        : tab === 'events'
          ? t('暂无可定位事件', 'No timed observations')
          : tab === 'checks'
            ? t('未发现可核查的事实', 'No checkable facts')
            : t('没有时间轴字幕', 'No timed transcript')
  const panels = [
    [
      MessageSquareQuote,
      t('关键陈述', 'Key statements'),
      t('分类标记事实、观点与推测', 'Tag claims, opinions and speculation'),
    ],
    [
      GitCompareArrows,
      t('一致性检查', 'Consistency'),
      t('定位可能冲突的时间与数字', 'Locate possible conflicts in dates and figures'),
    ],
    [
      ScanFace,
      t('视听观察', 'Audiovisual observations'),
      t('记录动作变化和声音特征', 'Track motion and acoustic features'),
    ],
    [
      ShieldCheck,
      t('事实核查', 'Fact-checking'),
      t('对照公开来源，保留证据缺口', 'Compare sources and flag gaps in evidence'),
    ],
  ] as const
  return (
    <section className="evidence">
      <div className="section-head">
        <Activity size={17} />
        <h2>{t('证据分析', 'Evidence')}</h2>
        <div className="spacer" />
        <small className="count">
          {r ? (
            <>
              <ListFilter size={14} />
              {tabs.find(([id]) => id === tab)?.[2]}
            </>
          ) : (
            <>
              <i className="dot" />
              {job ? t('等待结果', 'Pending') : t('待导入', 'Idle')}
            </>
          )}
        </small>
      </div>
      <div className="tabs">
        {tabs.map(([id, name]) => (
          <button
            key={id}
            data-testid={'tab-' + id}
            aria-pressed={tab === id}
            onClick={() => {
              setTab(id)
              if (list.current) list.current.scrollTop = 0
            }}
          >
            {name}
          </button>
        ))}
      </div>
      <div className="results" ref={list}>
        {job?.cloud_note && <p className="notice">{job.cloud_note}</p>}
        {!r ? (
          tab === 'claims' ? (
            <div className="guide">
              {panels.map(([Icon, title, body]) => (
                <div key={title}>
                  <span>
                    <Icon size={18} />
                  </span>
                  <div>
                    <b>{title}</b>
                    <small>{body}</small>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <Empty
              icon={tab === 'events' ? <AudioLines /> : tab === 'cues' ? <Captions /> : <SearchCheck />}
              title={
                job ? t('正在等待分析结果', 'Waiting for results') : t('请先导入视频', 'Import a video first')
              }
            />
          )
        ) : (
          <>
            {tab === 'claims' && !!r.conflicts.length && (
              <button className="conflict-link" onClick={showReport}>
                <GitCompareArrows size={16} />
                {t('待复核冲突', 'Potential conflicts')} · {r.conflicts.length}
                <ChevronRight size={15} />
              </button>
            )}
            {tab === 'claims' && (
              <Pages
                items={r.claims}
                follow={claimIndex}
                render={(c, i) => (
                  <ClaimCard key={c.id} item={c} seek={seek} active={i === claimIndex && at < c.end} />
                )}
              />
            )}
            {tab === 'fusion' && !!r.multimodal_highlights?.length && (
              <>
                <div className="notice">
                  {t(
                    '跨模态对齐仅用于标注值得优先回看的高信息量时刻，不代表诚实度或测谎分数。',
                    'Cross-modal markers prioritize moments for human review; they never score honesty or deception.',
                  )}
                </div>
                <Pages
                  items={r.multimodal_highlights}
                  render={(item, i) => <HighlightCard key={item.claim_id + '-' + i} item={item} seek={seek} />}
                />
              </>
            )}
            {tab === 'cues' && (
              <Pages
                items={r.cues}
                follow={cueIndex}
                render={(c, i) => (
                  <article key={i} className={'card ' + (i === cueIndex && at < c.end ? 'highlight' : '')}>
                    <div className="meta">
                      <Stamp at={c.start} seek={seek} />
                      <small>
                        {c.speaker_source === 'acoustic_cluster'
                          ? t('声学分组 ', 'Acoustic group ') + c.speaker + '?'
                          : c.speaker}
                      </small>
                      {c.rate != null && (
                        <code>
                          {pretty(c.rate, '', 0)}{' '}
                          {c.unit === 'char/min' ? t('字/分', 'chars/min') : t('词/分', 'words/min')}
                        </code>
                      )}
                    </div>
                    <button className="quote" onClick={() => seek(c.start)}>
                      {c.text}
                    </button>
                  </article>
                )}
              />
            )}
            {tab === 'checks' && (
              <Pages items={r.checks} render={(check, i) => <CheckCard item={check} key={i} seek={seek} />} />
            )}
            {tab === 'events' && (
              <>
                <div className="notice">
                  {t(
                    '画面和声音仅反映可观察的变化，无法判断心理状态或诚实程度。',
                    'Image and audio changes cannot establish intent or honesty.',
                  )}
                </div>
                <Pages
                  items={r.media.events}
                  render={(event, i) => (
                    <article className="card" key={i}>
                      <div className="meta">
                        <Stamp at={event.time} seek={seek} />
                        {event.end != null && <small>– {timecode(event.end, 1)}</small>}
                      </div>
                      <button className="quote" onClick={() => seek(event.time)}>
                        {t(event.text, event.text_en || event.text)}
                      </button>
                    </article>
                  )}
                />
              </>
            )}
            {!tabs.find(([id]) => id === tab)?.[2] && (
              <Empty
                icon={tab === 'events' ? <AudioLines /> : <FileSearch />}
                title={
                  r.cues.length || tab === 'events' ? empty : t('需要时间轴字幕', 'Timed transcript needed')
                }
                body={
                  !r.cues.length && tab !== 'events'
                    ? t(
                        '导入字幕后即可提取陈述并检查一致性。',
                        'Add timed subtitles to extract claims and check consistency.',
                      )
                    : undefined
                }
                action={
                  !r.cues.length && tab !== 'events' && job?.status === 'completed' ? (
                    <button onClick={sync}>
                      <Plus />
                      {t('添加字幕', 'Add subtitles')}
                    </button>
                  ) : undefined
                }
              />
            )}
          </>
        )}
      </div>
      <div className="evidence-actions">
        {r && job?.status === 'completed' && (
          <IconButton label={t('添加或更新字幕', 'Add or update transcript')} onClick={sync}>
            <ClipboardCheck />
          </IconButton>
        )}
        <button className="report-button" disabled={!r} onClick={showReport}>
          <FileChartColumn size={16} />
          {t('查看证据报告', 'Open report')}
          <ChevronRight size={15} />
        </button>
      </div>
    </section>
  )
}
