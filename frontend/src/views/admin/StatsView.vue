<template>
  <div class="stats-view" v-loading="loading">
    <div class="cards">
      <div v-for="c in cards" :key="c.label" class="card">
        <div class="value">{{ c.value }}</div>
        <div class="label">{{ c.label }}</div>
      </div>
    </div>

    <div class="panels">
      <el-card class="panel">
        <template #header>高频实体（图谱核心概念）</template>
        <el-table :data="stats?.top_entities || []" size="small">
          <el-table-column prop="name" label="实体" min-width="120" />
          <el-table-column prop="entity_type" label="类型" width="110" />
          <el-table-column prop="mention_count" label="提及次数" width="90" sortable />
        </el-table>
      </el-card>

      <el-card class="panel">
        <template #header>高频引用知识块（含反馈权重）</template>
        <el-table :data="stats?.top_cited_chunks || []" size="small">
          <el-table-column prop="document_title" label="文档" min-width="140" show-overflow-tooltip />
          <el-table-column prop="heading_path" label="位置" min-width="130" show-overflow-tooltip />
          <el-table-column label="引用" width="70" prop="cited_count" sortable />
          <el-table-column label="👍/👎" width="80">
            <template #default="{ row }">{{ row.pos_count }} / {{ row.neg_count }}</template>
          </el-table-column>
          <el-table-column label="权重" width="80">
            <template #default="{ row }">
              <span :class="{ low: row.weight < 0.6, high: row.weight > 1.1 }">{{ row.weight }}</span>
            </template>
          </el-table-column>
        </el-table>
      </el-card>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { getStatsOverview } from '../../api/admin'
import type { StatsOverview } from '../../types'

const stats = ref<StatsOverview | null>(null)
const loading = ref(false)

const cards = computed(() => [
  { label: '知识文档', value: stats.value?.documents ?? '—' },
  { label: '知识块', value: stats.value?.chunks ?? '—' },
  { label: '图谱实体', value: stats.value?.entities ?? '—' },
  { label: '图谱关系', value: stats.value?.relations ?? '—' },
  { label: '会话', value: stats.value?.conversations ?? '—' },
  { label: '消息', value: stats.value?.messages ?? '—' },
  { label: '点赞', value: stats.value?.feedback.up ?? '—' },
  { label: '点踩', value: stats.value?.feedback.down ?? '—' },
])

onMounted(async () => {
  loading.value = true
  try {
    stats.value = await getStatsOverview()
  } finally {
    loading.value = false
  }
})
</script>

<style scoped>
.cards {
  display: grid;
  grid-template-columns: repeat(8, 1fr);
  gap: 12px;
  margin-bottom: 16px;
}
.card {
  background: #fff;
  border-radius: 8px;
  padding: 16px 8px;
  text-align: center;
  border: 1px solid #ebeef5;
}
.value {
  font-size: 22px;
  font-weight: 700;
  color: #409eff;
}
.label {
  font-size: 12px;
  color: #909399;
  margin-top: 4px;
}
.panels {
  display: grid;
  grid-template-columns: 1fr 1.4fr;
  gap: 16px;
}
.low {
  color: #f56c6c;
}
.high {
  color: #67c23a;
}
@media (max-width: 1100px) {
  .cards {
    grid-template-columns: repeat(4, 1fr);
  }
  .panels {
    grid-template-columns: 1fr;
  }
}
</style>
