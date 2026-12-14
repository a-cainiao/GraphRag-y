<template>
  <div class="ops-heading">
    <div><h1>知识图谱</h1><p>共 {{ graph.total_nodes }} 个实体 · {{ graph.total_edges }} 条关系</p></div>
    <el-button @click="reset"><Scan :size="16"/>全局视图</el-button>
  </div>
  <section class="ops-panel">
    <form class="ops-tools" @submit.prevent="load">
      <el-input v-model="query" placeholder="搜索名称或别名" :prefix-icon="Search" clearable maxlength="128" @clear="load"/>
      <el-select v-model="category" placeholder="实体类型" clearable aria-label="实体类型" @change="load">
        <el-option v-for="(item, key) in categories" :key="key" :value="key" :label="item.label"/>
      </el-select>
      <el-select v-model="depth" aria-label="查询范围" @change="load">
        <el-option :value="1" label="一跳邻域"/><el-option :value="2" label="二跳邻域"/>
      </el-select>
      <el-button type="primary" native-type="submit">查询</el-button>
    </form>
    <div v-if="error" class="ops-inline-error">{{ error }}<el-button @click="load">重试</el-button></div>
    <div v-else v-loading="loading">
      <template v-if="graph.nodes.length">
        <div class="ops-between legend">
          <div class="ops-row">
            <span v-for="type in present" :key="type"><i :style="{background:categories[type]?.color}"/>{{ categories[type]?.label || type }}</span>
          </div>
          <el-button link type="primary" @click="list = !list">{{ list ? '图谱视图' : '节点列表' }} · {{ graph.nodes.length }}</el-button>
        </div>
        <GraphCanvas v-if="!list" :nodes="graph.nodes" :edges="graph.edges" :seed-ids="graph.seed_ids" @node-click="show"/>
        <div v-else class="ops-list nodes">
          <div class="ops-item ops-labels"><span>名称与别名</span><span>类型</span><span>提及次数</span><span>操作</span></div>
          <div class="ops-item" v-for="n in graph.nodes" :key="n.id">
            <div><button class="ops-link" @click="show(n.id)">{{ n.name }}</button><div class="ops-note">{{ n.aliases?.join('、') }}</div></div>
            <span>{{ categories[n.entity_type]?.label }}</span>
            <span class="ops-note">{{ n.mention_count }} 次</span>
            <el-button link type="primary" @click="show(n.id)">查看详情</el-button>
          </div>
        </div>
      </template>
      <div class="ops-empty" v-else-if="!loading">没有匹配的实体，请更换关键词或实体类型。</div>
      <el-skeleton v-else animated />
    </div>
  </section>

  <el-drawer v-model="drawer" :title="entity?.name || '实体详情'" size="min(490px,100%)" destroy-on-close>
    <el-skeleton v-if="busy" animated />
    <div v-else-if="entity" class="ops-stack">
      <div class="ops-between">
        <span class="ops-note">{{ categories[entity.entity_type]?.label }} · 提及 {{ entity.mention_count }} 次 · 权重 {{ entity.weight }}</span>
        <el-button @click="prepareMerge"><Merge :size="14"/>合并实体</el-button>
      </div>
      <div v-if="entity.description">{{ entity.description }}</div>
      <div v-if="entity.aliases?.length" class="ops-note">别名 · {{ entity.aliases.join('、') }}</div>
      <h2 class="ops-subhead">关联关系 · {{ entity.neighbors.length }}</h2>
      <div v-for="n of entity.neighbors" :key="n.relation_id" class="ops-block">
        <div class="ops-row">
          <span>{{ n.direction === 'out' ? '→' : '←' }} {{ n.relation_type }}</span>
          <button class="ops-link" @click="show(n.other_id)">{{ n.other_name }}</button>
        </div>
        <details v-if="n.evidence?.length">
          <summary>关系证据 · {{ n.evidence_count }} 条{{ n.evidence_count > n.evidence.length ? '（展示前 5 条）' : '' }}</summary>
          <div v-for="part in n.evidence" :key="part.chunk_id" class="evidence">
            <div class="ops-note">{{ part.document_title }} · {{ part.heading_path }}</div>
            <div class="ops-copy">{{ part.content }}</div>
          </div>
        </details>
        <span v-else class="ops-note">暂无原文证据</span>
      </div>
      <h2 class="ops-subhead">知识来源 · {{ entity.chunks.length }}</h2>
      <div v-for="part of entity.chunks" :key="part.chunk_id" class="ops-block">
        <span class="ops-note">{{ part.document_title }} · {{ part.heading_path }}</span>
        <p class="ops-copy">{{ part.content }}</p>
      </div>
    </div>
  </el-drawer>
  <el-dialog v-model="mergeDialog" title="合并实体" width="440px">
    <div class="ops-stack">
      <div>将「{{ entity?.name }}」的别名、关系和证据移至另一个同类型实体。</div>
      <el-select v-model="target" placeholder="搜索并选择保留的实体" filterable remote :remote-method="lookup" :loading="looking">
        <el-option v-for="item in options" :key="item.id" :label="item.name" :value="item.id" />
      </el-select>
    </div>
    <template #footer>
      <el-button @click="mergeDialog = false">取消</el-button>
      <el-button type="primary" :loading="merging" :disabled="!target" @click="merge">合并</el-button>
    </template>
  </el-dialog>
