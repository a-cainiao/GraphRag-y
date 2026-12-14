<template>
  <div class="ops-heading">
    <div><h1>系统设置</h1><p>配置问答、知识抽取和检索策略。保存后立即生效。</p></div>
    <div class="ops-row">
      <el-button :loading="testing" :disabled="!!changes || !config || busy" @click="test"><Cable :size="16"/>测试连接</el-button>
      <el-button type="primary" :loading="busy" :disabled="!changes || testing" @click="save"><Save :size="16"/>保存更改</el-button>
    </div>
  </div>
  <div v-if="error" class="ops-inline-error">{{ error }}<el-button @click="load">重试</el-button></div>
  <el-skeleton v-else-if="!config || !draft" animated />
  <div v-else class="ops-stack">
    <section class="ops-panel">
      <div class="ops-between">
        <h2>运行状态</h2>
        <span v-if="service" :class="['ops-status',service.status === 'ok' ? 'success':'failed']">
          {{ service.status === 'ok' ? '服务正常' : '服务异常' }} · v{{ service.version }}
        </span>
      </div>
      <div class="system">
        <div><div class="ops-note">当前模式</div>{{ config.llm_mock ? '模拟模型（离线）' : '在线模型' }}</div>
        <div><div class="ops-note">向量模型</div>{{ config.llm_embedding_model }} · {{ config.llm_embedding_dim }} 维</div>
        <div><div class="ops-note">已加载向量</div>{{ service?.vectors ?? '—' }}</div>
      </div>
      <div class="ops-note">模型服务地址 · {{ config.llm_base_url }}{{ config.llm_mock ? '（模拟模式下不会请求此地址）' : '' }}</div>
      <div v-if="connection" role="status" class="result">{{ connection }}</div>
    </section>
    <div class="settings">
      <section class="ops-panel">
        <h2>模型配置</h2>
        <el-form label-position="top" :disabled="busy || testing">
          <el-form-item label="问答模型"><el-input v-model="draft.llm_chat_model" maxlength="128" /></el-form-item>
          <el-form-item label="抽取与改写模型"><el-input v-model="draft.llm_extract_model" maxlength="128" /></el-form-item>
        </el-form>
        <div class="ops-block ops-note">服务地址、密钥、模拟模式和向量模型由服务器环境配置。更换向量模型后需要将文档重新入库。</div>
        <div class="ops-note tip">{{ config.llm_mock ? '模拟测试仅验证本地流程。' : '测试会向已配置的模型发送简短请求，可能产生费用。' }}{{ changes ? ' 请先保存更改再测试。' : '' }}</div>
      </section>
      <section class="ops-panel">
        <h2>检索参数</h2>
        <div class="ops-between" v-for="opt in switches" :key="opt.key">
          <span>{{ opt.label }}</span><el-switch :aria-label="opt.label" v-model="draft[opt.key]" :disabled="busy || testing"/>
        </div>
        <div class="ops-between" v-for="opt in numbers" :key="opt.key">
          <span>{{ opt.label }}</span>
          <el-input-number v-model="draft[opt.key]" :aria-label="opt.label" :min="opt.min" :max="opt.max" :step="opt.step" :precision="opt.step === 1 ? 0 : 2" :disabled="busy || testing"/>
        </div>
      </section>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { Cable, Save } from 'lucide-vue-next'
import { ElMessage, ElButton, ElForm, ElFormItem, ElInput, ElInputNumber, ElSkeleton, ElSwitch } from 'element-plus'
import { getSettings, saveSettings, testSettings, health } from '../../api/admin'
import { confirmAction, errorText, report } from './admin'
import type { AdminSettings, RetrievalSettings } from '../../types'

const config = ref<AdminSettings>()
const draft = ref<RetrievalSettings>()
const service = ref<Awaited<ReturnType<typeof health>>>()
const testing = ref(false)
const busy = ref(false)
const error = ref('')
const connection = ref('')
const changes = computed(() => {
  if (!draft.value || !config.value) return null
  const entries = Object.entries(draft.value).filter(([k,v]) => v !== config.value?.[k as keyof RetrievalSettings])
  return entries.length ? Object.fromEntries(entries) : null
})
const switches = [
  { key:'enable_query_rewrite', label:'多轮问题改写' },
  { key:'enable_bm25', label:'关键词检索（BM25）' },
  { key:'enable_rerank', label:'检索结果重排' },
] as const
const numbers = [
  { key:'retrieval_vector_top_k', label:'向量召回数', min:1, max:100, step:1 },
  { key:'context_max_chunks', label:'最大片段数', min:1, max:20, step:1 },
  { key:'graph_hops', label:'图谱跳数', min:1, max:2, step:1 },
  { key:'low_confidence_threshold', label:'低置信度阈值', min:0, max:1, step:0.01 },
] as const
onBeforeRouteLeave(to => !changes.value || to.name === 'admin-login' || confirmAction('还有未保存的更改，离开后会丢失。', '放弃更改'))
async function load() {
  error.value = ''
  try {
    const [data, status] = await Promise.all([getSettings(), health()])
    service.value = status
    config.value = data
    const { llm_mock, llm_base_url, llm_embedding_dim, llm_embedding_model, ...editable } = data
    draft.value = editable
  } catch (e) { error.value = errorText(e) }
}
async function save() {
  if (!changes.value || !draft.value || busy.value) return
  if (!draft.value.llm_chat_model.trim() || !draft.value.llm_extract_model.trim() || numbers.some(opt => !Number.isFinite(draft.value?.[opt.key]))) {
    ElMessage.warning('请完整填写参数')
    return
  }
  busy.value = true
  try {
    await saveSettings(changes.value)
    ElMessage.success('设置已生效')
    connection.value = ''
    await load()
  } catch (e) { report(e) }
  finally { busy.value = false }
}
async function test() {
  testing.value = true
  connection.value = ''
  try {
    const data = await testSettings()
    connection.value = (data.llm_mock ? '本地模拟测试通过' : '模型连接成功') + ' · 耗时 ' + data.latency_ms + ' ms'
  } catch (e) { report(e) }
  finally { testing.value = false }
}
onMounted(load)
</script>
<style scoped>
.settings { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px }
.system { display:grid; grid-template-columns:1fr 1.4fr .7fr; gap:14px; padding:18px 0; overflow-wrap:anywhere }
.system .ops-note { margin-bottom:4px }
.tip { margin-top:16px }
.result { color:var(--ame-brand); margin-top:12px; font-size:13px; font-weight:600 }
.settings h2 { margin-bottom:16px }
.settings .ops-between { padding:10px 0; border-bottom:1px solid var(--ame-border) }
.settings .ops-between:last-child { border:0 }
.el-input-number { width:130px }
@container (max-width:760px) {
 .settings, .system { grid-template-columns:minmax(0,1fr) }
}
</style>
