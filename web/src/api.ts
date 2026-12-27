export type Episode = {
  id: string
  title: string
  podcast_id: string
  podcast_title: string
  cover: string
  duration: number
  published: string
  url?: string
}
export type Podcast = { id: string; title: string; author: string; cover: string; episode_count: number }
export type Catalog = {
  episodes: Episode[]
  total: number
  complete: boolean
  expanded: boolean
  fetched: number
}
export type Settings = {
  whisper: boolean
  ffmpeg: boolean
  codex: boolean
  whisper_model: string
  models: { id: string; efforts: string[] }[]
  default_model: string
  default_effort: string
}
export type Mode = 'script' | 'raw'
export type Source = { url: string } | { podcast_id: string; episode_id: string } | { source_id: string }
export type Task = {
  id: string
  status: 'running' | 'done' | 'failed' | 'canceled'
  mode: Mode
  phase: 'resolve' | 'download' | 'transcribe' | 'polish'
  progress: number
  model: string
  effort: string
  episode: Episode | null
  error: string
  url: string
  has_raw: boolean
  has_script: boolean
  updated: number
}
export type Doc = Task & { raw: string; script: string }
export type State = { tasks: Task[]; podcasts: Podcast[]; settings: Settings }

export async function api<T>(url: string, data?: object | 'DELETE', signal?: AbortSignal): Promise<T> {
  const res = await fetch(url, {
    signal,
    method: data === 'DELETE' ? 'DELETE' : data ? 'POST' : 'GET',
    ...(data && data !== 'DELETE'
      ? { body: JSON.stringify(data), headers: { 'Content-Type': 'application/json' } }
      : {}),
  }).catch(() => {
    throw new Error('未连接到本地服务，请确认已启动声稿。')
  })
  const result = await res.json().catch(() => null)
  if (!res.ok || !result)
    throw new Error(typeof result?.detail === 'string' ? result.detail : '读取失败，请重试。')
  return result
}

export const phaseNames = {
  resolve: '解析链接',
  download: '下载音频',
  transcribe: 'Whisper 转录',
  polish: 'Codex 润色',
}
export const effortLabels: Record<string, string> = {
  none: '关闭',
  minimal: '极低',
  low: '低',
  medium: '中等',
  high: '高',
  xhigh: '超高',
  max: '最高',
  ultra: '极高',
  persistent: '持续',
}
export const modelName = (name: string) =>
  name.replace(/^gpt-/, 'GPT-').replace(/-([a-z])/g, (_, s) => '-' + s.toUpperCase())
export const episodeUrl = (e: Episode) =>
  e.url?.startsWith('https://')
    ? e.url
    : /^[0-9a-f]{24}$/.test(e.id)
      ? 'https://www.xiaoyuzhoufm.com/episode/' + e.id
      : ''
export const podcastUrl = (pid: string) => 'https://www.xiaoyuzhoufm.com/podcast/' + pid
export function date(value: string | number) {
  const dt = new Date(value)
  if (Number.isNaN(+dt)) return ''
  return dt.toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' }).replaceAll('-', '.')
}
export function duration(s: number) {
  return (
    (s >= 3600 ? Math.floor(s / 3600) + ':' : '') +
    [Math.floor(s / 60) % 60, Math.floor(s % 60)].map((v) => String(v).padStart(2, '0')).join(':')
  )
}