</template>
<script setup lang="ts">
import { computed, ref, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { Search, Scan, Merge } from 'lucide-vue-next'
import { ElMessage, ElButton, ElDialog, ElDrawer, ElInput, ElOption, ElSelect, ElSkeleton, ElLoadingDirective as vLoading } from 'element-plus'
import { getEntity, getGraph, listEntities, mergeEntities, type GraphData } from '../../api/admin'
import type { EntityDetail, GraphNode } from '../../types'
import { categories, confirmAction, errorText, report } from './admin'
import GraphCanvas from '../../components/GraphCanvas.vue'

const query = ref(String(useRoute().query.q || ''))
const category = ref('')
const depth = ref(1)
const graph = ref<GraphData>({ nodes:[], edges:[], seed_ids:[], total_edges:0, total_nodes:0 })
const loading = ref(true)
const error = ref('')
const list = ref(false)
const present = computed(() => Array.from(new Set(graph.value.nodes.map(n => n.entity_type))))
const drawer = ref(false)
const busy = ref(false)
const entity = ref<EntityDetail>()
let sequence = 0
async function load() {
  const request = ++sequence
  loading.value = true
  error.value = ''
  try {
    const next = await getGraph({q:query.value.trim() || undefined, entity_type:category.value || undefined, depth:depth.value, limit:120})
    if (request === sequence) graph.value = next
  } catch (e) { if (request === sequence) error.value = errorText(e) }
  finally { if (request === sequence) loading.value = false }
}
function reset() {
  query.value = category.value = ''
  depth.value = 1
  list.value = false
  void load()
}
let detailSequence = 0
async function show(id: number) {
  const request = ++detailSequence
  busy.value = drawer.value = true
  try {
    const result = await getEntity(id)
    if (request === detailSequence) entity.value = result
  } catch (e) {
    if (request === detailSequence) { report(e); drawer.value = false }
  } finally { if (request === detailSequence) busy.value = false }
}
const mergeDialog = ref(false)
const target = ref<number>()
const options = ref<GraphNode[]>([])
const merging = ref(false)
const looking = ref(false)
let lookupSequence = 0
async function lookup(term: string) {
  const request = ++lookupSequence
  looking.value = true
  try {
    const result = await listEntities({ search:term.trim() || undefined, entity_type:entity.value?.entity_type })
    if (request === lookupSequence) options.value = result.items.filter(e => e.id !== entity.value?.id)
  } catch (e) { report(e) }
  finally { if (request === lookupSequence) looking.value = false }
}
function prepareMerge() {
  target.value = undefined
  options.value = []
  mergeDialog.value = true
  void lookup('')
}
async function merge() {
  const keep = options.value.find(e => e.id === target.value)
  const origin = entity.value
  if (!origin || !keep || merging.value) return
  if (!await confirmAction('将「' + origin.name + '」合并至「' + keep.name + '」。操作无法撤销。', '确认合并')) return
  merging.value = true
  try {
    await mergeEntities(origin.id, keep.id)
    mergeDialog.value = false
    ElMessage.success('合并完成')
    query.value = keep.name
    category.value = keep.entity_type
    await Promise.all([show(keep.id),load()])
  } catch (e) { report(e) }
  finally { merging.value = false }
}
onMounted(load)
</script>
<style scoped>
.legend { margin-bottom:12px; color:var(--ame-muted); font-size:13px }
.legend span { display:inline-flex; align-items:center; gap:5px }
.legend i { width:9px; height:9px; border-radius:50% }
.nodes { --columns:minmax(0,1fr) 100px 110px 100px }
summary { color:var(--ame-muted); cursor:pointer; font-size:13px; margin-top:6px }
.evidence { border-top:1px solid var(--ame-border); margin-top:10px; padding-top:10px; font-size:13px }
</style>
