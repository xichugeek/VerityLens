import { useMemo, useState } from 'react'
import {
  BadgeCheck,
  Check,
  ChevronDown,
  CirclePlus,
  CircleX,
  Clock3,
  Cloud,
  FileVideo2,
  Film,
  FolderOpen,
  FolderPlus,
  Globe,
  HardDrive,
  Languages,
  Link2,
  LoaderCircle,
  LockKeyhole,
  PanelLeftClose,
  Plus,
  ScanFace,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react'
import {
  api,
  type Action,
  type Config,
  type Job,
  type Mode,
  type Quote,
  pretty,
  statusNames,
  textFormats,
  timecode,
} from './api'
import { defaultProject, IconButton, label, Modal, useT } from './ui'

type SidebarProps = {
  jobs: Job[]
  project: string
  active: string
  select: (job: Job) => void
  choose: () => void
  chooseUrl?: () => void
  setProject: (p: string) => void
  act: (job: Job, action: Action) => void
  collapse: () => void
}
export function Sidebar({
  jobs,
  project,
  active,
  select,
  choose,
  chooseUrl,
  setProject,
  act,
  collapse,
}: SidebarProps) {
  const t = useT()
  const [search, setSearch] = useState('')
  const [all, setAll] = useState(false)
  const [add, setAdd] = useState(false)
  const [newName, setNewName] = useState('')
  const [drafts, setDrafts] = useState<string[]>(() => JSON.parse(localStorage.getItem('vl.projects') || '[]'))
  const projects = useMemo(
    () => Array.from(new Set([defaultProject, ...jobs.map((j) => j.project), ...drafts])),
    [jobs, drafts],
  )
  const result = jobs.filter(
    (j) => (all || j.project === project) && j.name.toLowerCase().includes(search.toLowerCase()),
  )
  function change(p: string) {
    setProject(p)
    setAll(false)
    setSearch('')
    const first = jobs.find((j) => j.project === p)
    if (first) select(first)
  }
  function create() {
    const p = newName.trim()
    if (!p) return
    if (!projects.includes(p)) {
      const next = [p, ...drafts]
      localStorage.setItem('vl.projects', JSON.stringify(next))
      setDrafts(next)
    }
    change(p)
    setAdd(false)
    setNewName('')
  }
  return (
    <aside className="library">
      <div className="library-title">
        <h2>{t('项目库', 'Library')}</h2>
        <IconButton label={t('收起项目栏', 'Collapse library')} onClick={collapse}>
          <PanelLeftClose />
        </IconButton>
      </div>
      <div className="projects">
        <label className="project-name">
          <FolderOpen />
          <span>{project}</span>
          <ChevronDown size={14} />
          <select
            aria-label={t('选择项目', 'Select project')}
            value={project}
            onChange={(e) => change(e.target.value)}
          >
            {projects.map((p) => (
              <option key={p}>{p}</option>
            ))}
          </select>
        </label>
        <IconButton label={t('新建项目', 'New project')} onClick={() => setAdd(true)}>
          <FolderPlus />
        </IconButton>
      </div>
      <div className="import-row">
        <button className="primary import" data-testid="import-video" onClick={choose}>
          <Plus size={18} />
          {t('导入视频', 'Import video')}
        </button>
        {chooseUrl && (
          <IconButton
            className="icon url-btn"
            data-testid="import-url"
            label={t('从链接导入公开视频', 'Import public video URL')}
            onClick={chooseUrl}
          >
            <Link2 size={17} />
          </IconButton>
        )}
      </div>
      <div className="library-tabs">
        <button aria-pressed={!all} onClick={() => setAll(false)}>
          <Film size={14} />
          {t('视频', 'Videos')}
        </button>
        <button aria-pressed={all} onClick={() => setAll(true)}>
          <Clock3 size={14} />
          {t('历史记录', 'History')}
        </button>
      </div>
      <label className="search">
        <Search size={15} />
        <input
          type="search"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder={t('搜索视频…', 'Search videos…')}
        />
      </label>
      <div className="library-items">
        {result.map((j) => (
          <div className={'job ' + j.status + (active === j.id ? ' current' : '')} key={j.id}>
            <button data-testid={'job-' + j.id} onClick={() => select(j)} title={j.name}>
              <div className="job-title">
                <FileVideo2 size={17} />
                <b>{j.name}</b>
              </div>
              <div className="job-info">
                <span>
                  <i />
                  {label(statusNames[j.status], t)}
                </span>
                <code>
                  {j.status === 'running' ? j.progress + '%' : j.duration ? timecode(j.duration) : ''}
                </code>
              </div>
              <div className="job-date">
                {all ? j.project + ' · ' : ''}
                {new Date(j.created_at).toLocaleDateString(t('zh-CN', 'en-US'))}
              </div>
            </button>
            {!['queued', 'running', 'paused'].includes(j.status) && (
              <IconButton label={t('删除', 'Delete') + ' ' + j.name} onClick={() => act(j, 'delete')}>
                <Trash2 size={14} />
              </IconButton>
            )}
          </div>
        ))}
        {!result.length && (
          <div className="no-jobs">
            <div>
              <Film />
            </div>
            <strong>
              {search
                ? t('未找到视频', 'No matches')
                : all
                  ? t('暂无记录', 'No history yet')
                  : t('项目中暂无视频', 'No videos yet')}
            </strong>
            <small>
              {search
                ? t('请尝试其他关键词', 'Try another search')
                : t('导入的素材将显示在这里', 'Imported videos appear here')}
            </small>
          </div>
        )}
      </div>
      <div className="storage">
        <HardDrive size={18} />
        <div>
          <strong>{t('本地存储', 'Local storage')}</strong>
          <small>{t('授权后才会发送音视频', 'Media sharing requires consent')}</small>
        </div>
        <LockKeyhole size={14} />
      </div>
      {add && (
        <Modal title={t('新建项目', 'New project')} onClose={() => setAdd(false)}>
          <form
            className="form"
            onSubmit={(e) => {
              e.preventDefault()
              create()
            }}
          >
            <label>
              {t('项目名称', 'Project name')}
              <input
                required
                autoFocus
                maxLength={80}
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
              />
            </label>
            <footer>
              <button className="primary" disabled={!newName.trim()}>
                <FolderPlus />
                {t('创建', 'Create')}
              </button>
            </footer>
          </form>
        </Modal>
      )}
    </aside>
  )
}

type ImportProps = {
  file?: File
  sub?: File
  job?: Job
  project: string
  projects: string[]
  config?: Config
  accept: (j: Job) => void
  close: () => void
}
export function ImportDialog({ file, sub, job, project, projects, config, accept, close }: ImportProps) {
  const t = useT()
  const [name, setName] = useState(project)
  const [subtitle, setSubtitle] = useState(sub)
  const [online, setOnline] = useState(false)
  const [openVerify, setOpenVerify] = useState(false)
  const [cloud, setCloud] = useState(false)
  const [landmarks, setLandmarks] = useState(false)
  const [mode, setMode] = useState<Mode>('local')
  const [quote, setQuote] = useState<Quote>()
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [progress, setProgress] = useState(0)
  const paid = mode !== 'local'
  const quoting = paid && !quote
  const modes = config?.modes ?? [{ id: 'local', label: 'Local', available: true, reason: '', model: '' }]
  const spec = modes.find((m) => m.id === mode)
  const valid = Boolean(
    file
      ? name.trim() &&
          (!(cloud || landmarks) || (!paid && config?.colab_available)) &&
          (!paid || (subtitle && spec?.available && (quoting || consent)))
      : job && subtitle,
  )
  function reset() {
    setQuote(undefined)
    setConsent(false)
    setError('')
  }
  async function run() {
    if (!valid || busy) return
    const form = new FormData()
    try {
      setBusy(true)
      setError('')
      setProgress(0)
      if (subtitle) form.append('subtitles', subtitle)
      if (!file && job) {
        const updated = await api<Job>('/jobs/' + job.id + '/subtitles', { method: 'POST', body: form })
        accept(updated)
        return
      }
      form.append('mode', mode)
      if (quoting) {
        setQuote(await api<Quote>('/quote', { method: 'POST', body: form }))
        return
      }
      form.append('file', file!)
      form.append('project', name.trim())
      form.append('online', String(online))
      form.append('open_verify', String(openVerify))
      form.append('transcribe', String(!paid && cloud && !subtitle))
      form.append('landmarks', String(!paid && landmarks))
      if (paid && quote && consent) form.append('confirm_cost', quote.token)
      const value = await new Promise<Job>((resolve, reject) => {
        const xhr = new XMLHttpRequest()
        xhr.open('POST', '/api/jobs')
        xhr.responseType = 'json'
        xhr.upload.onprogress = (e) => {
          if (e.lengthComputable) setProgress(Math.round((100 * e.loaded) / e.total))
        }
        xhr.onload = () => {
          const detail = xhr.response?.detail
          if (xhr.status >= 200 && xhr.status < 300 && xhr.response?.id) resolve(xhr.response)
          else
            reject(
              new Error(
                typeof detail === 'string'
                  ? detail
                  : Array.isArray(detail)
                    ? detail.map((d) => d.msg).join(', ')
                    : 'HTTP ' + xhr.status,
              ),
            )
        }
        xhr.onerror = () => reject(new Error(t('上传中断，请重试', 'Upload failed. Try again.')))
        xhr.send(form)
      })
      accept(value)
    } catch (e) {
      reset()
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Modal
      title={file ? t('新建视频分析', 'Analyze video') : t('导入时间轴字幕', 'Import timed transcript')}
      onClose={close}
      locked={busy}
    >
      <form
        className={file ? 'form new-job' : 'form'}
        onSubmit={(e) => {
          e.preventDefault()
          run()
        }}
      >
        <fieldset disabled={busy}>
          <div className="file-summary">
            <FileVideo2 />
            {file?.name || job?.name}
            <code>{file && pretty(file.size / 1048576, ' MB')}</code>
          </div>
          {file && (
            <label className="project-field">
              {t('所属项目', 'Project')}
              <input
                data-testid="project-name"
                required
                list="project-list"
                value={name}
                maxLength={80}
                onChange={(e) => setName(e.target.value)}
              />
              <datalist id="project-list">
                {projects.map((p) => (
                  <option key={p} value={p} />
                ))}
              </datalist>
            </label>
          )}
          <div className="transcript-field">
            <div className="row between">
              <b>{t('字幕或转写文件', 'Timed transcript')}</b>
              <a href="/api/transcription" target="_blank" rel="noopener noreferrer">
                <Languages size={14} />
                {t('转写指南', 'Transcription guide')}
              </a>
            </div>
            <div className="subtitle-field">
              <label>
                {subtitle ? <Check /> : <CirclePlus />}
                <span>{subtitle?.name || t('添加 SRT、VTT 或 JSON 字幕', 'Add SRT, VTT or JSON')}</span>
                <input
                  type="file"
                  data-testid="subtitle-file"
                  hidden
                  accept={textFormats}
                  onChange={(e) => {
                    if (e.target.files?.[0]) {
                      setCloud(false)
                      setSubtitle(e.target.files[0])
                      reset()
                    }
                    e.target.value = ''
                  }}
                />
              </label>
              {subtitle && file && (
                <IconButton
                  label={t('移除字幕', 'Remove transcript')}
                  onClick={() => {
                    setSubtitle(undefined)
                    setMode('local')
                    reset()
                  }}
                >
                  <X />
                </IconButton>
              )}
            </div>
            {!subtitle && (
              <small>
                {t(
                  '无字幕或转写时仅分析画面和声音，可稍后补充字幕。',
                  'Without timed text or transcription, only image and audio metrics are available. You can add subtitles later.',
                )}
              </small>
            )}
          </div>
          {file ? (
            <>
              <div className="mode-field">
                <b>{t('分析模式', 'Analysis mode')}</b>
                <div className="mode-row">
                  {modes.map((m) => (
                    <button
                      type="button"
                      key={m.id}
                      aria-pressed={m.id === mode}
                      title={m.reason || m.model}
                      disabled={!m.available}
                      onClick={() => {
                        if (m.id !== 'local') {
                          setCloud(false)
                          setLandmarks(false)
                        }
                        setMode(m.id as Mode)
                        reset()
                      }}
                    >
                      {m.id === 'local'
                        ? t('本机分析', 'Local')
                        : m.id === 'astra'
                          ? 'GPT-6.3 Astra'
                          : m.id === 'gemini'
                            ? 'Gemini Flash'
                            : t('自定义模型', 'Custom')}
                      {!m.available && <LockKeyhole size={12} />}
                    </button>
                  ))}
                </div>
                {paid && (
                  <small>
                    {subtitle
                      ? t(
                          '先在本机估价，确认后仅将字幕文本发送给选定的模型服务。',
                          'A local estimate precedes consent to send transcript text to the selected provider.',
                        )
                      : t(
                          '付费模型需要时间轴字幕，便于提交前估算费用。',
                          'Paid models require timed text for the cost estimate.',
                        )}
                  </small>
                )}
              </div>
              {!paid && (
                <div className="cloud-options">
                  <div className="row between">
                    <b>Google Colab · {t('可选增强', 'Optional processing')}</b>
                    <small>{config?.colab_available ? 'T4' : t('未连接', 'Unavailable')}</small>
                  </div>
                  {!subtitle && (
                    <label className="option">
                      <input
                        type="checkbox"
                        data-testid="transcribe"
                        disabled={!config?.colab_available}
                        checked={cloud}
                        onChange={(e) => setCloud(e.target.checked)}
                      />
                      <span>
                        <b>
                          <Cloud />
                          {t(
                            '授权向 Google Colab 发送音频进行转写',
                            'Send audio to Google Colab for transcription',
                          )}
                        </b>
                      </span>
                    </label>
                  )}
                  <label className="option">
                    <input
                      type="checkbox"
                      data-testid="landmarks"
                      disabled={!config?.colab_available}
                      checked={landmarks}
                      onChange={(e) => setLandmarks(e.target.checked)}
                    />
                    <span>
                      <b>
                        <ScanFace />
                        {t('授权向 Google Colab 发送视频画面', 'Send video imagery to Google Colab')}
                      </b>
                      <small>
                        {t(
                          'MediaPipe 将提取面部和身体关键点。上传的无声画面最长边不超过 640 像素，最多 1,200 帧，仍可能识别出人物。',
                          'MediaPipe extracts face and body landmarks from silent video, up to 640 px on the long edge and 1,200 frames. People may still be identifiable.',
                        )}
                      </small>
                    </span>
                  </label>
                  <small className="billing">
                    {t(
                      'T4 约 1.07–1.32 CU / 小时，短任务预计 0.1–0.5 CU，按实际用量计费。',
                      'T4 costs about 1.07–1.32 CU/hr. Short jobs may use 0.1–0.5 CU. Actual usage varies.',
                    )}
                  </small>
                </div>
              )}
              <label className="option">
                <input
                  type="checkbox"
                  data-testid="online"
                  checked={online}
                  onChange={(e) => setOnline(e.target.checked)}
                />
                <span>
                  <b>
                    <Globe />
                    {t('联网核查世界银行数据', 'Check against World Bank data')}
                  </b>
                  <small>
                    {t(
                      '下载世界银行数据并在本机比对，不发送原话或实体名称。',
                      'Fetch World Bank datasets and compare locally without sending transcript text.',
                    )}
                  </small>
                </span>
              </label>
              <label className="option">
                <input
                  type="checkbox"
                  data-testid="open-verify"
                  checked={openVerify}
                  onChange={(e) => setOpenVerify(e.target.checked)}
                />
                <span>
                  <b>
                    <Globe />
                    {t('公开百科实体核查 (Wikipedia)', 'Public reference check (Wikipedia)')}
                  </b>
                  <small>
                    {t(
                      '检索公开演讲提及的实体与背景记录（仅限公开素材，勿用于私有涉密视频）。',
                      'Look up public entities mentioned in public speeches/interviews. Do not enable for confidential footage.',
                    )}
                  </small>
                </span>
              </label>
              {paid && quote && (
                <label className="option cost">
                  <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
                  <span>
                    <b>
                      {quote.model} · {t('估算上限', 'Estimate up to')} ${quote.usd_max.toFixed(5)} USD
                    </b>
                    <small>
                      {t(
                        '我同意将字幕文本发送至 ' + quote.host + ' 并承担模型使用费。',
                        'I agree to send the transcript to ' + quote.host + ' and pay model usage charges.',
                      )}
                    </small>
                  </span>
                </label>
              )}
            </>
          ) : (
            <small>
              {t(
                '替换字幕后将重新分析，不会调用付费服务。',
                'The transcript will be replaced and analyzed without paid services.',
              )}
              {job?.online && t('保留原有的世界银行联网核查设置。', ' World Bank checks remain enabled.')}
            </small>
          )}
        </fieldset>
        {error && (
          <div role="alert" className="warning">
            {error}
          </div>
        )}
        <footer>
          <button type="button" disabled={busy} onClick={close}>
            {t('取消', 'Cancel')}
          </button>
          <button data-testid="start-analysis" className="primary" disabled={!valid || busy}>
            {busy ? <LoaderCircle className="spin" /> : <Upload />}
            {busy
              ? file && !quoting
                ? progress + '%'
                : t('处理中', 'Working')
              : quoting
                ? t('估算费用', 'Estimate cost')
                : file
                  ? cloud || landmarks
                    ? t('授权并开始分析', 'Authorize and analyze')
                    : t('开始分析', 'Start analysis')
                  : t('更新字幕', 'Update transcript')}
          </button>
        </footer>
      </form>
    </Modal>
  )
}

export function UrlImportDialog({
  project,
  projects,
  config,
  accept,
  close,
}: {
  project: string
  projects: string[]
  config?: Config
  accept: (j: Job) => void
  close: () => void
}) {
  const t = useT()
  const [url, setUrl] = useState('')
  const [name, setName] = useState(project)
  const [online, setOnline] = useState(true)
  const [openVerify, setOpenVerify] = useState(true)
  const [transcribe, setTranscribe] = useState(false)
  const [landmarks, setLandmarks] = useState(false)
  const [fetchSubs, setFetchSubs] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function submit() {
    if (!url.trim() || busy) return
    setBusy(true)
    setError('')
    try {
      const created = await api<Job>('/jobs/url', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url: url.trim(),
          project: name.trim() || defaultProject,
          online,
          open_verify: openVerify,
          transcribe: transcribe && !fetchSubs,
          landmarks,
          fetch_subtitles: fetchSubs && !transcribe,
        }),
      })
      accept(created)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Modal title={t('从公开链接导入视频', 'Import public video URL')} onClose={close} locked={busy}>
      <form
        className="form new-job"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <fieldset disabled={busy}>
          <label>
            {t('公开视频 HTTPS 链接（YouTube / X / Bilibili 等）', 'Public HTTPS video URL')}
            <input
              type="text"
              required
              autoFocus
              data-testid="url-input"
              placeholder="https://www.youtube.com/watch?v=..."
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          </label>
          <label className="project-field">
            {t('所属项目', 'Project')}
            <input
              required
              list="url-project-list"
              value={name}
              maxLength={80}
              onChange={(e) => setName(e.target.value)}
            />
            <datalist id="url-project-list">
              {projects.map((p) => (
                <option key={p} value={p} />
              ))}
            </datalist>
          </label>
          <label className="option">
            <input
              type="checkbox"
              checked={fetchSubs}
              onChange={(e) => {
                setFetchSubs(e.target.checked)
                if (e.target.checked) setTranscribe(false)
              }}
            />
            <span>
              <b>{t('自动获取平台字幕（推荐）', 'Fetch platform captions if available')}</b>
              <small>{t('优先使用平台时间轴字幕，免去额外云端转写费用。', 'Prefer platform captions when available.')}</small>
            </span>
          </label>
          {config?.colab_available && (
            <>
              <label className="option">
                <input
                  type="checkbox"
                  checked={transcribe}
                  onChange={(e) => {
                    setTranscribe(e.target.checked)
                    if (e.target.checked) setFetchSubs(false)
                  }}
                />
                <span>
                  <b>
                    <Cloud />
                    {t('使用 Google Colab Whisper 转写', 'Transcribe with Google Colab Whisper')}
                  </b>
                </span>
              </label>
              <label className="option">
                <input type="checkbox" checked={landmarks} onChange={(e) => setLandmarks(e.target.checked)} />
                <span>
                  <b>
                    <ScanFace />
                    {t('使用 Google Colab MediaPipe 提取面部/姿态关键点', 'Extract MediaPipe face & pose landmarks in Colab')}
                  </b>
                </span>
              </label>
            </>
          )}
          <label className="option">
            <input type="checkbox" checked={online} onChange={(e) => setOnline(e.target.checked)} />
            <span>
              <b>
                <Globe />
                {t('世界银行结构化核查', 'World Bank structured checks')}
              </b>
            </span>
          </label>
          <label className="option">
            <input type="checkbox" checked={openVerify} onChange={(e) => setOpenVerify(e.target.checked)} />
            <span>
              <b>
                <Globe />
                {t('Wikipedia 公开百科核查', 'Wikipedia public reference checks')}
              </b>
            </span>
          </label>
          {!config?.url_import_available && (
            <div className="warning">
              {t('本机未检测到 yt-dlp，请先在项目环境中安装 yt-dlp。', 'yt-dlp is not installed on this machine.')}
            </div>
          )}
        </fieldset>
        {error && (
          <div role="alert" className="warning">
            {error}
          </div>
        )}
        <footer>
          <button type="button" disabled={busy} onClick={close}>
            {t('取消', 'Cancel')}
          </button>
          <button
            className="primary"
            data-testid="submit-url"
            disabled={!url.trim() || busy || !config?.url_import_available}
          >
            {busy ? <LoaderCircle className="spin" /> : <Link2 size={16} />}
            {busy ? t('正在下载并入队…', 'Downloading…') : t('下载并开始分析', 'Download and analyze')}
          </button>
        </footer>
      </form>
    </Modal>
  )
}

