<template>
  <section class="kb-probe">
    <header>
      <strong>{{ draftId ? '草稿试搜' : '聊天试搜' }}</strong>
      <span>{{ draftId ? '仅在本次检索中替换该条目' : '已启用内容' }} · 小窝首轮模拟 · 不调用模型</span>
    </header>
    <form @submit.prevent="search">
      <input class="a-input" v-model="message" aria-label="试搜问题" maxlength="400" placeholder="输入用户原话，例如「睡前总想明天的事，怎么办？」" />
      <button class="a-btn" :disabled="loading || !message.trim()">{{ loading ? '检索中…' : '试搜' }}</button>
    </form>
    <p v-if="error" class="error">{{ error }}</p>
    <div v-if="result" class="report" aria-live="polite">
      <span class="a-tag" :class="{ off: !result.hit }">{{ labels[result.status] }}</span>
      <span>{{ result.reason }}</span>
      <span v-if="draftId && result.hit && result.articles[0].id !== draftId"> · 其他内容更匹配</span>
      <article v-for="a in result.articles" :key="a.id">
        <b>{{ a.title }} · {{ a.section_title }}</b>
        <small>{{ a.id === draftId ? '草稿' : '已启用' }} v{{ a.revision }}</small>
        <div>{{ a.section }}</div>
      </article>
    </div>
  </section>
</template>

<script setup>
import { ref, watch } from 'vue'
import { api } from '../api'
const props = defineProps({ draftId: Number })
const message = ref(''), loading = ref(false), error = ref(''), result = ref(null)
const labels = { hit: '命中', miss: '资料不足', skip: '跳过' }
let request = 0
watch([message, () => props.draftId], () => {
  request++
  result.value = null
  error.value = ''
  loading.value = false
})
async function search() {
  const id = ++request
  loading.value = true
  result.value = null
  error.value = ''
  try {
    const { data } = await api.post('/admin/knowledge/search', { message: message.value.trim(), draft_id: props.draftId })
    if (id === request) result.value = data
  } catch (e) {
    if (id === request) error.value = e.response?.data?.detail || '试搜失败'
  } finally {
    if (id === request) loading.value = false
  }
}
</script>

<style scoped>
.kb-probe { margin-bottom:18px; padding:18px; border-radius:16px; background:white; border:1px solid #e9e5f7 }
header, form { display:flex; align-items:center; gap:12px }
header { flex-wrap:wrap; margin-bottom:12px; font-size:15px }
header span,small { font-size:12px; color:#736b8c }
input { flex:1; min-width:0 }
.report { margin-top:14px; font-size:13px; line-height:1.8; overflow-wrap:anywhere }
.report > span,article b { margin-right:8px }
article { margin-top:10px; border-left:3px solid #70b59a; padding:10px 14px; background:#f4faf7 }
article div { white-space:pre-wrap; margin-top:4px }
.error { color:#ba304b }
</style>
