<template>
  <div class="ops-heading">
    <div><h1>数据概览</h1><p>查看客服表现，跟进反馈和文档任务。</p></div>
    <el-button :loading="loading" @click="load"><RefreshCw :size="15"/>刷新数据</el-button>
  </div>
  <div v-if="error" class="ops-inline-error">{{ error }}<el-button @click="load">重试</el-button></div>
  <el-skeleton v-else-if="!stats" animated :rows="8" />
  <div v-else class="ops-stack overview">
    <div class="metrics">
      <RouterLink v-for="item in metrics" :key="item.label" class="ops-panel metric" :to="item.to">
        <div class="ops-between"><span>{{ item.label }}</span><span class="ops-icon"><component :is="item.icon" :size="18"/></span></div>
        <strong>{{ item.value }}</strong>
        <div class="ops-note">{{ item.sub }}</div>
      </RouterLink>
    </div>
    <div class="columns">
      <section class="ops-panel">
        <div class="ops-between"><h2>近七天问答 <small class="ops-note">UTC</small></h2><div class="ops-note legend"><i/>提问<i/>回答</div></div>
        <div class="chart" v-if="peak">
          <div class="day" v-for="day in stats.trend" :key="day.date">
            <div class="bars">
              <div class="bar" :style="{height: day.questions * 100 / peak + '%'}" :aria-label="'提问 ' + day.questions"><span>{{ compact.format(day.questions) }}</span></div>
              <div class="bar" :style="{height: day.answered * 100 / peak + '%'}" :aria-label="'回答 ' + day.answered"><span>{{ compact.format(day.answered) }}</span></div>
            </div>
            <span>{{ day.date.slice(5).replace('-', '/') }}</span>
          </div>
        </div>
        <div v-else class="no-chart"><ChartColumn :size="32" /><span>近七天还没有问答记录</span><RouterLink class="ops-link" to="/chat">开始提问</RouterLink></div>
      </section>
      <section class="ops-panel todo">
        <h2>待办事项</h2>
        <RouterLink v-for="item in tasks" :key="item.label" :to="item.to">
          <span class="ops-icon"><component :is="item.icon" :size="17"/></span>
          <span>{{ item.label }}</span><strong>{{ item.value }}</strong><ChevronRight :size="15"/>
        </RouterLink>
      </section>
    </div>
    <div class="columns">
      <section class="ops-panel">
        <div class="ops-between"><h2>高频引用片段</h2><RouterLink class="ops-link" to="/admin/documents">知识文档</RouterLink></div>
        <div v-if="!stats.top_cited_chunks.length" class="ops-empty">暂无引用记录</div>
        <div v-for="c in stats.top_cited_chunks" :key="c.chunk_id" class="rank">
          <div><strong>{{ c.document_title }}</strong><div class="ops-note">{{ c.heading_path || '正文' }} · #{{ c.chunk_id }}</div></div>
          <span class="ops-note">权重 {{ c.weight }}<br/>赞 {{ c.pos_count }} · 踩 {{ c.neg_count }}</span>
          <strong>{{ c.cited_count }} 次</strong>
        </div>
      </section>
      <section class="ops-panel">
        <div class="ops-between"><h2>高频实体</h2><RouterLink class="ops-link" to="/admin/graph">知识图谱</RouterLink></div>
        <div class="ops-note summary">{{ stats.entities }} 个实体 · {{ stats.relations }} 条关系</div>
        <div v-if="!stats.top_entities.length" class="ops-empty">暂无实体</div>
        <RouterLink v-for="e in stats.top_entities" :key="e.id" class="rank" :to="{ path:'/admin/graph', query:{ q:e.name } }">
          <span class="ops-clip">{{ e.name }}</span>
          <span class="ops-note">{{ categories[e.entity_type]?.label || e.entity_type }}</span>
          <strong>{{ e.mention_count }} 次</strong>
        </RouterLink>
      </section>
    </div>
  </div>
