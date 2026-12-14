<template>
  <div class="ops-heading">
    <div><h1>反馈管理</h1><p>核对用户评价，补充缺失的知识。</p></div>
    <div class="ops-row">
      <el-button :loading="recomputing" @click="recompute"><RefreshCw :size="16"/>重算权重</el-button>
      <el-button type="primary" @click="openAdd()"><Plus :size="16"/>补录知识</el-button>
    </div>
  </div>
  <section class="ops-panel">
    <el-tabs v-model="tab">
      <el-tab-pane label="用户反馈" name="feedback">
        <div class="ops-tools">
          <el-select v-model="status" aria-label="审查状态" @change="load(1)">
            <el-option label="全部状态" value="all"/>
            <el-option v-for="(label,key) in labels" :key="key" :label="label" :value="key"/>
          </el-select>
          <el-select v-model="rating" placeholder="全部评价" aria-label="评价" clearable @change="load(1)">
            <el-option label="有帮助" :value="1"/>
            <el-option label="没解决" :value="-1"/>
          </el-select>
          <button class="ops-icon-btn" title="刷新" aria-label="刷新" @click="load()"><RefreshCw :size="15"/></button>
        </div>
        <PagedList class="feedback" v-bind="{ loading, current, size, total, error }" @load="load">
          <template #empty>没有符合条件的反馈</template>
          <div class="ops-item ops-labels"><span>问题与回答</span><span>评价</span><span>状态</span><span>提交时间</span><span>操作</span></div>
          <div v-for="row of rows" :key="row.id" class="ops-item">
            <div>
              <button class="ops-link" @click="show(row)"><strong class="ops-clip">{{ row.question || '查看反馈' }}</strong></button>
              <div class="ops-clip ops-note">{{ row.answer }}</div>
            </div>
            <div :class="{ 'ops-error': row.rating === -1 }">{{ row.rating === 1 ? '有帮助' : '没解决' }}<div class="ops-note">{{ reason(row.reason) }}</div></div>
            <span class="ops-status" :class="row.status">{{ labels[row.status] }}</span>
            <span class="ops-note">{{ date(row.created_at) }}</span>
            <el-button link type="primary" @click="show(row)">{{ row.status === 'pending' ? '审查' : '详情' }}</el-button>
          </div>
        </PagedList>
      </el-tab-pane>
      <el-tab-pane name="gaps" label="知识缺口">
        <div class="ops-between"><span class="ops-note">最近的低置信度回答和未解决问题，最多展示 50 条。</span><el-button @click="loadGaps">刷新</el-button></div>
        <div v-if="gapError" class="ops-inline-error">{{ gapError }}</div>
        <div v-else v-loading="gapLoading" class="ops-list gaps">
          <div v-if="!gaps.length" class="ops-empty">暂无知识缺口</div>
          <div v-for="row in gaps" :key="row.message_id" class="ops-item">
            <div><div class="ops-title">{{ row.question }}</div><span class="ops-note">{{ reason(row.reason) }} {{ row.comment }}</span></div>
            <span :class="['ops-status',row.type === 'negative' ? 'failed':'partial']">{{ row.type === 'negative' ? '没解决' : '低置信度' }}</span>
            <RouterLink class="ops-link" :to="trace(row)">查看对话</RouterLink>
            <el-button link type="primary" @click="openAdd(row.question)">补录知识</el-button>
          </div>
        </div>
      </el-tab-pane>
    </el-tabs>
  </section>
  <el-drawer :model-value="!!active" title="反馈详情" size="min(530px,100%)" @close="active = undefined">
    <div v-if="active" class="ops-stack">
      <div class="ops-between">
        <span class="ops-status" :class="active.status">{{ labels[active.status] }}</span>
        <RouterLink class="ops-link" :to="trace(active)">完整对话与检索详情</RouterLink>
      </div>
      <div class="ops-block">
        <strong>{{ active.question }}</strong>
        <p class="ops-copy">{{ active.answer }}</p>
      </div>
      <div>
        <strong>{{ active.rating === 1 ? '有帮助' : '没解决' }} {{ reason(active.reason) }}</strong>
        <p v-if="active.comment" class="ops-copy">{{ active.comment }}</p>
        <div class="ops-note">{{ date(active.created_at) }}</div>
      </div>
      <template v-if="active.status === 'pending'">
        <el-input v-model="note" type="textarea" :rows="3" maxlength="500" placeholder="添加处理备注（选填）" />
        <div class="ops-note">确认后保留本次权重变化。忽略将撤销这条反馈对检索权重的影响。</div>
        <div class="ops-row">
          <el-button type="primary" :disabled="busy" @click="review('resolved')">确认反馈</el-button>
          <el-button :disabled="busy" @click="review('dismissed')">忽略并回滚</el-button>
        </div>
      </template>
      <div v-else>
        <div class="ops-note">审查时间 · {{ date(active.reviewed_at) }}</div>
        <div class="ops-copy">{{ active.admin_note || '未填写备注' }}</div>
      </div>
      <el-button @click="openAdd(active.question)">根据问题补录知识</el-button>
    </div>
  </el-drawer>
  <el-dialog v-model="adding" width="530px" title="补录知识" :close-on-click-modal="false">
    <el-form label-position="top" @submit.prevent="submit">
      <el-form-item label="分类标题"><el-input v-model="form.heading" maxlength="100" placeholder="补录答疑（选填）"/></el-form-item>
      <el-form-item label="问题" required><el-input v-model="form.question" type="textarea" :rows="2" maxlength="1000" show-word-limit/></el-form-item>
      <el-form-item label="回答" required><el-input v-model="form.answer" type="textarea" :rows="5" maxlength="4000" show-word-limit/></el-form-item>
    </el-form>
    <template #footer>
      <el-button @click="adding = false">取消</el-button>
      <el-button :loading="busy" type="primary" @click="submit">保存并入库</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElButton, ElDialog, ElDrawer, ElForm, ElFormItem, ElInput, ElOption, ElSelect, ElTabPane, ElTabs, ElLoadingDirective as vLoading } from 'element-plus'
