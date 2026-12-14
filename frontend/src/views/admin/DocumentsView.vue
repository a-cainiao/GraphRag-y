<template>
  <div class="ops-heading">
    <div><h1>知识文档</h1><p>文档入库后，客服就能根据原文回答问题。</p></div>
    <div class="ops-row">
      <el-button :loading="scanning" @click="scan"><FolderSearch :size="16"/>扫描目录</el-button>
      <el-button type="primary" @click="uploadOpen = true"><Upload :size="16"/>上传文档</el-button>
    </div>
  </div>
  <section class="ops-panel">
    <form class="ops-tools" @submit.prevent="load(1)">
      <el-input v-model="query" placeholder="搜索标题或文件名" :prefix-icon="Search" clearable maxlength="200" @clear="load(1)"/>
      <el-select v-model="status" aria-label="任务状态" placeholder="全部状态" clearable @change="load(1)">
        <el-option v-for="(label,key) in statuses" :key="key" :label="label" :value="key"/>
      </el-select>
      <el-button native-type="submit">查询</el-button>
      <button type="button" class="ops-icon-btn" title="刷新" aria-label="刷新" @click="load()"><RefreshCw :size="16"/></button>
    </form>
    <div v-if="rows.length" class="ops-row batch">
      <el-checkbox :model-value="allSelected" :disabled="working || !available.length" :indeterminate="!!selected.length && !allSelected" @change="selectAll">全选本页</el-checkbox>
      <el-button v-if="selected.length" link type="primary" :loading="working" @click="rebuild(selected)">重新入库（{{ selected.length }}）</el-button>
    </div>
    <PagedList class="docs" v-bind="{ loading, current, size, total, error }" @load="load">
      <template #empty>{{ query || status ? '没有符合条件的文档' : '上传 Markdown 或 TXT 文件，也可以扫描 docs 目录。' }}</template>
      <div class="ops-item ops-labels"><span>文档名称</span><span>来源</span><span>知识片段</span><span>任务进度</span><span>操作</span></div>
      <div v-for="d of rows" :key="d.id" class="ops-item">
        <div class="doc">
          <el-checkbox :model-value="selected.includes(d.id)" :aria-label="'选择' + d.title" :disabled="working || isActive(d.latest_job?.status)" @change="toggle(d.id, $event)" />
          <span class="ops-icon"><FileText :size="17"/></span>
          <div>
            <button class="ops-link" @click="showChunks(d)"><strong>{{ d.title }}</strong></button>
            <div class="ops-note">{{ d.filename }} · {{ d.char_count.toLocaleString() }} 字</div>
          </div>
        </div>
        <span class="ops-note">{{ sources[d.source_type] || d.source_type }}</span>
        <button class="ops-link" @click="showChunks(d)">{{ d.chunk_count ?? 0 }} 个片段</button>
        <div v-if="d.latest_job">
          <button class="ops-link" @click="jobId = d.latest_job.id">
            <span class="ops-status" :class="d.latest_job.status">{{ statuses[d.latest_job.status] }}</span>
          </button>
          <div class="ops-note" v-if="d.latest_job.status === 'running'">{{ steps[d.latest_job.step] }}</div>
        </div>
        <span v-else class="ops-note">未处理</span>
        <div class="ops-actions">
          <el-button v-if="canRetry(d.latest_job?.status)" link type="primary" @click="jobId = d.latest_job!.id">查看并重试</el-button>
          <el-button v-else link type="primary" :disabled="working || isActive(d.latest_job?.status)" @click="rebuild([d.id])">重新入库</el-button>
          <button type="button" :disabled="working || isActive(d.latest_job?.status)" class="ops-icon-btn remove" :aria-label="'删除' + d.title" title="删除" @click="remove(d)"><Trash2 :size="16"/></button>
        </div>
      </div>
    </PagedList>
  </section>

  <el-dialog v-model="uploadOpen" title="上传文档" width="470px" :close-on-click-modal="!working" :show-close="!working" :close-on-press-escape="!working">
    <el-upload v-model:file-list="files" drag multiple accept=".md,.txt" :disabled="working" :auto-upload="false">
      <FileUp :size="32" color="var(--ame-brand)"/>
      <div class="ops-title">拖放文件到这里，或点击选择</div>
      <div class="ops-note">支持多个 Markdown (.md) 或 TXT 文件</div>
    </el-upload>
    <div class="ops-error" v-for="failure in failures" :key="failure">{{ failure }}</div>
    <template #footer>
      <el-button :disabled="working" @click="uploadOpen = false">取消</el-button>
      <el-button type="primary" :loading="working" :disabled="!files.length" @click="upload">上传并入库</el-button>
    </template>
  </el-dialog>
  <el-drawer :model-value="!!active" :title="'知识片段 · ' + active?.title" size="min(560px,100%)" @close="active = undefined">
    <el-skeleton v-if="busy" animated/>
    <div v-else-if="chunkError" class="ops-error">{{ chunkError }}</div>
    <div v-else-if="!chunks.length" class="ops-empty">还没有可用片段，请查看任务进度。</div>
    <div v-else class="ops-stack">
      <div v-for="c in chunks" :key="c.id" class="ops-block">
        <div class="ops-note">片段 #{{ c.id }} · {{ c.heading_path || '正文' }}</div>
        <p class="ops-copy">{{ c.content }}</p>
        <div class="ops-row weight">
          <span class="ops-note">有帮助 {{ c.pos_count }} · 没解决 {{ c.neg_count }}</span>
          <el-button link type="primary" @click="editWeight(c)">检索权重 {{ c.weight }} <Pencil :size="13"/></el-button>
        </div>
      </div>
    </div>
  </el-drawer>
  <JobDetails :id="jobId" @close="jobId = null" @retry="jobId = $event; load()" @finish="load()" />
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { ElMessage, ElMessageBox, type UploadUserFile, ElButton, ElCheckbox, ElDialog, ElDrawer, ElInput, ElOption, ElSelect, ElSkeleton, ElUpload } from 'element-plus'
import { FileText, FileUp, FolderSearch, RefreshCw, Search, Trash2, Upload, Pencil } from 'lucide-vue-next'
import { deleteDocument, getDocumentChunks, listDocuments, reingestDocument, scanDocs, uploadDocument, setChunkWeight } from '../../api/admin'
import type { ChunkRow, DocumentRow } from '../../types'
import { confirmAction, report, steps, statuses, errorText, usePage, isActive, canRetry } from './admin'
import PagedList from './PagedList.vue'
import JobDetails from './JobDetails.vue'

