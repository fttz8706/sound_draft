import { lazy, Suspense, useEffect, useState } from 'react'

import { AnimatePresence, motion } from 'motion/react'
import {
  ArrowRight,
  AudioLines,
  Check,
  CircleAlert,
  Copy,
  Download,
  Ellipsis,
  ExternalLink,
  FileText,
  Headphones,
  LoaderCircle,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  UserMinus,
  Clock3,
} from 'lucide-react'
import {
  api,
  date,
  duration,
  episodeUrl,
  modelName,
  phaseNames,
  podcastUrl,
  type Catalog,
  type Doc,
  type Episode,
  type Mode,
  type Podcast,
  type Source,
  type Task,
} from './api'
import { Cover, Menu, Modal, SearchField } from './ui'
import type { ReactNode } from 'react'

const ReactMarkdown = lazy(() => import('react-markdown'))

type Actions = {
  start: (src: Source, mode: Mode) => void
  read: (id: string) => void
  busy: boolean
  error: (s: string) => void
}

export function Feed({
  podcasts,
  current,
  select,
  add,
  remove,
  tasks,
  busy,
  start,
  read,
  error,
}: Actions & {
  podcasts: Podcast[]
  current: string
  select: (pid: string) => void
  add: (url?: string) => void
  remove: (podcast: Podcast) => void
  tasks: Task[]
}) {
  const [query, search] = useState('')
  const [catalog, set] = useState<Catalog>()
  const [count, more] = useState(20)
  const [failure, failed] = useState('')
  const [loading, load] = useState(false)
  const [version, reload] = useState(0)
  const podcast = podcasts.find((p) => p.id === current)
  useEffect(() => {
    let live = true
    const controller = new AbortController()
    async function fetchList() {
      failed('')
      load(true)
      if (!version) set(undefined)
      try {
        if (!current) {
          const episodes = await api<Episode[]>('/featured.json', undefined, controller.signal)
          if (live) set({ episodes, complete: true, total: episodes.length, expanded: true, fetched: 0 })
        } else {
          const base = '/api/podcasts/' + current + '/episodes'
          const data = await api<Catalog>(
            base + (version ? '?full=true&refresh=true' : ''),
            undefined,
            controller.signal,
          )
          if (!live) return
          set(data)
          if ((!data.complete && !data.expanded) || Date.now() - data.fetched > 3_600_000) {
            const all = await api<Catalog>(base + '?full=true&refresh=true', undefined, controller.signal)
            if (live) set(all)
          }
        }
      } catch (e) {
        if (live) failed((e as Error).message)
      } finally {
        if (live) load(false)
      }
    }
    fetchList()
    return () => {
      live = false
      controller.abort()
    }
  }, [current, version])

  const filtered =
    catalog?.episodes.filter((e) =>
      (e.title + ' ' + e.podcast_title).toLowerCase().includes(query.trim().toLowerCase()),
    ) || []
  const opts = [
    { id: '', label: '精选单集', icon: <Headphones /> },
    ...podcasts.map((p) => ({ id: p.id, label: p.title, icon: <Cover src={p.cover} /> })),
    { id: 'add', label: '添加关注', icon: <Plus /> },
  ]
  return (
    <section className="feed">
      <div className="toolbar">
        <div className="feed-title">
          <h2>播客单集</h2>
          <Menu
            label="切换播客"
            value={current}
            trigger={<span>{podcast?.title ?? '精选单集'}</span>}
            options={opts}
            onSelect={(id) => (id === 'add' ? add() : select(id))}
          />
        </div>
        <div className="tool-actions">
          <SearchField
            value={query}
            onChange={(q) => {
              search(q)
              more(20)
            }}
          />
          <button className="outline" onClick={() => add()}>
            <Plus />
            添加关注
          </button>
        </div>
      </div>
      {podcast && (
        <div className="catalog-note">
          <span>
            {loading ? <LoaderCircle className="spin" /> : null}
            {catalog
              ? '已加载 ' +
                catalog.episodes.length +
                ' / ' +
                (catalog.total || catalog.episodes.length) +
                ' 集'
              : ''}
            {loading ? ' 正在读取公开单集…' : catalog && !catalog.complete ? ' · 仅可获取部分公开单集' : ''}
          </span>
          <button
            className="icon"
            title="刷新单集"
            aria-label="刷新单集"
            disabled={loading}
            onClick={() => reload(version + 1)}
          >
            <RefreshCw />
          </button>
          <button className="text-btn" onClick={() => remove(podcast)}>
            <UserMinus />
            取消关注
          </button>
        </div>
      )}
      {failure && (
        <div className="inline-error">
          {failure}{' '}
          <button className="text-btn" onClick={() => reload(version + 1)}>
            重试
          </button>
        </div>
      )}
      <div className="rows">
        {filtered.slice(0, count).map((e) => {
          const followed = podcasts.some((p) => p.id === e.podcast_id)
          const src = current ? { podcast_id: current, episode_id: e.id } : { url: episodeUrl(e) }
          const existing = tasks.find((t) => t.episode?.id === e.id && t.has_raw && t.status !== 'running')
          const running = tasks.find((t) => t.episode?.id === e.id && t.status === 'running')
          return (
            <div className="row" key={e.id}>
              <Cover src={e.cover} />
              <div className="detail">
                <h3>
                  {episodeUrl(e) ? (
                    <a href={episodeUrl(e)} target="_blank" rel="noreferrer">
                      {e.title}
                    </a>
                  ) : (
                    e.title
                  )}
                </h3>
                <div className="meta">
                  <span>{e.podcast_title}</span>
                  {e.duration > 0 && (
                    <>
                      <i />
                      <span>
                        <Clock3 />
                        {duration(e.duration)}
                      </span>
                    </>
                  )}
                  {e.published && (
                    <>
                      <i />
                      <span>{date(e.published)}</span>
                    </>
                  )}
                </div>
              </div>
              <div className="row-buttons">
                <button
                  className="outline transcribe"
                  disabled={!!running || (!existing && busy)}
                  onClick={() => (existing ? read(existing.id) : start(src, 'raw'))}
                >
                  {running ? (
                    <>
                      <LoaderCircle className="spin" />
                      处理中
                    </>
                  ) : existing ? (
                    <>
                      <FileText />
                      查看
                    </>
                  ) : (
                    <>
                      <AudioLines />
                      转录
                    </>
                  )}
                </button>
                <Menu
                  label={'更多选项 · ' + e.podcast_title}
                  className="more"
                  side="right"
                  trigger={<Ellipsis />}
                  options={[
                    { id: 'script', label: '获取演讲稿', icon: <Sparkles /> },
                    ...(!followed ? [{ id: 'add', label: '关注该播客', icon: <Plus /> }] : []),
                    ...(existing ? [{ id: 'again', label: '重新转录', icon: <RefreshCw /> }] : []),
                    ...(episodeUrl(e) ? [{ id: 'open', label: '打开单集页面', icon: <ExternalLink /> }] : []),
                  ]}
                  onSelect={(action) => {
                    if (action === 'add') return add(podcastUrl(e.podcast_id))
                    if (action === 'open') return window.open(episodeUrl(e), '_blank', 'noopener,noreferrer')
                    if (busy) return error('请先等待当前任务完成。')
                    if (action === 'again') return start(src, 'raw')
                    start(existing ? { source_id: existing.id } : src, 'script')
                  }}
                />
              </div>
            </div>
          )
        })}
        {!filtered.length && !failure && (
          <div className="empty">
            {loading || !catalog ? <LoaderCircle className="spin" /> : '未找到匹配的单集'}
          </div>
        )}
      </div>
      {filtered.length > count && (
        <button className="outline load" onClick={() => more(count + 40)}>
          加载更多单集
        </button>
      )}
    </section>
  )
}

