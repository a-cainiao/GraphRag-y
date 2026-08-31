<template>
  <div class="graph-view">
    <div class="filter">
      <el-input v-model="query" placeholder="按名称/别名搜索实体（如：华董汇）" clearable style="width: 260px" @keyup.enter="search" />
      <el-select v-model="entityType" placeholder="实体类型" clearable style="width: 150px" @change="search">
        <el-option v-for="t in entityTypes" :key="t" :label="t" :value="t" />
      </el-select>
      <el-select v-model="depth" style="width: 110px" @change="search">
        <el-option label="1 跳邻域" :value="1" />
        <el-option label="2 跳邻域" :value="2" />
      </el-select>
      <el-button type="primary" @click="search">查询</el-button>
      <el-button @click="reset">重置（全局视图）</el-button>
      <span class="summary">{{ graph.total_nodes }} 实体 · {{ graph.total_edges }} 关系</span>
    </div>

    <div class="canvas-wrap">
      <GraphCanvas :nodes="graph.nodes" :edges="graph.edges" :seed-ids="graph.seed_ids" @node-click="openEntity" />
    </div>

    <el-drawer v-model="entityDrawer" :title="entity?.name || ''" size="480px">
      <template v-if="entity">
        <div class="entity-meta">
          <el-tag size="small">{{ entity.entity_type }}</el-tag>
          <span class="mention">被提及 {{ entity.mention_count }} 次 · 权重 {{ entity.weight }}</span>
        </div>
        <p v-if="entity.description" class="desc">{{ entity.description }}</p>
        <div v-if="entity.aliases?.length" class="aliases">
          别名：<el-tag v-for="a in entity.aliases" :key="a" size="small" type="info" effect="plain">{{ a }}</el-tag>
        </div>

        <h4>关联关系</h4>
        <div v-for="(n, i) in entity.neighbors" :key="i" class="neighbor">
          <span class="dir">{{ n.direction === 'out' ? '→' : '←' }}</span>
          <el-link type="primary" @click="openEntityById(n.other_id)">{{ n.other_name }}</el-link>
          <span class="rel">{{ n.relation_type }}</span>
          <span class="evidence" title="证据数">×{{ n.evidence_count }}</span>
        </div>

        <h4>知识来源</h4>
        <div v-for="c in entity.chunks" :key="c.chunk_id" class="chunk">
          <div class="chunk-head">{{ c.document_title }} · {{ c.heading_path }}（{{ c.mention_count }} 次）</div>
          <div class="chunk-body">{{ c.content }}</div>
        </div>
      </template>
    </el-drawer>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import GraphCanvas from '../../components/GraphCanvas.vue'
import { getEntity, getGraph } from '../../api/admin'
import type { GraphData } from '../../api/admin'

const query = ref('')
const entityType = ref('')
const depth = ref(1)
const graph = ref<GraphData>({ nodes: [], edges: [], seed_ids: [], total_nodes: 0, total_edges: 0 })
const entityDrawer = ref(false)
const entity = ref<any>(null)

const entityTypes = ['Product', 'Feature', 'Page', 'Concept', 'Community', 'Command', 'Action', 'Rule', 'Role']

async function load(params: { q?: string; entity_type?: string } = {}) {
  graph.value = await getGraph({ ...params, depth: depth.value, limit: 120 })
}

function search() {
  load({ q: query.value || undefined, entity_type: entityType.value || undefined })
}

function reset() {
  query.value = ''
  entityType.value = ''
  load()
}

async function openEntity(id: number) {
  await openEntityById(id)
}

async function openEntityById(id: number) {
  try {
    entity.value = await getEntity(id)
    entityDrawer.value = true
  } catch {
    ElMessage.error('加载实体失败')
  }
}

onMounted(reset)
</script>

<style scoped>
.graph-view {
  height: 100%;
  display: flex;
  flex-direction: column;
}
.filter {
  display: flex;
  gap: 10px;
  align-items: center;
  margin-bottom: 12px;
  flex-wrap: wrap;
}
.summary {
  color: #909399;
  font-size: 13px;
}
.canvas-wrap {
  flex: 1;
  min-height: 400px;
}
.entity-meta {
  display: flex;
  gap: 12px;
  align-items: center;
}
.mention {
  color: #909399;
  font-size: 13px;
}
.desc {
  color: #606266;
}
.aliases {
  margin-bottom: 8px;
  display: flex;
  gap: 6px;
  align-items: center;
  flex-wrap: wrap;
  font-size: 13px;
}
h4 {
  margin: 16px 0 8px;
}
.neighbor {
  padding: 4px 0;
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 13px;
}
.rel {
  color: #409eff;
  font-size: 12px;
}
.evidence {
  color: #c0c4cc;
  font-size: 12px;
}
.chunk {
  border: 1px solid #ebeef5;
  border-radius: 6px;
  padding: 8px 10px;
  margin-bottom: 8px;
}
.chunk-head {
  font-size: 12px;
  color: #909399;
  margin-bottom: 4px;
}
.chunk-body {
  font-size: 13px;
  color: #303133;
}
</style>
