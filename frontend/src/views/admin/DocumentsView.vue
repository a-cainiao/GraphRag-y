<template>
  <div class="documents-view">
    <div class="toolbar">
      <el-upload :show-file-list="false" :before-upload="onUpload" accept=".md,.txt">
        <el-button type="primary">上传文档（.md / .txt）</el-button>
      </el-upload>
      <el-button @click="scan">扫描 docs/ 目录</el-button>
      <el-button @click="load">刷新</el-button>
      <span v-if="scanning" class="hint">摄取中…</span>
    </div>

    <el-table :data="documents" v-loading="loading" stripe>
      <el-table-column prop="id" label="ID" width="60" />
      <el-table-column prop="title" label="标题" min-width="220" show-overflow-tooltip />
      <el-table-column prop="filename" label="文件" min-width="160" show-overflow-tooltip />
      <el-table-column label="来源" width="90">
        <template #default="{ row }">
          <el-tag size="small" :type="row.source_type === 'manual' ? 'warning' : row.source_type === 'scan' ? 'info' : 'success'">
            {{ { upload: '上传', scan: '扫描', manual: '补录' }[row.source_type as string] || row.source_type }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="任务状态" width="180">
        <template #default="{ row }">
          <el-tag v-if="row.latest_job" size="small" :type="jobTagType(row.latest_job.status)">
            {{ jobText(row.latest_job) }}
          </el-tag>
          <el-tag v-else size="small" type="info">未摄取</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="char_count" label="字数" width="80" />
      <el-table-column label="操作" width="220" fixed="right">
        <template #default="{ row }">
          <el-button size="small" @click="showChunks(row)">分块</el-button>
          <el-button size="small" @click="reingest(row)">重新摄取</el-button>
          <el-button size="small" type="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-drawer v-model="chunksDrawer" :title="`分块列表 · ${activeDoc?.title || ''}`" size="520px">
      <el-table :data="chunks" v-loading="chunksLoading" size="small">
        <el-table-column label="类型" width="70">
          <template #default="{ row }">
            <el-tag size="small" effect="plain">{{ row.chunk_type }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="内容" min-width="260">
          <template #default="{ row }">
            <div class="chunk-path">{{ row.heading_path }}</div>
            <div class="chunk-content">{{ row.content.slice(0, 120) }}{{ row.content.length > 120 ? '…' : '' }}</div>
          </template>
        </el-table-column>
        <el-table-column label="权重" width="110">
          <template #default="{ row }">
            <span :class="{ low: row.weight < 0.6, high: row.weight > 1.1 }">{{ row.weight }}</span>
            <div class="counts">👍{{ row.pos_count }} 👎{{ row.neg_count }}</div>
          </template>
        </el-table-column>
      </el-table>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  deleteDocument,
  getDocumentChunks,
  listDocuments,
  reingestDocument,
  scanDocs,
  uploadDocument,
} from '../../api/admin'
import type { ChunkRow, DocumentRow } from '../../types'

const documents = ref<DocumentRow[]>([])
const loading = ref(false)
const scanning = ref(false)
const chunksDrawer = ref(false)
const chunksLoading = ref(false)
const chunks = ref<ChunkRow[]>([])
const activeDoc = ref<DocumentRow | null>(null)
let pollTimer: number | undefined

async function load() {
  loading.value = true
  try {
    documents.value = await listDocuments()
    schedulePoll()
  } finally {
    loading.value = false
  }
}

// 有进行中的任务时轮询
function schedulePoll() {
  const running = documents.value.some((d) => ['pending', 'running'].includes(d.latest_job?.status || ''))
  if (running && !pollTimer) {
    scanning.value = true
    pollTimer = window.setInterval(async () => {
      documents.value = await listDocuments()
      const still = documents.value.some((d) => ['pending', 'running'].includes(d.latest_job?.status || ''))
      if (!still) {
        clearInterval(pollTimer)
        pollTimer = undefined
        scanning.value = false
      }
    }, 2000)
  }
}

onMounted(load)
onUnmounted(() => pollTimer && clearInterval(pollTimer))

async function onUpload(file: File) {
  try {
    const r = await uploadDocument(file)
    ElMessage.success(`已创建摄取任务：${r.title}`)
    await load()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '上传失败')
  }
  return false // 阻止 el-upload 默认行为
}

async function scan() {
  const r = await scanDocs()
  if (r.created) ElMessage.success(`新增 ${r.created} 个文档，摄取中`)
  else ElMessage.info('没有新文档')
  await load()
}

async function reingest(row: DocumentRow) {
  await reingestDocument(row.id)
  ElMessage.success('已发起重新摄取')
  await load()
}

async function remove(row: DocumentRow) {
  try {
    await ElMessageBox.confirm(`删除文档「${row.title}」及其分块与图谱溯源？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  await deleteDocument(row.id)
  ElMessage.success('已删除')
  await load()
}

async function showChunks(row: DocumentRow) {
  activeDoc.value = row
  chunksDrawer.value = true
  chunksLoading.value = true
  try {
    chunks.value = await getDocumentChunks(row.id)
  } finally {
    chunksLoading.value = false
  }
}

function jobTagType(status?: string) {
  return { success: 'success', partial: 'warning', failed: 'danger', running: 'primary', pending: 'info' }[status || ''] || 'info'
}

function jobText(job: NonNullable<DocumentRow['latest_job']>) {
  const map: Record<string, string> = { success: '完成', partial: '部分完成', failed: '失败', running: '摄取中', pending: '排队中' }
  return map[job.status] || job.status
}
</script>

<style scoped>
.toolbar {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 14px;
}
.hint {
  color: #e6a23c;
  font-size: 13px;
}
.chunk-path {
  font-size: 12px;
  color: #909399;
}
.chunk-content {
  font-size: 12px;
  color: #303133;
}
.counts {
  font-size: 11px;
  color: #c0c4cc;
}
.low {
  color: #f56c6c;
}
.high {
  color: #67c23a;
}
</style>