export function Following({
  podcasts,
  select,
  remove,
  add,
}: {
  podcasts: Podcast[]
  select: (id: string) => void
  remove: (p: Podcast) => void
  add: () => void
}) {
  return (
    <section>
      <div className="toolbar">
        <h2>我的关注</h2>
        <button className="solid" onClick={add}>
          <Plus />
          添加关注
        </button>
      </div>
      <div className="rows">
        {podcasts.map((p) => (
          <div className="row" key={p.id}>
            <Cover src={p.cover} />
            <button className="detail" onClick={() => select(p.id)}>
              <h3>{p.title}</h3>
              <div className="meta">
                {p.author} · {p.episode_count} 集
              </div>
            </button>
            <button className="outline" onClick={() => select(p.id)}>
              查看单集
              <ArrowRight />
            </button>
            <button className="icon" title="取消关注" aria-label="取消关注" onClick={() => remove(p)}>
              <UserMinus />
            </button>
          </div>
        ))}
        {!podcasts.length && (
          <div className="empty">
            <Headphones />
            添加关注后，就可以在工作台按播客选择单集。
          </div>
        )}
      </div>
    </section>
  )
}

export function Progress({
  task,
  cancel,
  stopping,
  read,
}: {
  task: Task
  cancel: () => void
  stopping: boolean
  read: () => void
}) {
  return (
    <motion.div className="progress" initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }}>
      <div className="between">
        <h3>{task.episode?.title || '正在读取单集信息'}</h3>
        {task.has_raw && (
          <button className="text-btn" onClick={read}>
            查看原稿
          </button>
        )}
        <button className="text-btn" disabled={stopping} onClick={cancel}>
          {stopping ? '正在取消…' : '取消任务'}
        </button>
      </div>
      <div className="steps">
        {Object.entries(phaseNames)
          .slice(0, task.mode === 'raw' ? 3 : 4)
          .map(([id, name], index) => {
            const active = task.phase === id
            const done = index < Object.keys(phaseNames).indexOf(task.phase)
            return (
              <div key={id} className={active ? 'current' : done ? 'done' : ''}>
                <div className="bar">
                  <div
                    className={active && !task.progress ? 'glow' : ''}
                    style={{ width: (done ? 100 : active ? task.progress : 0) + '%' }}
                  />
                </div>
                <span>
                  {done ? <Check /> : active ? <LoaderCircle className="spin" /> : null}
                  {name}
                  {active && task.progress ? ' ' + task.progress + '%' : ''}
                </span>
              </div>
            )
          })}
      </div>
    </motion.div>
  )
}

