import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  AlertTriangle,
  CheckCircle2,
  CircleHelp,
  FileChartColumn,
  GitCompareArrows,
  Languages,
  MonitorPlay,
  PanelLeft,
  ScanLine,
  Settings2,
  X,
} from 'lucide-react'
import {
  api,
  ApiError,
  type Action,
  type Config,
  type Job,
  type Page,
  type Report,
  textFormats,
  videoFormats,
} from './api'
import { IconButton, Language, defaultProject, useT, Modal } from './ui'
import { Sidebar, ImportDialog, SettingsDialog, UrlImportDialog } from './Library'
import { Player } from './Player'
import { Evidence } from './Evidence'
import { Timeline } from './Timeline'
import { ReportView, Compare } from './Report'

export default function App() {
  const [english, setEnglish] = useState(localStorage.getItem('vl.language') === 'en')
  useEffect(() => {
    localStorage.setItem('vl.language', english ? 'en' : 'zh')
    document.documentElement.lang = english ? 'en' : 'zh-CN'
  }, [english])
  return (
    <Language.Provider value={english}>
      <Workbench onLang={() => setEnglish(!english)} />
    </Language.Provider>
  )
}

function Workbench({ onLang }: { onLang: () => void }) {
  const t = useT()
  const [page, setPage] = useState<Page>('workspace')
  const [presentation, setPresentation] = useState(false)
  const [fold, setFold] = useState(window.innerWidth < 1024)
  const [jobs, setJobs] = useState<Job[]>([])
  const [config, setConfig] = useState<Config>()
  const [offline, setOffline] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const [active, setActive] = useState(localStorage.getItem('vl.job') || '')
  const [report, setReport] = useState<Report>()
  const [project, setProject] = useState(defaultProject)
  const [videoFile, setVideoFile] = useState<File>()
  const [subtitleFile, setSubtitleFile] = useState<File>()
  const [urlOpen, setUrlOpen] = useState(false)
  const [settings, setSettings] = useState(false)
  const [drag, setDrag] = useState(false)
  const [message, setMessage] = useState<{ text: string; bad: boolean }>()
  const [toDelete, setToDelete] = useState<Job>()
  const [at, setAt] = useState(0)
  const [target, setTarget] = useState<{ id: string; at: number; align?: boolean }>()
  const videoInput = useRef<HTMLInputElement>(null)
  const subInput = useRef<HTMLInputElement>(null)
  const job = jobs.find((j) => j.id === active)
  const current = job && report?.id === job.id ? report : undefined
  const notify = useCallback((text: string, bad = true) => setMessage({ text, bad }), [])
  useEffect(() => {
    if (!message) return
    const id = setTimeout(() => setMessage(undefined), 8000)
    return () => clearTimeout(id)
  }, [message])
  const initial = useRef(true)
  useEffect(() => {
    const width = matchMedia('(max-width: 1023px)')
    const resize = () => setFold(width.matches)
    width.addEventListener('change', resize)
    return () => width.removeEventListener('change', resize)
  }, [])
  const requestSeq = useRef(0)
  const refresh = useCallback(async () => {
    const n = ++requestSeq.current
    try {
      const data = await api<Job[]>('/jobs')
      if (n !== requestSeq.current) return
      setJobs((prev) => (JSON.stringify(prev) === JSON.stringify(data) ? prev : data))
      setOffline(false)
      setLoaded(true)
      if (initial.current) {
        // A report link can only select an existing local recording and its playhead.
        const params = new URLSearchParams(window.location.hash.slice(1))
        const id = (params.get('job') || '').toLowerCase()
        const raw = params.get('t') ?? '0'
        const seconds = Number(raw)
        const linked = /^[0-9a-f]{32}$/.test(id) ? data.find((j) => j.id === id) : undefined
        const first = params.has('job')
          ? linked
          : data.find((j) => j.id === localStorage.getItem('vl.job')) || data[0]
        if (params.has('job') && !linked) {
          notify(t('本机未找到报告对应的视频。', 'The linked recording is unavailable on this device.'))
        } else if (linked && /^\d+(?:\.\d+)?$/.test(raw) && Number.isFinite(seconds) && seconds >= 0) {
          const at = Math.min(seconds, linked.duration ?? 0)
          setTarget({ id: linked.id, at, align: true })
          setAt(at)
        }
        setActive(first?.id || '')
        setProject(first?.project || defaultProject)
        initial.current = false
      }
    } catch {
      if (n === requestSeq.current) setOffline(true)
    }
  }, [notify, t])
  useEffect(() => {
    let stop = false
    let timer: number
    const poll = async () => {
      await refresh()
      if (!stop)
        timer = window.setTimeout(
          poll,
          document.hidden ? 7000 : jobs.some((j) => ['running', 'queued'].includes(j.status)) ? 1200 : 5000,
        )
    }
    poll()
    return () => {
      stop = true
      clearTimeout(timer)
    }
  }, [refresh, jobs])
  useEffect(() => {
    if (!offline)
      api<Config>('/config')
        .then(setConfig)
        .catch(() => setConfig(undefined))
  }, [offline, settings])
  useEffect(() => {
    if (loaded && active) {
      if (!job) {
        setActive('')
        localStorage.removeItem('vl.job')
      } else localStorage.setItem('vl.job', active)
    }
  }, [active, job, loaded])
  useEffect(() => {
    setReport(undefined)
    if (!active || !(job?.status === 'completed' || job?.has_preview)) return
    const ctl = new AbortController()
    let retry: number
    const update = async () => {
      try {
        const value = await api<Report>('/jobs/' + active + '/report', { signal: ctl.signal })
        if (!ctl.signal.aborted && value?.media) setReport(value)
      } catch (e) {
        if (ctl.signal.aborted) return
        if (e instanceof ApiError && e.status === 409) {
          if (job.status === 'running' || job.status === 'completed') retry = window.setTimeout(update, 2200)
        } else notify((e as Error).message)
      }
    }
    update()
    return () => {
      ctl.abort()
      clearTimeout(retry)
    }
  }, [active, job?.status, job?.has_preview, job?.has_subtitles, notify])
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (document.querySelector('dialog[open]')) return
      if (e.key === 'Escape' && !document.fullscreenElement) setPresentation(false)
    }
    const enter = (e: DragEvent) => {
      if (e.dataTransfer?.types.includes('Files')) {
        e.preventDefault()
        if (!document.querySelector('dialog[open]')) setDrag(true)
      }
    }
    const leave = (e: DragEvent) => {
      if (!e.relatedTarget) setDrag(false)
    }
    const drop = (e: DragEvent) => {
      if (!e.dataTransfer?.types.includes('Files')) return
      e.preventDefault()
      setDrag(false)
      if (document.querySelector('dialog[open]')) return
      const files = Array.from(e.dataTransfer.files)
      const clips = files.filter((f) => /\.(mp4|mov|mkv|webm)$/i.test(f.name))
      if (clips.length !== 1) return notify(t('请一次导入一个视频文件', 'Drop one video file at a time'))
      setSubtitleFile(files.find((f) => /\.(srt|vtt|json)$/i.test(f.name)))
      setVideoFile(clips[0])
    }
    window.addEventListener('keydown', key)
    window.addEventListener('dragover', enter)
    window.addEventListener('dragleave', leave)
    window.addEventListener('drop', drop)
    return () => {
      window.removeEventListener('keydown', key)
      window.removeEventListener('dragover', enter)
      window.removeEventListener('dragleave', leave)
      window.removeEventListener('drop', drop)
    }
  }, [notify, t])
  function select(j: Job) {
    setPage('workspace')
    if (j.id !== active) {
      setTarget(undefined)
      setAt(0)
    }
    setActive(j.id)
    setProject(j.project)
    if (window.innerWidth < 1024) setFold(true)
  }
  function accept(j: Job) {
    ++requestSeq.current
    setReport(undefined)
    setJobs((prev) => [j, ...prev.filter((other) => other.id !== j.id)])
    setVideoFile(undefined)
    setSubtitleFile(undefined)
    setAt(0)
    setTarget({ id: j.id, at: 0 })
    select(j)
  }
  const seek = useCallback(
    (time: number, id = active, align = true) => {
      setAt(time)
      setTarget({ at: time, id, align })
      setPage('workspace')
      setActive(id)
      const project = jobs.find((j) => j.id === id)?.project
      if (project) setProject(project)
    },
    [active, jobs],
  )
  async function act(j: Job, action: Action) {
    if (action === 'delete') {
      setToDelete(j)
      return
    }
    try {
      const value = await api<Job>('/jobs/' + j.id + '/' + action, { method: 'POST' })
      ++requestSeq.current
      setJobs((prev) => prev.map((item) => (item.id === j.id ? value : item)))
    } catch (e) {
      notify((e as Error).message)
    }
  }
  async function reanalyze(j: Job) {
    try {
      const value = await api<Job>('/jobs/' + j.id + '/reanalyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ online: true, open_verify: true }),
      })
      ++requestSeq.current
      setJobs((prev) => prev.map((item) => (item.id === j.id ? value : item)))
      notify(t('已重新启动联网与公开百科核查', 'Started online & Wikipedia verification'), false)
    } catch (e) {
      notify((e as Error).message)
    }
  }
  async function remove() {
    if (!toDelete) return
    try {
      await api('/jobs/' + toDelete.id, { method: 'DELETE' })
      setToDelete(undefined)
      await refresh()
    } catch (e) {
      setToDelete(undefined)
      notify((e as Error).message)
    }
  }
  function choose() {
    videoInput.current?.click()
  }
  const sync = () => subInput.current?.click()
  const nav = [
    ['workspace', ScanLine, t('分析工作台', 'Workspace')],
    ['report', FileChartColumn, t('证据报告', 'Report')],
    ['compare', GitCompareArrows, t('视频对比', 'Compare')],
  ] as const
  // Video progress updates frequently. Retain the library while only the playhead moves.
  const library = useMemo(
    () =>
      !presentation &&
      !fold && (
        <>
          <button
            className="side-scrim"
            onClick={() => setFold(true)}
            aria-label={t('关闭项目栏', 'Close library')}
          />
          <Sidebar
            jobs={jobs}
            project={project}
            active={active}
            select={select}
            choose={choose}
            chooseUrl={() => setUrlOpen(true)}
            setProject={(p) => {
              setProject(p)
              setActive('')
              setAt(0)
              localStorage.removeItem('vl.job')
            }}
            act={act}
            collapse={() => setFold(true)}
          />
        </>
      ),
    [presentation, fold, t, jobs, project, active],
  )
  useEffect(() => {
    if (page !== 'workspace') setTarget(undefined)
  }, [page])
  return (
    <div className={'app' + (presentation ? ' presenting' : '') + (fold ? ' folded' : '')}>
      <input
        type="file"
        hidden
        ref={videoInput}
        data-testid="video-file"
        accept={videoFormats}
        onChange={(e) => {
          setVideoFile(e.target.files?.[0])
          e.target.value = ''
        }}
      />
      <input
        type="file"
        hidden
        ref={subInput}
        data-testid="sync-subtitles"
        accept={textFormats}
        onChange={(e) => {
          setSubtitleFile(e.target.files?.[0])
          e.target.value = ''
        }}
      />
      {!presentation && (
        <header className="top">
          <div className="brand">
            <img width={35} src="/logo.svg" alt="" />
            <span>
              Verity<b>Lens</b>
            </span>
          </div>
          <nav>
            {nav.map(([id, Icon, title]) => (
              <button
                key={id}
                className={page === id ? 'selected' : ''}
                data-testid={'nav-' + id}
                aria-current={page === id ? 'page' : undefined}
                onClick={() => setPage(id)}
              >
                <Icon size={17} />
                {title}
              </button>
            ))}
          </nav>
          <div className="toolbar">
            <span
              title={t('本机服务', 'Local service')}
              className={'connection ' + (offline ? 'offline' : loaded ? 'connected' : '')}
            >
              <i />
              {offline
                ? t('未连接', 'Offline')
                : loaded
                  ? t('本机已连接', 'Connected')
                  : t('连接中', 'Connecting')}
            </span>
            <button
              className="lang"
              onClick={onLang}
              data-testid="language"
              title={t('切换至英文', 'Switch to Chinese')}
            >
              <Languages />
              {t('EN', '中文')}
            </button>
            <IconButton
              label={t('演示模式', 'Presentation mode')}
              data-testid="presentation"
              onClick={() => {
                setPage('workspace')
                setPresentation(true)
              }}
            >
              <MonitorPlay />
            </IconButton>
            <IconButton label={t('运行设置', 'Runtime settings')} onClick={() => setSettings(true)}>
              <Settings2 />
            </IconButton>
          </div>
        </header>
      )}
      <div className="shell">
        {library}
        <main className={'page-' + page}>
          {(fold || presentation) && (
            <IconButton
              className="icon float-fold"
              label={presentation ? t('退出演示模式', 'Exit presentation') : t('项目管理', 'Library')}
              data-testid="expand-library"
              onClick={() => (presentation ? setPresentation(false) : setFold(false))}
            >
              {presentation ? <X /> : <PanelLeft />}
            </IconButton>
          )}
          {page === 'workspace' ? (
            <>
              <div className="upper">
                <Player
                  key={'player-' + active}
                  job={job}
                  report={current}
                  at={at}
                  seek={seek}
                  target={target?.id === active ? target : undefined}
                  onTime={setAt}
                  choose={choose}
                  act={act}
                  notify={notify}
                />
                <Evidence
                  key={'evidence-' + active}
                  report={current}
                  job={job}
                  at={at}
                  seek={seek}
                  sync={sync}
                  showReport={() => setPage('report')}
                />
              </div>
              <Timeline key={active} report={current} at={at} seek={seek} />
            </>
          ) : page === 'report' ? (
            <ReportView
              key={active}
              report={current}
              job={job}
              seek={seek}
              sync={sync}
              back={() => setPage('workspace')}
              reanalyze={reanalyze}
            />
          ) : (
            <Compare jobs={jobs} active={active} seek={seek} />
          )}
        </main>
      </div>
      {drag && (
        <div className="drag-curtain">
          <ScanLine size={64} />
          {t('松开以导入视频', 'Release to import video')}
        </div>
      )}
      {(videoFile || subtitleFile) && (
        <ImportDialog
          file={videoFile}
          sub={subtitleFile}
          job={job}
          project={project}
          projects={Array.from(new Set(jobs.map((j) => j.project)))}
          config={config}
          accept={accept}
          close={() => {
            setVideoFile(undefined)
            setSubtitleFile(undefined)
          }}
        />
      )}
      {urlOpen && (
        <UrlImportDialog
          project={project}
          projects={Array.from(new Set(jobs.map((j) => j.project)))}
          config={config}
          accept={(j) => {
            setUrlOpen(false)
            accept(j)
          }}
          close={() => setUrlOpen(false)}
        />
      )}
      {settings && <SettingsDialog config={config} close={() => setSettings(false)} />}
      {toDelete && (
        <Modal title={t('删除分析记录', 'Delete analysis')} onClose={() => setToDelete(undefined)}>
          <div className="form">
            <p>{toDelete.name}</p>
            <p>
              {t(
                '将永久移除本机分析库中的视频副本、提取文件和报告。',
                'This permanently removes the library copy, extracted files and report.',
              )}
            </p>
            <footer>
              <button onClick={() => setToDelete(undefined)}>{t('保留', 'Keep')}</button>
              <button className="danger" onClick={remove}>
                {t('永久删除', 'Delete permanently')}
              </button>
            </footer>
          </div>
        </Modal>
      )}
      {offline && !message && (
        <div className="toast bad">
          <CircleHelp />
          {t('无法连接本机服务，请检查后端运行状态。', 'Cannot reach local service. Check the backend.')}
        </div>
      )}
      {message && (
        <div role="status" className={'toast ' + (message.bad ? 'bad' : '')}>
          {message.bad ? <AlertTriangle /> : <CheckCircle2 />}
          <span>{message.text}</span>
          <IconButton label={t('关闭', 'Dismiss')} onClick={() => setMessage(undefined)}>
            <X />
          </IconButton>
        </div>
      )}
    </div>
  )
}
