import { useEffect, useRef, useState, type ReactNode } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import {
  AudioLines,
  Brain,
  Check,
  ChevronDown,
  CircleCheck,
  CircleDashed,
  Clipboard,
  Link2,
  Search,
  X,
} from 'lucide-react'
import { effortLabels, modelName, type Settings } from './api'

export function Modal({
  title,
  close,
  children,
  wide = false,
}: {
  title: string
  close: () => void
  children: ReactNode
  wide?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const node = ref.current!
    node.showModal()
    return () => node.close()
  }, [])
  return (
    <dialog
      className={wide ? 'reader' : ''}
      ref={ref}
      aria-label={title}
      onCancel={close}
      onClick={(e) => {
        if (e.target === e.currentTarget) close()
      }}
    >
      <div className="modal-inner">
        <div className="modal-header">
          <h2>{title}</h2>
          <button aria-label="关闭" className="icon" onClick={close}>
            <X />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  )
}

type Option = { id: string; label: string; icon?: ReactNode; danger?: boolean }
export function Menu({
  label,
  trigger,
  options,
  onSelect,
  value,
  side = '',
  className = '',
}: {
  label: string
  trigger: ReactNode
  options: Option[]
  onSelect: (id: string) => void
  value?: string
  side?: 'right' | ''
  className?: string
}) {
  const [open, set] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  const [above, flip] = useState(false)
  useEffect(() => {
    if (!open) return
    function outside(e: Event) {
      if (!ref.current?.contains(e.target as Node)) set(false)
    }
    document.addEventListener('pointerdown', outside)
    document.addEventListener('focusin', outside)
    return () => {
      document.removeEventListener('pointerdown', outside)
      document.removeEventListener('focusin', outside)
    }
  }, [open])
  return (
    <div
      ref={ref}
      className={'menu ' + className}
      onKeyDown={(e) => {
        if (e.key === 'Escape' && open) {
          e.preventDefault()
          set(false)
          ref.current?.querySelector('button')?.focus()
        }
        if (open && ['ArrowDown', 'ArrowUp'].includes(e.key)) {
          e.preventDefault()
          const items = [...ref.current!.querySelectorAll('button')]
          const step = e.key === 'ArrowDown' ? 1 : -1
          items[(items.indexOf(e.target as HTMLButtonElement) + step + items.length) % items.length].focus()
        }
      }}
    >
      <button
        className="menu-trigger"
        type="button"
        aria-label={label}
        aria-expanded={open}
        onClick={(e) => {
          const rect = e.currentTarget.getBoundingClientRect()
          flip(
            rect.bottom + Math.min(290, options.length * 43 + 20) > innerHeight &&
              rect.top > innerHeight - rect.bottom,
          )
          set(!open)
        }}
      >
        {trigger}
        {value !== undefined && <ChevronDown className="arrow" />}
      </button>
      <AnimatePresence>
        {open && (
          <motion.div
            className={'options ' + side + (above ? ' above' : '')}
            initial={{ opacity: 0, y: above ? 5 : -5, scale: 0.985 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, scale: 0.98 }}
            transition={{ duration: 0.14 }}
          >
            {options.map((o) => (
              <button
                type="button"
                key={o.id}
                className={o.id === value ? 'selected' : o.danger ? 'danger' : ''}
                onClick={() => {
                  set(false)
                  onSelect(o.id)
                }}
              >
                {o.icon}
                <span>{o.label}</span>
                {o.id === value && <Check size={15} />}
              </button>
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

export function Cover({ src }: { src?: string }) {
  const [failed, set] = useState('')
  return src && src !== failed ? (
    <img
      alt=""
      className="cover"
      loading="lazy"
      referrerPolicy="no-referrer"
      src={src}
      onError={() => set(src)}
    />
  ) : (
    <span className="cover fallback">
      <AudioLines />
    </span>
  )
}

export function SearchField({ value, onChange }: { value: string; onChange: (s: string) => void }) {
  return (
    <label className="search">
      <Search />
      <input
        type="search"
        placeholder="搜索单集"
        aria-label="搜索单集"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
    </label>
  )
}

export function LinkField({
  value,
  onChange,
  placeholder,
  error,
  focus = false,
  extra,
}: {
  value: string
  onChange: (s: string) => void
  placeholder: string
  error: (message: string) => void
  focus?: boolean
  extra?: ReactNode
}) {
  const ref = useRef<HTMLInputElement>(null)
  return (
    <div className="link-field">
      <Link2 className="chain" />
      <input
        ref={ref}
        autoFocus={focus}
        type="text"
        autoComplete="off"
        value={value}
        placeholder={placeholder}
        aria-label={placeholder}
        onChange={(e) => onChange(e.target.value)}
      />
      {extra}
      <button
        className="icon"
        type="button"
        title={value ? '清空链接' : '粘贴链接'}
        aria-label={value ? '清空链接' : '粘贴链接'}
        onClick={async () => {
          ref.current?.focus()
          if (value) return onChange('')
          try {
            onChange(await navigator.clipboard.readText())
          } catch {
            error('无法读取剪贴板，请在输入框中手动粘贴。')
          }
        }}
      >
        {value ? <X /> : <Clipboard />}
      </button>
    </div>
  )
}

function CodexIcon() {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinejoin="round"
      aria-hidden
    >
      {[0, 60, 120, 180, 240, 300].map((n) => (
        <path
          key={n}
          transform={'rotate(' + n + ' 12 12)'}
          d="M7 11V6.8a5.35 5.35 0 0 1 10-2.7L18 6M7 10.5l5-2.9 3.8 2.2"
        />
      ))}
    </svg>
  )
}

export function ModelControls({
  settings,
  model,
  effort,
  change,
}: {
  settings?: Settings
  model: string
  effort: string
  change: (model: string, effort: string) => void
}) {
  const models = settings?.models ?? []
  const levels = models.find((m) => m.id === model)?.efforts ?? []
  return (
    <div className="controls">
      <Menu
        label="选择 Codex 模型"
        value={model}
        trigger={
          <>
            <CodexIcon />
            <span>{modelName(model) || 'Codex'}</span>
          </>
        }
        options={models.map((m) => ({ id: m.id, label: modelName(m.id) }))}
        onSelect={(id) => {
          const choices = models.find((m) => m.id === id)!.efforts
          change(id, choices.includes(effort) ? effort : choices[0])
        }}
      />
      <Menu
        label="选择推理强度"
        value={effort}
        trigger={
          <>
            <Brain />
            <span>{effortLabels[effort] ?? effort}推理</span>
          </>
        }
        options={levels.map((id) => ({ id, label: (effortLabels[id] ?? id) + '推理' }))}
        onSelect={(id) => change(model, id)}
      />
    </div>
  )
}

export function Environment({ settings, retry }: { settings?: Settings; retry: () => void }) {
  const rows = [
    ['Whisper', settings?.whisper, '安装 openai-whisper，或指定 WHISPER_BIN。'],
    ['FFmpeg', settings?.ffmpeg, '将 ffmpeg 加入 PATH，或指定 FFMPEG_BIN。'],
    ['Codex CLI', settings?.codex, '安装 Codex CLI，运行 codex login 完成登录。'],
  ] as const
  return (
    <>
      <p className="muted">声稿会调用运行本地服务的电脑上的命令。</p>
      <div className="checks">
        {rows.map(([name, ok, help]) => (
          <div key={name}>
            <div className="between">
              <b>
                {name}
                {name === 'Whisper' && settings?.whisper && ' · ' + settings.whisper_model}
              </b>
              <span className={ok ? 'good' : 'warn'}>
                {ok ? <CircleCheck /> : <CircleDashed />}
                {ok ? '已检测到' : '未检测到'}
              </span>
            </div>
            {!ok && <p>{help}</p>}
          </div>
        ))}
      </div>
      <p className="muted">
        Whisper 在本机转录，稿件保存在本地。润色会把原稿和节目信息交给 Codex
        配置的模型服务，可能产生用量。发言人根据上下文推断，请核对重要内容。
      </p>
      <div className="actions">
        <button className="solid" onClick={retry}>
          重新检测
        </button>
      </div>
    </>
  )
}
