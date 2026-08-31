<template>
  <div class="feedback-view">
    <el-tabs v-model="tab">
      <!-- 反馈审查 -->
      <el-tab-pane label="用户反馈" name="feedback">
        <div class="toolbar">
          <el-select v-model="statusFilter" style="width: 140px" @change="loadFeedback">
            <el-option label="待处理" value="pending" />
            <el-option label="已确认" value="resolved" />
            <el-option label="已忽略" value="dismissed" />
            <el-option label="全部" value="" />
          </el-select>
          <el-button @click="recompute">重算全部权重</el-button>
          <span class="tip">dismissed = 误操作，自动回滚该反馈造成的权重变化</span>
        </div>

        <el-table :data="feedback" v-loading="fbLoading" stripe>
          <el-table-column label="评价" width="70">
            <template #default="{ row }">
              <span>{{ row.rating === 1 ? '👍' : '👎' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="问题 / 回答 / 原因" min-width="380">
            <template #default="{ row }">
              <div class="q">问：{{ row.question }}</div>
              <div class="a">答：{{ row.answer }}</div>
              <div v-if="row.reason || row.comment" class="reason">
                原因：{{ reasonText(row.reason) }} {{ row.comment ? '· ' + row.comment : '' }}
              </div>
              <div v-if="row.hit_chunks?.length" class="hits">
                命中 chunk：
                <el-tag v-for="h in row.hit_chunks" :key="h.chunk_id" size="small" effect="plain">
                  #{{ h.chunk_id }}
                </el-tag>
              </div>
            </template>
          </el-table-column>
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag size="small" :type="statusType(row.status)">
                {{ statusText(row.status) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="200" fixed="right">
            <template #default="{ row }">
              <template v-if="row.status === 'pending'">
                <el-button size="small" type="primary" plain @click="review(row, 'resolved')">确认问题</el-button>
                <el-button size="small" @click="review(row, 'dismissed')">误操作</el-button>
              </template>
              <span v-else class="reviewed">{{ row.admin_note || '—' }}</span>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <!-- 知识缺口 -->
      <el-tab-pane :label="`知识缺口（${gaps.length}）`" name="gaps">
        <div class="toolbar">
          <span class="tip">低置信回答 ∪ 差评问题。点击「补录知识」写入新文档并自动摄取，闭环优化。</span>
        </div>
        <el-table :data="gaps" v-loading="gapLoading" stripe>
          <el-table-column label="类型" width="100">
            <template #default="{ row }">
              <el-tag size="small" :type="row.type === 'negative' ? 'danger' : 'warning'">
                {{ row.type === 'negative' ? '差评' : '低置信' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="问题" min-width="220">
            <template #default="{ row }">{{ row.question }}</template>
          </el-table-column>
          <el-table-column label="回答（摘要）" min-width="260">
            <template #default="{ row }">{{ row.answer }}</template>
          </el-table-column>
          <el-table-column label="原因" width="110">
            <template #default="{ row }">{{ reasonText(row.reason) || '—' }}</template>
          </el-table-column>
          <el-table-column label="操作" width="120" fixed="right">
            <template #default="{ row }">
              <el-button size="small" type="primary" plain @click="openAdd(row)">补录知识</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>

    <!-- 补录对话框 -->
    <el-dialog v-model="addDialog" title="补录知识（写入新文档 → 自动摄取）" width="560px">
      <el-form label-width="70px">
        <el-form-item label="问题">
          <el-input v-model="addForm.question" />
        </el-form-item>
        <el-form-item label="回答">
          <el-input v-model="addForm.answer" type="textarea" :rows="5" />
        </el-form-item>
        <el-form-item label="分组">
          <el-input v-model="addForm.heading" placeholder="补录答疑（默认）" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="addDialog = false">取消</el-button>
        <el-button type="primary" :loading="adding" @click="submitAdd">提交并摄取</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { addManualDocument, getGaps, listFeedback, recomputeWeights, reviewFeedback } from '../../api/admin'
import type { FeedbackRow, GapRow } from '../../types'

const tab = ref('feedback')
const statusFilter = ref('pending')
const feedback = ref<FeedbackRow[]>([])
const fbLoading = ref(false)
const gaps = ref<GapRow[]>([])
const gapLoading = ref(false)

const addDialog = ref(false)
const adding = ref(false)
const addForm = ref({ question: '', answer: '', heading: '' })

const reasonMap: Record<string, string> = {
  no_answer: '没答上来',
  wrong: '答错了',
  outdated: '过时',
  irrelevant: '答非所问',
  incomplete: '不完整',
  other: '其他',
}
const reasonText = (r?: string | null) => (r ? reasonMap[r] || r : '')

const statusType = (s: string) => ({ pending: 'warning', resolved: 'success', dismissed: 'info' } as Record<string, any>)[s] || 'info'
const statusText = (s: string) => ({ pending: '待处理', resolved: '已确认', dismissed: '已忽略' } as Record<string, string>)[s] || s

async function loadFeedback() {
  fbLoading.value = true
  try {
    const r = await listFeedback({ status: statusFilter.value || undefined, size: 50 })
    feedback.value = r.items
  } finally {
    fbLoading.value = false
  }
}

async function loadGaps() {
  gapLoading.value = true
  try {
    gaps.value = (await getGaps()).items
  } finally {
    gapLoading.value = false
  }
}

async function review(row: FeedbackRow, action: 'resolved' | 'dismissed') {
  await reviewFeedback(row.id, action)
  ElMessage.success(action === 'resolved' ? '已确认（保留降权）' : '已忽略并回滚权重')
  await Promise.all([loadFeedback(), loadGaps()])
}

async function recompute() {
  const r = await recomputeWeights()
  ElMessage.success(`权重重算完成：${r.changed}/${r.total} 变更`)
}

function openAdd(row: GapRow) {
  addForm.value = { question: row.question, answer: '', heading: '' }
  addDialog.value = true
}

async function submitAdd() {
  if (!addForm.value.question.trim() || !addForm.value.answer.trim()) {
    ElMessage.warning('请填写问题和回答')
    return
  }
  adding.value = true
  try {
    await addManualDocument(addForm.value)
    ElMessage.success('已创建补录文档并开始摄取')
    addDialog.value = false
    await loadGaps()
  } catch (e: any) {
    ElMessage.error(e?.response?.data?.detail || '提交失败')
  } finally {
    adding.value = false
  }
}

onMounted(() => {
  loadFeedback()
  loadGaps()
})
</script>

<style scoped>
.toolbar {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-bottom: 12px;
}
.tip {
  color: #909399;
  font-size: 13px;
}
.q {
  font-weight: 600;
  margin-bottom: 4px;
}
.a {
  color: #606266;
  font-size: 13px;
}
.reason {
  color: #f56c6c;
  font-size: 12px;
  margin-top: 4px;
}
.hits {
  margin-top: 4px;
  font-size: 12px;
  color: #909399;
  display: flex;
  gap: 4px;
  align-items: center;
  flex-wrap: wrap;
}
.reviewed {
  color: #c0c4cc;
  font-size: 12px;
}
</style>
