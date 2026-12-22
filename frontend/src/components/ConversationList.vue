<template>
  <section class="history-panel" aria-label="会话历史">
    <div class="history-header">
      <h2>会话历史</h2>
      <button v-if="dismissible" class="ui-icon-button" type="button" aria-label="关闭会话历史" @click="$emit('close')">
        <AdmIcon name="close" />
      </button>
    </div>
    <div class="history-new">
      <button type="button" class="ui-button primary" :disabled="busy" @click="$emit('create')">
        <AdmIcon name="plus" :size="16" /> 新建对话
      </button>
    </div>
    <div class="history-list" :aria-busy="loading">
      <p v-if="loading" role="status">加载中…</p>
      <p v-else-if="!sessions.length">还没有历史对话</p>
      <div v-for="s in sessions" :key="s.id" class="history-item" :class="{ current: currentId === s.id }">
        <button class="history-select" type="button" :aria-current="currentId === s.id ? 'true' : undefined"
                :disabled="busy" @click="$emit('open', s.id)">
          <ProfileAvatar class="history-symbol" :src="personas[s.persona_id]?.avatar" icon="message" :icon-size="15" />
          <span><b>{{ s.title }}</b><small>{{ dateText(s.updated_at) }}</small></span>
        </button>
        <button type="button" class="ui-icon-button history-delete" :disabled="busy"
                :aria-label="`删除对话「${s.title}」`" title="删除对话" @click="$emit('remove', s)">
          <AdmIcon name="close" :size="15" />
        </button>
      </div>
    </div>
    <slot name="footer" />
  </section>
</template>

<script setup>
import AdmIcon from './AdmIcon.vue'
import ProfileAvatar from './ProfileAvatar.vue'
defineProps({
  sessions: { type: Array, required: true },
  personas: { type: Object, required: true },
  currentId: { type: Number, default: null },
  busy: Boolean,
  loading: Boolean,
  dismissible: Boolean,
})
defineEmits(['close', 'create', 'open', 'remove'])
const day = new Intl.DateTimeFormat('zh-CN', { month: 'numeric', day: 'numeric' })
function dateText(value) {
  const date = value ? new Date(value) : null
  return date && Number.isFinite(date.getTime()) ? day.format(date) : ''
}
</script>

<style scoped>
.history-panel { display: flex; flex-direction: column; gap: 13px; height: 100%; min-width: 0; min-height: 0; padding: 16px 11px 12px; }
.history-header { min-height: 32px; display: flex; align-items: center; justify-content: space-between; padding: 0 5px; }
.history-header h2 { font-size: 14px; font-weight: 750; }
.history-new { padding: 0 4px; }
.history-new button { width: 100%; }
.history-list { flex: 1; overflow: auto; padding: 0 2px 4px; }
.history-list p { padding: 10px 4px; color: var(--text-soft); font-size: 12px; text-align: center; }
.history-item { display: flex; align-items: center; border-radius: 9px; padding-right: 2px; margin: 2px 0; }
.history-item.current { background: var(--primary-soft); }
.history-item:hover:not(.current) { background: var(--surface-hover); }
.history-select {
  display: flex; align-items: center; flex: 1; gap: 8px; min-width: 0; border: 0;
  border-radius: 8px; color: var(--text); text-align: left; padding: 8px 5px 8px 7px; background: transparent;
}
.history-select > span:last-child { min-width: 0; display: grid; }
.history-select b { font-size: 12px; font-weight: 650; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.history-select small { font-size: 11px; color: var(--text-soft); }
.history-symbol {
  width: 26px; height: 26px; flex: none; display: grid; place-items: center;
  object-fit: cover; border-radius: 7px; background: var(--card); color: var(--primary);
}
.history-delete { width: 26px; height: 29px; }
.history-delete:hover:not(:disabled) { color: var(--danger); background: var(--card); }
@media (hover: hover) {
  .history-delete { opacity: 0; }
  .history-item:is(:hover, :focus-within) .history-delete { opacity: 1; }
}
</style>
