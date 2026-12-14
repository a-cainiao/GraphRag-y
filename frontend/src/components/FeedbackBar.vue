<template>
  <button :disabled="busy || message.feedbackRating === 1" :aria-pressed="message.feedbackRating === 1" @click="vote(1)">
    <ThumbsUp :size="15" />有帮助
  </button>
  <button :disabled="busy || message.feedbackRating === -1" :aria-pressed="message.feedbackRating === -1" @click="show = true">
    <ThumbsDown :size="15" />没解决
  </button>
  <el-dialog v-model="show" title="哪里还需要改进？" width="min(400px, 92vw)" append-to-body>
    <el-select v-model="reason" aria-label="反馈原因" placeholder="选择原因（可选）" clearable>
      <el-option label="没有回答我的问题" value="no_answer" />
      <el-option label="回答错误" value="wrong" />
      <el-option label="内容过时" value="outdated" />
      <el-option label="答非所问" value="irrelevant" />
      <el-option label="不够完整" value="incomplete" />
      <el-option label="其他" value="other" />
    </el-select>
    <el-input
      v-model="comment" type="textarea" :rows="3" aria-label="补充说明"
      placeholder="补充说明（可选）" maxlength="500" show-word-limit style="margin-top: 14px"
    />
    <template #footer>
      <el-button @click="show = false">取消</el-button>
      <el-button type="primary" :loading="busy" @click="vote(-1)">提交反馈</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage, ElButton, ElDialog, ElInput, ElOption, ElSelect } from 'element-plus'
import { ThumbsDown, ThumbsUp } from 'lucide-vue-next'
import { useChatStore } from '../stores/chat'
import type { ChatMessage } from '../types'

const props = defineProps<{ message: ChatMessage }>()
const store = useChatStore()
const show = ref(false)
const busy = ref(false)
const reason = ref('')
const comment = ref('')

async function vote(rating: number) {
  if (busy.value) return
  busy.value = true
  try {
    if (rating === -1) await store.rate(props.message, rating, reason.value || undefined, comment.value.trim() || undefined)
    else await store.rate(props.message, rating)
    show.value = false
    reason.value = comment.value = ''
    ElMessage.success({ message: '感谢你的反馈', offset: 72, duration: 1600 })
  } catch {
    ElMessage.error('反馈未提交，请稍后重试。')
  } finally {
    busy.value = false
  }
}
</script>