const sources: Record<string, string> = { upload: '上传', manual: '补录', scan: '扫描' }
const status = ref('')
const query = ref('')
const jobId = ref<number | null>(null)
const selected = ref<number[]>([])
const working = ref(false)
const scanning = ref(false)
const uploadOpen = ref(false)
const files = ref<UploadUserFile[]>([])
const failures = ref<string[]>([])
const { rows, loading, current, size, total, load, error } = usePage(
  (page, size) => listDocuments({ page, size, q: query.value.trim() || undefined, status: status.value || undefined }),
  items => items.some(d => isActive(d.latest_job?.status)),
)
const available = computed(() => rows.value.filter(d => !isActive(d.latest_job?.status)).map(d => d.id))
const allSelected = computed(() => !!available.value.length && selected.value.length === available.value.length)
function selectAll(on: boolean | string | number) {
  selected.value = on ? [...available.value] : []
}
function toggle(id: number, on: boolean | string | number) {
  selected.value = on ? [...selected.value, id] : selected.value.filter(value => value !== id)
}
watch(rows, () => { selected.value = selected.value.filter(id => available.value.includes(id)) })
watch(uploadOpen, () => { files.value = []; failures.value = [] })

async function upload() {
  if (working.value) return
  working.value = true
  failures.value = []
  const failed: UploadUserFile[] = []
  for (const item of files.value) {
    if (!item.raw) continue
    try { await uploadDocument(item.raw) }
    catch (e) {
      failures.value.push(item.name + ' · ' + errorText(e))
      failed.push(item)
    }
  }
  const count = files.value.length - failed.length
  files.value = failed
  working.value = false
  if (count > 0) {
    ElMessage.success('已创建 ' + count + ' 个任务')
    if (!failed.length) uploadOpen.value = false
    await load(1)
  }
}
async function scan() {
  scanning.value = true
  try {
    const data = await scanDocs()
    ElMessage.success('新增 ' + data.created + ' 篇文档，跳过 ' + data.skipped + ' 篇')
    await load(1)
  } catch (e) { report(e) }
  finally { scanning.value = false }
}
async function rebuild(ids: number[]) {
  if (working.value || !await confirmAction('将重新处理 ' + ids.length + ' 篇文档并更新图谱。', '重新入库')) return
  working.value = true
  const results = await Promise.allSettled(ids.map(reingestDocument))
  const failed = results.filter(r => r.status === 'rejected')
  if (failed.length) ElMessage.warning(failed.length + ' 个任务未提交，请刷新后重试')
  else ElMessage.success('已提交 ' + ids.length + ' 个任务')
  selected.value = []
  working.value = false
  await load()
}
async function remove(d: DocumentRow) {
  if (!await confirmAction('删除「' + d.title + '」及其知识片段、关联证据？删除后无法恢复。', '删除文档')) return
  try {
    await deleteDocument(d.id)
    ElMessage.success('已删除文档')
    await load()
  } catch (e) { report(e) }
}

const active = ref<DocumentRow>()
const busy = ref(false)
const chunkError = ref('')
const chunks = ref<ChunkRow[]>([])
async function showChunks(doc: DocumentRow) {
  active.value = doc
  busy.value = true
  chunkError.value = ''
  try {
    const items = await getDocumentChunks(doc.id)
    if (active.value?.id === doc.id) chunks.value = items
  } catch (e) { if (active.value?.id === doc.id) chunkError.value = errorText(e) }
  finally { if (active.value?.id === doc.id) busy.value = false }
}
async function editWeight(chunk: ChunkRow) {
  const result = await ElMessageBox.prompt('全量重算或新反馈可能覆盖手动调整。', '调整片段检索权重', {
    inputValue: String(chunk.weight), inputPattern: /^\d+(\.\d+)?$/, inputErrorMessage: '请输入正数',
  }).catch(() => null)
  if (!result) return
  try {
    const data = await setChunkWeight(chunk.id, Number(result.value))
    chunk.weight = data.weight
    ElMessage.success('已更新权重')
  } catch (e) { report(e) }
}
</script>
<style scoped>
.docs { --columns: minmax(0,1fr) 66px 86px 105px 132px }
.doc { display:grid; grid-template-columns:auto auto minmax(0,1fr); align-items:center; gap:10px; width:100% }
.batch { margin: -4px 0 8px; padding-left:12px }
.remove:hover { color:var(--el-color-danger); background:var(--el-color-danger-light-9) }
.weight { justify-content:space-between; margin-top:10px }
</style>
