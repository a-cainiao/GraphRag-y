<template>
  <div class="ops-heading">
    <div><h1>任务中心</h1><p>查看文档入库进度，定位失败步骤并重新处理。</p></div>
    <el-button @click="load()"><RefreshCw :size="16"/>刷新</el-button>
  </div>
  <section class="ops-panel">
    <form class="ops-tools" @submit.prevent="load(1)">
      <el-input v-model="query" :prefix-icon="Search" placeholder="搜索文档标题或文件名" maxlength="200" clearable @clear="load(1)" />
      <el-select v-model="status" placeholder="全部状态" clearable aria-label="任务状态" @change="load(1)">
        <el-option v-for="(label,key) in statuses" :key="key" :value="key" :label="label"/>
      </el-select>
      <el-button native-type="submit">查询</el-button>
      <span v-if="rows.some(row => isActive(row.status))" class="ops-note">处理中的任务自动刷新</span>
    </form>
    <PagedList class="jobs" v-bind="{ loading, current, size, total, error }" @load="load">
      <template #empty>暂无符合条件的任务</template>
      <div class="ops-item ops-labels"><span>任务 / 文档</span><span>状态</span><span>创建时间</span><span>耗时</span><span>操作</span></div>
      <div v-for="j in rows" :key="j.id" class="ops-item">
        <div><button class="ops-link" @click="id = j.id">#{{ j.id }} · {{ j.document_title }}</button><div class="ops-note">{{ j.document_filename }}</div></div>
        <div><span class="ops-status" :class="j.status">{{ statuses[j.status] }}</span>
          <div class="ops-note" v-if="j.step && isActive(j.status)">{{ steps[j.step] }}</div>
          <div class="ops-note" v-if="j.failed_chunks?.length">{{ j.failed_chunks.length }} 个片段失败</div>
        </div>
        <span class="ops-note">{{ date(j.created_at) }}</span>
        <span class="ops-note">{{ elapsed(j.started_at, j.finished_at) }}</span>
        <el-button link type="primary" @click="id = j.id">{{ canRetry(j.status) ? '详情与重试' : '查看详情' }}</el-button>
      </div>
    </PagedList>
  </section>
  <JobDetails :id="id" @close="id = null" @retry="id = $event; load(1)" @finish="load()" />
</template>
<script setup lang="ts">
import { ElButton, ElInput, ElOption, ElSelect } from 'element-plus'
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import { RefreshCw, Search } from 'lucide-vue-next'
import { listJobs } from '../../api/admin'
import { date, elapsed, steps, statuses, isActive, canRetry, usePage } from './admin'
import JobDetails from './JobDetails.vue'
import PagedList from './PagedList.vue'

const route = useRoute()
const status = ref(String(route.query.status || ''))
const query = ref('')
const id = ref<number | null>(Number(route.query.id) || null)
const { rows, loading, current, size, total, load, error } = usePage(
  (page, size) => listJobs({ page, size, q: query.value.trim() || undefined, status: status.value || undefined }),
  items => items.some(j => isActive(j.status)),
)
</script>
<style scoped>
.jobs { --columns: minmax(0,1fr) 110px 144px 86px 88px }
</style>
