import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { createRoot } from 'react-dom/client'
import { AnimatePresence, MotionConfig, motion } from 'motion/react'
import { BookOpen, Headphones, LayoutGrid, LoaderCircle, Settings2, Sparkles, X } from 'lucide-react'
import { api, type Doc, type Mode, type Podcast, type Source, type State, type Task } from './api'
import { Environment, LinkField, Modal, ModelControls } from './ui'
import { Feed, Following, History, Progress, Reader } from './Library'
import './style.css'

type Page = '工作台' | '我的关注' | '稿件库'
const pages = { 工作台: LayoutGrid, 我的关注: Headphones, 稿件库: BookOpen }
type Overlay = 'settings' | 'add' | { remove: Podcast | Task } | { read: Doc } | null

function App() {
  const [page, go] = useState<Page>('工作台')
  const [pid, choose] = useState('')
  const [state, sync] = useState<State>()
  const [online, connect] = useState(false)
  const [modal, show] = useState<Overlay>(null)
  const [message, toast] = useState('')
  const [url, setUrl] = useState('')
  const [followUrl, setFollowUrl] = useState('')
  const [problem, warn] = useState('')
  const [pending, submit] = useState(false)
  const [saving, save] = useState(false)
  const [stopping, stop] = useState('')
  const [prefs, change] = useState(() => [localStorage.sgModel, localStorage.sgEffort])
  const last = useRef('')
  const seq = useRef(0)
  const { settings, podcasts = [], tasks = [] } = state ?? {}
  const selected = settings?.models.find((m) => m.id === prefs[0])
  const model = selected?.id ?? settings?.default_model ?? ''
  const effort = selected
    ? selected.efforts.includes(prefs[1])
      ? prefs[1]
      : selected.efforts[0]
    : (settings?.default_effort ?? '')
  const active = tasks.find((t) => t.status === 'running')
  const busy = pending || !!active

  function notify(e: unknown) {
    if (e instanceof Error) toast(e.message)
  }
  function navigate(p: Page) {
    go(p)
    window.scrollTo({ top: 0, behavior: 'instant' })
  }
  const read = useCallback(async (id: string) => {
    try {
      show({ read: await api<Doc>('/api/tasks/' + id) })
    } catch (e) {
      notify(e)
    }
  }, [])
  const refresh = useCallback(async () => {
    const n = ++seq.current
    try {
      const next = await api<State>('/api/state')
      if (n !== seq.current) return
      connect(true)
      sync(next)
      const prev = next.tasks.find((t) => t.id === last.current)
      last.current = next.tasks.find((t) => t.status === 'running')?.id ?? ''
      if (prev && prev.status !== 'running') {
        if (prev.status === 'canceled') toast(prev.has_raw ? '已取消，原稿已保存至稿件库' : '任务已取消')
        else {
          const doc = await api<Doc>('/api/tasks/' + prev.id)
          show((existing) =>
            !existing || (typeof existing === 'object' && 'read' in existing && existing.read.id === doc.id)
              ? { read: doc }
              : existing,
          )
        }
      }
      return next
    } catch {
      if (n === seq.current) connect(false)
    }
  }, [])
  useEffect(() => {
    refresh()
    const timer = setInterval(refresh, active ? 1200 : 10000)
    window.addEventListener('focus', refresh)
    return () => {
      clearInterval(timer)
      window.removeEventListener('focus', refresh)
    }
  }, [refresh, active?.id])
  useEffect(() => {
    const timer = setTimeout(() => toast(''), 3200)
    return () => clearTimeout(timer)
  }, [message])

  function select(id: string) {
    choose(id)
    navigate('工作台')
  }
  function add(link = '') {
    warn('')
    setFollowUrl(link)
    show('add')
  }
  function close() {
    if (!saving) show(null)
  }
  async function follow() {
    if (!followUrl.trim()) return warn('请先粘贴小宇宙播客或单集链接。')
    save(true)
    warn('')
    try {
      const p = await api<Podcast>('/api/podcasts', { url: followUrl.trim() })
      await refresh()
      show(null)
      toast('已关注「' + p.title + '」')
      select(p.id)
    } catch (e) {
      warn((e as Error).message)
    } finally {
      save(false)
    }
  }
  async function remove(target: Podcast | Task) {
    save(true)
    try {
      const isPodcast = 'episode_count' in target
      await api('/api/' + (isPodcast ? 'podcasts' : 'tasks') + '/' + target.id, 'DELETE')
      if (isPodcast && pid === target.id) choose('')
      await refresh()
      show(null)
      toast(isPodcast ? '已取消关注' : '稿件已删除')
    } catch (e) {
      notify(e)
    } finally {
      save(false)
    }
  }
  async function start(src: Source, mode: Mode) {
    if (busy) return
    if ('url' in src && !/https?:\/\/(www\.)?xiaoyuzhoufm\.com\/episode\/[0-9a-f]{24}/i.test(src.url)) {
      toast('请粘贴小宇宙单集链接，节目主页链接可用于添加关注。')
      document.querySelector<HTMLInputElement>('.hero input')?.focus()
      return
    }
    const raw = 'source_id' in src && tasks.some((t) => t.id === src.source_id && t.has_raw)
    if (
      !online ||
      (!raw && !(settings?.whisper && settings?.ffmpeg)) ||
      (mode === 'script' && !settings?.codex)
    ) {
      show('settings')
      return
    }
    stop('')
    submit(true)
    try {
      const job = await api<Task>('/api/tasks', { ...src, mode, model, effort })
      last.current = job.id
      if ('url' in src && src.url === url.trim()) setUrl('')
      show(null)
      if (page === '我的关注') go('工作台')
      await refresh()
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (e) {
      notify(e)
      refresh()
    } finally {
      submit(false)
    }
  }
  async function cancel() {
    if (!active) return
    stop(active.id)
    try {
      await api('/api/tasks/' + active.id + '/cancel', {})
      await refresh()
    } catch (e) {
      notify(e)
      stop('')
    }
  }
  const controls = (
    <ModelControls
      settings={settings}
      model={model}
      effort={effort}
      change={(m, e) => {
        localStorage.sgModel = m
        localStorage.sgEffort = e
        change([m, e])
      }}
    />
  )
  const actions = { start, busy, read, error: toast }
  const notice = (
    <AnimatePresence>
      {message && (
        <motion.div
          className="toast"
          role="status"
          initial={{ opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: 10 }}
        >
          {message}
          <button className="icon" onClick={() => toast('')} aria-label="关闭提示">
            <X />
          </button>
        </motion.div>
      )}
    </AnimatePresence>
  )

  return (
    <MotionConfig reducedMotion="user">
      <header>
        <div className="wrap header">
          <button className="brand" onClick={() => navigate('工作台')}>
            <img src="/logo.svg" alt="" />
            声稿
          </button>
          <nav>
            {(Object.keys(pages) as Page[]).map((p) => {
              const Icon = pages[p]
              return (
                <button key={p} aria-current={page === p ? 'page' : undefined} onClick={() => navigate(p)}>
                  <Icon />
                  {p}
                  {page === p && (
                    <motion.span
                      layoutId="underline"
                      transition={{ type: 'spring', stiffness: 430, damping: 35 }}
                    />
                  )}
                </button>
              )
            })}
          </nav>
          <div className="right-tools">
            <button className={'connection ' + (online ? 'on' : '')} onClick={() => show('settings')}>
              <i />
              {online ? '本地服务已连接' : '本地服务未连接'}
            </button>
            <button className="icon" aria-label="设置" title="本地环境设置" onClick={() => show('settings')}>
              <Settings2 />
            </button>
          </div>
        </div>
      </header>
      <main className="wrap">
        {page === '工作台' && (
          <section className="hero">
            <div className="art">
              <img src="/cassette.webp" draggable="false" alt="" />
            </div>
            <div className="studio">
              <h1>
                把播客变成
                <span>
                  演讲稿
                  <svg viewBox="0 0 144 13" preserveAspectRatio="none" aria-hidden>
                    <path
                      d="M2 10 Q62 -2 140 5 M10 12 Q70 3 130 7"
                      stroke="currentColor"
                      strokeWidth="3.5"
                      fill="none"
                      strokeLinecap="round"
                    />
                  </svg>
                </span>
              </h1>
              <p>粘贴小宇宙单集链接，自动转录并润色成易读的对话稿。</p>
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  start({ url: url.trim() }, 'script')
                }}
              >
                <LinkField
                  value={url}
                  onChange={setUrl}
                  placeholder="粘贴小宇宙单集链接…"
                  error={toast}
                  extra={
                    url.trim() && (
                      <button
                        type="button"
                        className="text-btn raw-only"
                        disabled={busy}
                        onClick={() => start({ url: url.trim() }, 'raw')}
                      >
                        仅转录
                      </button>
                    )
                  }
                />
                <div className="choices">
                  {controls}
                  <button
                    className="primary"
                    disabled={busy}
                    onPointerDown={(e) => {
                      const el = e.currentTarget
                      const box = el.getBoundingClientRect()
                      el.style.setProperty('--x', e.clientX - box.left + 'px')
                      el.style.setProperty('--y', e.clientY - box.top + 'px')
                      el.classList.remove('ripple')
                      void el.offsetWidth
                      el.classList.add('ripple')
                    }}
                  >
                    {busy ? <LoaderCircle className="spin" /> : <Sparkles />}
                    {busy ? '处理中' : '获取演讲稿'}
                  </button>
                </div>
              </form>
            </div>
          </section>
        )}
        {active && (
          <Progress
            task={active}
            stopping={stopping === active.id}
            cancel={cancel}
            read={() => read(active.id)}
          />
        )}
        {page === '工作台' && (
          <Feed
            key={pid}
            {...actions}
            tasks={tasks}
            podcasts={podcasts}
            current={pid}
            select={select}
            add={add}
            remove={(p) => show({ remove: p })}
          />
        )}
        {page === '我的关注' && (
          <Following
            podcasts={podcasts}
            select={select}
            add={() => add()}
            remove={(p) => show({ remove: p })}
          />
        )}
        {page === '稿件库' && <History tasks={tasks} read={read} remove={(t) => show({ remove: t })} />}
      </main>
      {modal === 'add' && (
        <Modal title="添加关注" close={close}>
          <form
            onSubmit={(e) => {
              e.preventDefault()
              follow()
            }}
          >
            <p className="muted">粘贴小宇宙的播客主页链接或任意一期单集链接。</p>
            <LinkField
              value={followUrl}
              onChange={setFollowUrl}
              focus
              placeholder="粘贴小宇宙链接…"
              error={warn}
            />
            {problem && (
              <p className="inline-error" role="alert">
                {problem}
              </p>
            )}
            <div className="actions">
              <button type="button" className="outline" onClick={close}>
                取消
              </button>
              <button className="solid" disabled={saving}>
                {saving && <LoaderCircle className="spin" />}确认关注
              </button>
            </div>
          </form>
        </Modal>
      )}
      {modal === 'settings' && (
        <Modal title="本地运行环境" close={close}>
          <Environment
            settings={online ? settings : undefined}
            retry={async () => {
              const next = await refresh()
              toast(next ? '已重新检测本地命令' : '未连接到本地服务，请确认已启动声稿。')
            }}
          />
        </Modal>
      )}
      {modal &&
        typeof modal === 'object' &&
        ('read' in modal ? (
          <Reader
            key={modal.read.id + modal.read.updated}
            doc={modal.read}
            close={close}
            controls={controls}
            {...actions}
          />
        ) : (
          <Modal title={'episode_count' in modal.remove ? '取消关注？' : '删除这份稿件？'} close={close}>
            <p className="muted">
              {'episode_count' in modal.remove
                ? '取消关注「' + modal.remove.title + '」后，已有稿件仍会保留。'
                : '该记录中的原稿和演讲稿将从本地永久删除。'}
            </p>
            <div className="actions">
              <button className="outline" onClick={close}>
                取消
              </button>
              <button className="solid" disabled={saving} onClick={() => remove(modal.remove)}>
                确认
              </button>
            </div>
          </Modal>
        ))}
      {modal ? <DialogNotice>{notice}</DialogNotice> : notice}
    </MotionConfig>
  )
}

function DialogNotice({ children }: { children: React.ReactNode }) {
  const [node, set] = useState<Element | null>(null)
  useEffect(() => {
    set(document.querySelector('dialog'))
  })
  return node && createPortal(children, node)
}

createRoot(document.getElementById('root')!).render(<App />)
