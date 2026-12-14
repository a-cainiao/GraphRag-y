import { computed, onMounted, onUnmounted, ref, shallowRef } from 'vue'
import { isAxiosError } from 'axios'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { Page } from '../../api/admin'

export const steps: Record<string, string> = {
  parsing: '解析文档', chunking: '知识分块', embedding: '向量化', extracting: '抽取实体与关系', merging: '更新图谱',
}
export const statuses: Record<string, string> = {
  pending: '排队中', running: '处理中', success: '已完成', partial: '部分完成', failed: '失败',
}
export const categories: Record<string, { label: string; color: string }> = {
  Product: { label: '产品', color: '#14867a' },
  Feature: { label: '功能', color: '#5696e6' },
  Page: { label: '页面', color: '#8dbd56' },
  Concept: { label: '概念', color: '#9774d4' },
  Community: { label: '社区', color: '#e89f43' },
  Command: { label: '指令', color: '#dc728b' },
  Action: { label: '动作', color: '#35bfc9' },
  Rule: { label: '规则', color: '#607693' },
  Role: { label: '角色', color: '#dc7244' },
}
export const isActive = (status?: string) => status === 'pending' || status === 'running'
export const canRetry = (status?: string) => status === 'partial' || status === 'failed'
export const parseTime = (value: string) => new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z')
const dateFormat = new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
})
export function date(value?: string | null) {
  return value ? dateFormat.format(parseTime(value)) : '—'
}
export function elapsed(start?: string | null, end?: string | null) {
  if (!start) return '—'
  const ms = (end ? parseTime(end).getTime() : Date.now()) - parseTime(start).getTime()
  if (ms < 1000) return Math.max(0, ms) + ' ms'
  return ms < 60000 ? (ms / 1000).toFixed(1) + ' 秒' : Math.floor(ms / 60000) + ' 分 ' + Math.floor(ms / 1000 % 60) + ' 秒'
}

export function errorText(error: unknown) {
  if (isAxiosError(error)) {
    const detail = error.response?.data?.detail
    if (typeof detail === 'string') return detail
    if (error.response?.status === 413) return '文档超过上传限制'
    if (error.response?.status === 422) return '请检查填写的内容是否符合要求'
    if (error.response) return '服务暂不可用，请稍后重试'
  }
  return '连接服务失败，请检查网络并重试'
}
export function report(error: unknown) {
  ElMessage.error(errorText(error))
}
export async function confirmAction(text: string, action: string) {
  return ElMessageBox.confirm(text, action, { confirmButtonText: action, cancelButtonText: '取消', type: 'warning' })
    .then(() => true).catch(() => false)
}

// 筛选、翻页和定时刷新可能重叠，仅接受最后一次请求的响应。
export function usePage<T>(fetchPage: (page: number, size: number) => Promise<Page<T>>, poll?: (rows: T[]) => boolean) {
  const rows = shallowRef<T[]>([])
  const current = ref(1)
  const total = ref(0)
  const size = 15
  const loading = ref(true)
  const error = ref('')
  const pages = computed(() => Math.max(1, Math.ceil(total.value / size)))
  let sequence = 0
  let timer: number | undefined

  async function load(page = current.value, silent = false): Promise<void> {
    const request = ++sequence
    window.clearTimeout(timer)
    if (!silent) loading.value = true
    error.value = ''
    try {
      const result = await fetchPage(page, size)
      if (request !== sequence) return
      total.value = result.total
      if (page > pages.value) return load(pages.value)
      current.value = page
      rows.value = result.items
      if (poll?.(result.items)) timer = window.setTimeout(() => load(current.value, true), 2500)
    } catch (e) {
      if (request === sequence) error.value = errorText(e)
    } finally {
      if (request === sequence) loading.value = false
    }
  }

  onMounted(() => load())
  onUnmounted(() => {
    ++sequence
    window.clearTimeout(timer)
  })
  return { rows, current, total, size, loading, error, load }
}
