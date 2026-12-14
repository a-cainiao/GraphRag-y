<template>
  <el-drawer :model-value="!!id" :title="'任务详情 · #' + id" size="min(490px,100%)" @close="emit('close')">
    <div v-if="error" class="ops-inline-error">{{ error }}<el-button @click="load">重试</el-button></div>
    <div v-else-if="job" class="ops-stack">
      <section class="ops-block">
        <div class="ops-between"><strong>{{ job.document_title }}</strong><span class="ops-status" :class="job.status">{{ statuses[job.status] }}</span></div>
        <div class="ops-note">{{ job.document_filename }}</div>
        <div class="ops-note">{{ date(job.created_at) }} 创建 · 耗时 {{ elapsed(job.started_at, job.finished_at) }}</div>
      </section>
      <h2 class="ops-subhead">处理进度</h2>
      <div v-for="(label, step) in steps" :key="step" class="stage">
        <CircleCheck v-if="detail(step)?.status === 'ok'" :size="19" color="var(--ame-brand)" />
        <CircleAlert v-else-if="detail(step)?.status === 'partial' || (job.step === step && job.status === 'failed')" :size="19" class="ops-error" />
        <LoaderCircle v-else-if="job.step === step && isActive(job.status)" :size="19" color="var(--ame-brand)" />
        <Circle v-else :size="19" color="var(--ame-muted)"/>
        <div>
          {{ label }}
          <div v-if="detail(step)?.detail" class="ops-note">{{ detail(step)?.detail }}</div>
        </div>
        <span class="ops-note">{{ duration(step) }}</span>
      </div>
      <div v-if="job.error" class="ops-block ops-error">{{ job.error }}</div>
      <h2 v-if="job.failed_chunks?.length" class="ops-subhead">失败片段 · {{ job.failed_chunks.length }}</h2>
      <div v-for="item in job.failed_chunks" :key="item.chunk_index" class="ops-block">
        #{{ item.chunk_index + 1 }} {{ item.heading_path }}<div class="ops-error">{{ item.error }}</div>
      </div>
      <el-button v-if="canRetry(job.status)" type="primary" :loading="busy" @click="retry">
        <RotateCw :size="15"/>{{ job.status === 'partial' ? '重试失败片段' : '重试任务' }}
      </el-button>
    </div>
    <el-skeleton v-else animated />
  </el-drawer>
</template>
<script setup lang="ts">
import { ref, watch, onUnmounted } from 'vue'
import { ElMessage, ElButton, ElDrawer, ElSkeleton } from 'element-plus'
import { CircleCheck, CircleAlert, Circle, LoaderCircle, RotateCw } from 'lucide-vue-next'
import { getJob, retryJob } from '../../api/admin'
import { date, elapsed, steps, statuses, canRetry, isActive, errorText, report } from './admin'
import type { DocJob } from '../../types'

const props = defineProps<{ id: number | null }>()
const emit = defineEmits<{ close: []; retry: [id: number]; finish: [] }>()
const job = ref<DocJob>()
const busy = ref(false)
const error = ref('')
let timer: number | undefined
let request = 0
function detail(step: string) {
  return job.value?.steps_log.filter(s => s.step === step).pop()
}
function duration(step: string) {
  const entry = detail(step)
  const start = job.value?.steps_log.filter(s => s.step === step && s.status === 'running').pop()
  if (!start || !entry) return '—'
  return elapsed(start.ts, entry.status === 'running' ? job.value?.finished_at : entry.ts)
}
async function load() {
  const id = props.id
  const seq = ++request
  window.clearTimeout(timer)
  error.value = ''
  if (!id) return
  try {
    const data = await getJob(id)
    if (seq !== request) return
    const active = isActive(job.value?.status)
    job.value = data
    if (isActive(data.status)) timer = window.setTimeout(load, 2000)
    else if (active) emit('finish')
  } catch (e) { if (seq === request) error.value = errorText(e) }
}
async function retry() {
  if (!job.value || busy.value) return
  busy.value = true
  try {
    const result = await retryJob(job.value.id)
    ElMessage.success('已创建重试任务 #' + result.job_id)
    emit('retry', result.job_id)
  } catch (e) { report(e) }
  finally { busy.value = false }
}
watch(() => props.id, () => { job.value = undefined; void load() }, { immediate: true })
onUnmounted(() => { ++request; window.clearTimeout(timer) })
</script>
<style scoped>
.stage { display:grid; grid-template-columns:20px 1fr auto; gap:10px; align-items:start }
.stage svg { margin-top:2px }
</style>
