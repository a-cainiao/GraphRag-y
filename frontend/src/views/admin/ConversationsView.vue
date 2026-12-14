<template>
  <div class="ops-heading">
    <div><h1>对话管理</h1><p>按对话标题或内容查询，展开客服回答查看检索依据。</p></div>
    <el-button @click="load()"><RefreshCw :size="16"/>刷新</el-button>
  </div>
  <section class="ops-panel">
    <form class="ops-tools" @submit.prevent="load(1)">
      <el-input v-model="query" :prefix-icon="Search" placeholder="搜索标题、问题或回答" maxlength="100" clearable @clear="load(1)" />
      <el-button native-type="submit">查询</el-button>
    </form>
    <PagedList class="threads" v-bind="{ loading, current, size, total, error }" @load="load">
      <template #empty>没有匹配的对话</template>
      <div class="ops-item ops-labels"><span>会话</span><span>消息</span><span>创建时间</span><span>操作</span></div>
      <div class="ops-item" v-for="row in rows" :key="row.id">
        <div class="ops-row"><span class="ops-icon"><MessagesSquare :size="17"/></span><button class="ops-link" @click="open(row.id)">{{ row.title }}</button></div>
        <span>{{ row.message_count }} 条</span>
        <span class="ops-note">{{ date(row.created_at) }}</span>
        <el-button link type="primary" @click="open(row.id)">查看对话</el-button>
      </div>
    </PagedList>
  </section>
  <el-drawer v-model="drawer" :title="active?.title || '对话详情'" size="min(700px,100%)" destroy-on-close>
    <el-skeleton v-if="busy" animated />
    <div v-else-if="failure" class="ops-error">{{ failure }}</div>
    <div v-else-if="active?.messages.length" class="ops-stack">
      <section v-for="msg in active.messages" :key="msg.id" :id="'trace-msg-' + msg.id" class="ops-block" :class="msg.role">
        <div class="ops-between">
          <strong>{{ msg.role === 'user' ? '访客' : 'Ame 客服' }}</strong>
          <span class="ops-note">{{ date(msg.created_at) }}</span>
        </div>
        <p class="ops-copy">{{ msg.content || '尚未生成内容' }}</p>
        <template v-if="msg.role === 'assistant'">
          <div class="ops-row ops-note prompt-meta">
            <span>{{ msg.model }}</span>
            <span v-if="msg.latency_ms != null">{{ msg.latency_ms }} ms</span>
            <span v-if="msg.status !== 'complete'">{{ state[msg.status] || msg.status }}</span>
            <span v-if="msg.low_confidence" class="ops-status partial">低置信度</span>
            <span v-if="msg.feedback_rating">{{ msg.feedback_rating === 1 ? '有帮助' : '没解决' }}</span>
          </div>
          <details v-if="msg.retrieval_context && Object.keys(msg.retrieval_context).length" :open="target === msg.id">
            <summary>检索详情 · {{ msg.retrieval_context.chunks?.length || 0 }} 个片段</summary>
            <div class="ops-stack traces">
              <div v-if="msg.retrieval_context.rewritten_query">检索问题 · {{ msg.retrieval_context.rewritten_query }}</div>
              <div v-if="msg.retrieval_context.query_entities?.length" class="ops-row">命中实体
                <RouterLink class="ops-link" v-for="e in msg.retrieval_context.query_entities" :key="e.id" :to="{path:'/admin/graph',query:{q:e.name}}">{{ e.name }}</RouterLink>
              </div>
              <div v-if="msg.retrieval_context.timings_ms" class="ops-row ops-note">
                <span v-for="(value,key) in msg.retrieval_context.timings_ms" :key="key">{{ timing[key] || key }} {{ value }} ms</span>
              </div>
              <details v-if="msg.retrieval_context.relations?.length">
                <summary>图谱关系 · {{ msg.retrieval_context.relations.length }}</summary>
                <div v-for="(r,i) in msg.retrieval_context.relations" :key="i">{{ r.source_name }} → {{ r.type }} → {{ r.target_name }}</div>
              </details>
              <details v-for="(c,i) in msg.retrieval_context.chunks" :key="c.chunk_id">
                <summary>[{{ c.no || i + 1 }}] {{ c.document_title || '片段 #' + c.chunk_id }} {{ c.heading_path }}</summary>
                <div class="ops-row ops-note">
                  <span v-if="c.via_graph">图谱召回</span>
                  <span v-if="c.cosine != null">余弦 {{ c.cosine }}</span>
                  <span v-if="c.bm25 != null">BM25 {{ c.bm25 }}</span>
                  <span v-if="c.rrf != null">RRF {{ c.rrf }}</span>
                  <span v-if="c.score != null">综合分 {{ c.score }}</span>
                </div>
                <p class="ops-copy">{{ c.content || '此片段未保存原文' }}</p>
              </details>
            </div>
          </details>
          <span v-else class="ops-note">无检索记录</span>
        </template>
      </section>
    </div>
    <div v-else class="ops-empty">该对话没有消息</div>
  </el-drawer>
</template>

<script setup lang="ts">
import { ElButton, ElDrawer, ElInput, ElSkeleton } from 'element-plus'
import { ref, onMounted, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import { RefreshCw, MessagesSquare, Search } from 'lucide-vue-next'
import { getAdminConversation, listAdminConversations } from '../../api/admin'
import { date, usePage, errorText } from './admin'
import PagedList from './PagedList.vue'

const query = ref('')
const { rows, loading, current, size, total, load, error } = usePage(
  (page, size) => listAdminConversations({ page, size, q: query.value.trim() || undefined }),
)
const state: Record<string,string> = { streaming:'生成中', cancelled:'已停止', failed:'生成失败' }
const timing: Record<string,string> = {
  rewrite:'改写', embedding_and_entities:'向量化与实体识别', search:'检索', generation:'生成',
}
const drawer = ref(false)
const active = ref<Awaited<ReturnType<typeof getAdminConversation>>>()
const target = ref<number>()
const busy = ref(false)
const failure = ref('')
const route = useRoute()
let seq = 0
async function open(id: number, messageId?: number) {
  const request = ++seq
  busy.value = drawer.value = true
  failure.value = ''
  active.value = undefined
  target.value = messageId
  try {
    const result = await getAdminConversation(id)
    if (request === seq) active.value = result
  } catch (e) { if (request === seq) failure.value = errorText(e) }
  finally { if (request === seq) busy.value = false }
  if (messageId) {
    await nextTick()
    document.getElementById('trace-msg-' + messageId)?.scrollIntoView({ block: 'start' })
  }
}
onMounted(() => {
  if (Number(route.query.id)) void open(Number(route.query.id), Number(route.query.message))
})
</script>
<style scoped>
.threads { --columns:minmax(0,1fr) 90px 160px 88px }
.threads .ops-link { flex:1 }
.user { background:var(--ame-tint) }
.prompt-meta { margin-top:12px }
details { margin:8px 0 0; font-size:13px }
summary { color:var(--ame-brand); cursor:pointer; padding:6px 0; font-weight:500 }
.traces { gap:8px; padding:10px 14px; background:var(--ame-surface); border-radius:10px }
.traces details { margin:0; border-top:1px solid var(--ame-border); padding-top:4px }
</style>