export function SettingsDialog({ config, close }: { config?: Config; close: () => void }) {
  const t = useT()
  return (
    <Modal title={t('运行设置', 'Runtime settings')} onClose={close}>
      <div className="form">
        <p>
          {t(
            '每次导入可单独设置模式和联网权限。API 密钥仅由服务器从环境中读取。',
            'Choose a mode and network permissions at import. API keys are read by the server from its environment.',
          )}
        </p>
        {config?.modes.map((m) => (
          <div className="model" key={m.id}>
            <div className="row between">
              <b>
                {m.id === 'local'
                  ? t('本机分析', 'Local')
                  : m.id === 'custom'
                    ? t('自定义模型', 'Custom')
                    : m.label}
              </b>
              {m.available ? (
                <span className="supported">
                  <BadgeCheck size={15} />
                  {t('可用', 'Available')}
                </span>
              ) : (
                <span>
                  <CircleX size={15} />
                  {t('不可用', 'Unavailable')}
                </span>
              )}
            </div>
            <code>
              {m.model}
              {m.host && ' · ' + m.host}
            </code>
            <p>{m.reason}</p>
          </div>
        ))}
        <a href="/api/transcription" target="_blank" rel="noopener noreferrer">
          <Languages size={16} />
          {t('查看转写与字幕指南', 'Transcription and subtitle guide')}
        </a>
      </div>
    </Modal>
  )
}