</template>
<script setup lang="ts">
import { ElButton, ElSkeleton } from 'element-plus'
import { computed, onMounted, ref } from 'vue'
import { Database, MessagesSquare, BookOpenCheck, Heart, ChartColumn, ThumbsUp, Clock, CircleAlert, ChevronRight, RefreshCw } from 'lucide-vue-next'
import { getStatsOverview } from '../../api/admin'
import { categories, errorText } from './admin'
import type { StatsOverview } from '../../types'
const stats = ref<StatsOverview>()
const error = ref('')
const loading = ref(false)
const compact = new Intl.NumberFormat('zh-CN', { notation: 'compact', maximumFractionDigits: 1 })
const peak = computed(() => Math.max(0, ...stats.value?.trend.flatMap(day => [day.answered, day.questions]) ?? []))
const percent = (v: number | null) => v == null ? '—' : (v * 100).toFixed(1) + '%'
const metrics = computed(() => {
  const s = stats.value
  if (!s) return []
  return [
    { label: '累计会话', icon: MessagesSquare, value: s.conversations, sub: s.messages + ' 条消息', to:'/admin/conversations' },
    { label: '知识命中率', icon: BookOpenCheck, value: percent(s.hit_rate), sub: '有知识依据的回答占比', to:'/admin/conversations' },
    { label: '用户满意度', icon: Heart, value: percent(s.satisfaction), sub: '赞 ' + s.feedback.up + ' · 踩 ' + s.feedback.down, to:'/admin/feedback?status=all' },
    { label: '知识文档', icon: Database, value: s.documents, sub: s.chunks + ' 个知识片段', to:'/admin/documents' },
  ]
})
const tasks = computed(() => [
  { label:'待审查反馈', icon: ThumbsUp, value:stats.value?.feedback.pending, to:'/admin/feedback' },
  { label:'待完成任务', icon: Clock, value:stats.value?.pending_jobs, to:'/admin/jobs' },
  { label:'失败任务', icon: CircleAlert, value:stats.value?.failed_jobs, to:'/admin/jobs?status=failed' },
])
async function load() {
  error.value = ''
  loading.value = true
  try { stats.value = await getStatsOverview() }
  catch (e) { error.value = errorText(e) }
  finally { loading.value = false }
}
onMounted(load)
</script>
<style scoped>
.overview { gap:18px; font-variant-numeric: tabular-nums }
.columns, .metrics { display:grid; gap:18px; grid-template-columns:minmax(0,1.6fr) minmax(270px,1fr) }
.metrics { grid-template-columns:repeat(4,minmax(0,1fr)) }
.metric, .todo a, a.rank { text-decoration:none; color:var(--ame-text) }
.metric { padding:16px 20px; transition: border-color .18s ease }
.metric:hover { border-color:var(--ame-brand) }
.metric .ops-between { color:var(--ame-muted); gap:4px }
.metric strong { display:block; margin:6px 0 3px; line-height:1.3; font-size:clamp(23px,3cqw,30px); letter-spacing:-.5px }
.metric:nth-child(2) .ops-icon { color:light-dark(#376cb9,#a4ccff); background:color-mix(in srgb,#3487fc 10%,var(--ame-surface)) }
.metric:nth-child(3) .ops-icon { color:light-dark(#a34a65,#ffadce); background:color-mix(in srgb,#ee6c9c 12%,var(--ame-surface)) }
.todo { display:flex; flex-direction:column; gap:12px }
.todo a, .rank { display:flex; align-items:center; gap:12px; padding:13px 0; border-bottom:1px solid var(--ame-border); overflow-wrap:anywhere }
.todo a { flex:1 }
.todo strong { margin-left:auto; font-size:18px }
.todo a:last-child,.rank:last-child { border:0 }
.todo a:hover, a.rank:hover { color:var(--ame-brand) }
.rank :first-child { flex:1 }
.rank { font-size:13px }
.rank > strong { text-align:right; color:var(--ame-brand); min-width:45px }
.summary { margin: 5px 0 }
.chart { display:flex; height:190px; margin-top:26px; font-size:12px; color:var(--ame-muted) }
.day { text-align:center; flex:1; min-width:0 }
.bars { display:flex; align-items:flex-end; justify-content:center; gap:3px; height:calc(100% - 26px); border-bottom:1px solid var(--ame-border); margin-bottom:6px; background:repeating-linear-gradient(to top,transparent, transparent calc(25% - 1px), var(--ame-border) 25%) }
.bar { position:relative; width:30%; max-width:22px; border-radius:5px 5px 0 0 }
.bar, .legend i { background:color-mix(in srgb,#4291cd 70%, var(--ame-surface)) }
.bar + .bar, .legend i:last-child { background:var(--ame-brand) }
.legend { display:flex; align-items:center; gap:6px }
.legend i { height:9px; width:9px; border-radius:3px; margin-left:8px }
.bar span { position:absolute; left:50%; transform:translateX(-50%); top:-20px; white-space:nowrap }
.no-chart { min-height:200px; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:10px; color:var(--ame-muted); font-size:13px }
@container (max-width:760px) {
 .columns, .metrics, .overview { gap:12px }
 .columns { grid-template-columns:minmax(0,1fr) }
 .metrics { grid-template-columns:repeat(2,minmax(0,1fr)) }
 .metric { padding:12px }
 .metric .ops-icon { width:26px; height:26px }
}
@container (max-width:420px) {
 .chart { font-size:10px }
 .bar span { writing-mode:vertical-rl; top:auto; bottom:100%; margin-bottom:4px }
 .chart { margin-top:56px }
}
</style>