import { RefreshCw, Plus } from 'lucide-vue-next'
import { listFeedback, getGaps, reviewFeedback, recomputeWeights, addManualDocument } from '../../api/admin'
import type { FeedbackRow, GapRow } from '../../types'
import { usePage, errorText, report, date, confirmAction } from './admin'
import PagedList from './PagedList.vue'

const labels: Record<string,string> = { pending:'待处理', resolved:'已确认', dismissed:'已忽略' }
const reasons: Record<string,string> = { no_answer:'没答上来', wrong:'答错了', outdated:'过时', irrelevant:'答非所问', incomplete:'不完整', other:'其他' }
const reason = (key?: string | null) => key ? reasons[key] || key : ''
const trace = (row: FeedbackRow | GapRow) => ({ path:'/admin/conversations', query:{ id:row.conversation_id, message:row.message_id } })
const tab = ref('feedback')
const status = ref(useRoute().query.status === 'all' ? 'all' : 'pending')
const rating = ref<number>()
const { rows, loading, current, size, total, load, error } = usePage(
  (page,size) => listFeedback({ page, size, status:status.value === 'all' ? undefined : status.value, rating:rating.value || undefined }),
)
const gaps = ref<GapRow[]>([])
const gapError = ref('')
const gapLoading = ref(false)
async function loadGaps() {
  if (gapLoading.value) return
  gapLoading.value = true
  gapError.value = ''
  try { gaps.value = (await getGaps()).items }
  catch (e) { gapError.value = errorText(e) }
  finally { gapLoading.value = false }
}
watch(tab, v => { if (v === 'gaps') void loadGaps() })
const note = ref('')
const active = ref<FeedbackRow>()
const busy = ref(false)
const recomputing = ref(false)
function show(row: FeedbackRow) {
  active.value = row
  note.value = ''
}
async function review(action: 'resolved' | 'dismissed') {
  if (!active.value || busy.value) return
  busy.value = true
  try {
    await reviewFeedback(active.value.id, action, note.value.trim() || undefined)
    active.value = undefined
    ElMessage.success(action === 'resolved' ? '已确认反馈' : '已忽略反馈并回滚权重')
    await load()
  } catch (e) { report(e) }
  finally { busy.value = false }
}
async function recompute() {
  if (!await confirmAction('根据反馈重新计算全部知识片段的权重，会覆盖手工调整。', '重算权重')) return
  recomputing.value = true
  try {
    const result = await recomputeWeights()
    ElMessage.success('已更新 ' + result.changed + ' 个片段，共 ' + result.total + ' 个')
  } catch (e) { report(e) }
  finally { recomputing.value = false }
}
const adding = ref(false)
const form = ref({ question:'', answer:'', heading:'' })
function openAdd(question = '') {
  form.value = { question:question.slice(0,1000), answer:'', heading:'' }
  adding.value = true
}
async function submit() {
  if (busy.value) return
  if (!form.value.question.trim() || !form.value.answer.trim()) return ElMessage.warning('请填写问题和回答')
  busy.value = true
  try {
    const result = await addManualDocument(form.value)
    adding.value = false
    ElMessage.success('已创建入库任务 #' + result.job_id + '，可前往任务中心查看')
  } catch (e) { report(e) }
  finally { busy.value = false }
}
</script>
<style scoped>
.feedback { --columns:minmax(0,1fr) 86px 80px 140px 62px }
.gaps { --columns:minmax(0,1fr) 100px 90px 90px }
</style>
