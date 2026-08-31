<template>
  <div class="feedback-bar">
    <template v-if="rating === null">
      <span class="btn" title="有帮助" @click="$emit('rate', 1)">👍</span>
      <span class="btn" title="没帮助" @click="openDislike = true">👎</span>
    </template>
    <span v-else-if="rating === 1" class="done">👍 已反馈</span>
    <span v-else class="done">👎 已反馈</span>

    <el-dialog v-model="openDislike" title="告诉我们哪里不好" width="360px">
      <el-select v-model="reason" placeholder="选择原因（可选）" clearable style="width: 100%">
        <el-option label="没有回答我的问题" value="no_answer" />
        <el-option label="回答错误" value="wrong" />
        <el-option label="内容过时" value="outdated" />
        <el-option label="答非所问" value="irrelevant" />
        <el-option label="不够完整" value="incomplete" />
        <el-option label="其他" value="other" />
      </el-select>
      <el-input
        v-model="comment"
        type="textarea"
        :rows="2"
        placeholder="补充说明（可选）"
        style="margin-top: 10px"
      />
      <template #footer>
        <el-button @click="openDislike = false">取消</el-button>
        <el-button type="primary" @click="confirm">提交</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'

defineProps<{ rating: number | null }>()
const emit = defineEmits<{ (e: 'rate', rating: number, reason?: string, comment?: string): void }>()

const openDislike = ref(false)
const reason = ref('')
const comment = ref('')

function confirm() {
  openDislike.value = false
  emit('rate', -1, reason.value || undefined, comment.value || undefined)
  reason.value = ''
  comment.value = ''
}
</script>

<style scoped>
.feedback-bar {
  margin-top: 8px;
  display: flex;
  gap: 12px;
  font-size: 13px;
}
.btn {
  cursor: pointer;
  opacity: 0.55;
  transition: opacity 0.15s;
}
.btn:hover {
  opacity: 1;
}
.done {
  color: #c0c4cc;
  font-size: 12px;
}
</style>
