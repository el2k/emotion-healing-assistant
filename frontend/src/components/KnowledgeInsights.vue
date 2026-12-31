<template>
  <section class="a-card insights">
    <header>
      <h2>对话检索反馈</h2>
      <select v-model.number="days" class="a-input" aria-label="统计周期" @change="load">
        <option :value="7">近 7 天</option>
        <option :value="30">近 30 天</option>
      </select>
      <button class="a-btn mini ghost" :disabled="busy" @click="load">刷新</button>
    </header>
    <p v-if="busy" role="status">正在读取统计…</p>
    <p v-else-if="error" role="alert">暂时无法读取统计，请稍后刷新。</p>
    <template v-else-if="report">
      <div class="numbers">
        <span>实际检索 <b>{{ attempts }}</b></span>
        <span>命中 <b>{{ totals.hit }}</b></span>
        <span>未命中 <b>{{ totals.miss }}</b></span>
        <span>主动跳过 <b>{{ totals.skip }}</b></span>
        <span>用户标记不相关 <b>{{ totals.irrelevant }}</b></span>
      </div>
      <p v-if="!attempts">这段时间还没有实际检索。后台试搜和主动跳过均不计入检索次数。</p>
      <template v-else>
        <p>命中率 {{ (100 * totals.hit / attempts).toFixed(1) }}% · 已评价 {{ totals.relevant + totals.irrelevant }} 次。未评价不计入相关，未命中也可能是合理排除。</p>
        <details open>
          <summary>按主题查看缺口</summary>
          <div class="a-table-wrap">
            <table class="a-table">
              <thead><tr><th>主题</th><th>未命中</th><th>命中</th><th>相关</th><th>不相关</th></tr></thead>
              <tbody>
                <tr v-for="row in report.topics" :key="row.topic">
                  <td>{{ row.topic }}</td><td>{{ row.miss }}</td><td>{{ row.hit }}</td>
                  <td>{{ row.relevant }}</td><td>{{ row.irrelevant }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
        <details v-if="report.references.length">
          <summary>查看命中版本 · 优先展示不相关反馈较多的 10 项</summary>
          <div class="a-table-wrap">
            <table class="a-table">
              <thead><tr><th>当前标题</th><th>命中版本</th><th>命中</th><th>相关</th><th>不相关</th><th>复核</th></tr></thead>
              <tbody>
                <tr v-for="row in report.references" :key="row.id + '-' + row.revision">
                  <td>{{ row.title }}</td><td>v{{ row.revision }}</td><td>{{ row.hit }}</td>
                  <td>{{ row.relevant }}</td><td>{{ row.irrelevant }}</td>
                  <td><button class="a-btn mini ghost" @click="$emit('review', row)">版本记录</button></td>
                </tr>
              </tbody>
            </table>
          </div>
        </details>
      </template>
    </template>
  </section>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { api } from '../api'

defineEmits(['review'])
const days = ref(7)
const report = ref(null)
const busy = ref(false)
const error = ref(false)
const totals = computed(() => report.value?.totals)
const attempts = computed(() => totals.value.hit + totals.value.miss)
let request = 0
async function load() {
  const id = ++request
  busy.value = true
  error.value = false
  try {
    const { data } = await api.get('/admin/knowledge/insights', { params: {days: days.value} })
    if (id === request) report.value = data
  } catch {
    if (id === request) error.value = true
  } finally {
    if (id === request) busy.value = false
  }
}
onMounted(load)
</script>

<style scoped>
.insights { padding:16px 20px; margin-bottom:18px; }
header,.numbers { display:flex; align-items:center; flex-wrap:wrap; gap:10px; }
h2 { font-size:16px; margin:0 auto 0 0; }
select.a-input { width:auto; }
.numbers { gap:10px 26px; margin:14px 0 8px; font-size:13px; }
b { margin-left:4px; color:#25624f; font-size:18px; font-variant-numeric:tabular-nums; }
p { color:#716980; font-size:13px; margin:8px 0 0; line-height:1.6; }
summary { cursor:pointer; font-size:14px; padding:12px 0; font-weight:600; }
details { border-top:1px solid #e9e5ef; margin-top:10px; }
</style>