export function History({
  tasks,
  read,
  remove,
}: {
  tasks: Task[]
  read: (id: string) => void
  remove: (t: Task) => void
}) {
  const [query, set] = useState('')
  const matches = tasks.filter(
    (t) =>
      t.status !== 'running' &&
      (t.episode?.title + ' ' + t.episode?.podcast_title + ' ' + t.url)
        .toLowerCase()
        .includes(query.toLowerCase()),
  )
  return (
    <section>
      <div className="toolbar">
        <h2>稿件库</h2>
        <SearchField value={query} onChange={set} />
      </div>
      <div className="rows">
        {matches.map((t) => (
          <div className="row" key={t.id}>
            <Cover src={t.episode?.cover} />
            <button className="detail" onClick={() => read(t.id)}>
              <h3>{t.episode?.title || t.url}</h3>
              <div className="meta">
                {t.episode?.podcast_title} · {date(t.updated)} ·{' '}
                {t.has_script ? modelName(t.model) : 'Whisper'}
              </div>
            </button>
            <button className="outline" onClick={() => read(t.id)}>
              {t.status === 'failed'
                ? '处理失败'
                : t.status === 'canceled'
                  ? '已取消'
                  : t.has_script
                    ? '演讲稿'
                    : '原稿'}
              <ArrowRight />
            </button>
            <button className="icon" aria-label="删除" onClick={() => remove(t)}>
              <Trash2 />
            </button>
          </div>
        ))}
        {!matches.length && (
          <div className="empty">
            <FileText />
            {query ? '未找到匹配的稿件' : '还没有稿件，转录结果会自动保存在这里。'}
          </div>
        )}
      </div>
    </section>
  )
}

export function Reader({
  doc,
  close,
  controls,
  busy,
  start,
  error,
}: Actions & { doc: Doc; close: () => void; controls: ReactNode }) {
  const [mode, setMode] = useState<Mode>(doc.has_script ? 'script' : 'raw')
  const [copied, copy] = useState(false)
  const title = doc.episode?.title || doc.url
  const text = doc[mode]
  function download() {
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }))
    a.download = title.slice(0, 80).replace(/[\\/:*?"<>|]/g, '_') + (mode === 'script' ? '.md' : '.txt')
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 500)
  }
  return (
    <Modal title={doc.has_raw ? '阅读稿件' : '任务详情'} close={close} wide={doc.has_raw}>
      <h2 className="doc-title">{title}</h2>
      {doc.episode && (
        <div className="meta">
          {doc.episode.podcast_title} · {duration(doc.episode.duration)}
          {doc.has_script && ' · ' + modelName(doc.model)}
        </div>
      )}
      {doc.error && (
        <p className="inline-error">
          <CircleAlert />
          {doc.error}
        </p>
      )}
      {doc.status === 'canceled' && <p>任务已取消</p>}
      {doc.has_raw && (
        <>
          <div className="read-tools">
            <div className="segmented">
              {doc.has_script && (
                <button className={mode === 'script' ? 'chosen' : ''} onClick={() => setMode('script')}>
                  演讲稿
                </button>
              )}
              <button className={mode === 'raw' ? 'chosen' : ''} onClick={() => setMode('raw')}>
                转录原稿
              </button>
            </div>
            <button
              className="icon"
              title="复制全文"
              aria-label="复制全文"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(text)
                  copy(true)
                  setTimeout(() => copy(false), 1500)
                } catch {
                  error('复制失败，请手动选择文本复制。')
                }
              }}
            >
              {copied ? <Check /> : <Copy />}
            </button>
            <button className="icon" aria-label="下载稿件" title="下载稿件" onClick={download}>
              <Download />
            </button>
          </div>
          <AnimatePresence mode="wait">
            <motion.article
              key={mode}
              initial={{ opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.14 }}
            >
              {mode === 'raw' ? (
                <div className="raw">{text}</div>
              ) : (
                <Suspense fallback={<div className="raw">{text}</div>}>
                  <ReactMarkdown
                    skipHtml
                    allowedElements={[
                      'p',
                      'strong',
                      'em',
                      'h1',
                      'h2',
                      'h3',
                      'ul',
                      'ol',
                      'li',
                      'blockquote',
                      'br',
                    ]}
                    unwrapDisallowed
                  >
                    {text}
                  </ReactMarkdown>
                </Suspense>
              )}
            </motion.article>
          </AnimatePresence>
        </>
      )}
      {doc.status !== 'running' && (
        <div className="read-actions">
          {(doc.has_raw || doc.mode === 'script') && controls}
          <button
            className="solid"
            disabled={busy}
            onClick={() => start({ source_id: doc.id }, doc.has_raw ? 'script' : doc.mode)}
          >
            <Sparkles />
            {doc.has_script ? '重新润色' : doc.has_raw ? '获取演讲稿' : '重试'}
          </button>
        </div>
      )}
    </Modal>
  )
}
