<template>
  <RouterView v-slot="{ Component, route: page }">
    <WorkspaceShell v-if="Component && page.name !== 'login' && !page.meta.admin">
      <component :is="Component" />
    </WorkspaceShell>
    <component :is="Component" v-else-if="Component" />
  </RouterView>
</template>

<script setup>
import { onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import WorkspaceShell from './components/WorkspaceShell.vue'
import { useAuthStore } from './stores/auth'

const route = useRoute()
const auth = useAuthStore()
const titles = {
  login: '登录', chat: '对话', profile: '情绪档案', account: '个人信息',
  forum: '社区', 'post-editor': '写文章', post: '帖子', personas: '角色广场',
  vrm: '3D 陪伴', knowledge: '知识库', 'knowledge-detail': '知识文章',
  heal: '疗愈室', fortune: '测测',
}

watch(() => route.name, name => {
  const title = route.meta.title || titles[name]
  document.title = title ? `${title} · 治愈小窝` : '治愈小窝'
}, { immediate: true })

onMounted(() => {
  if (auth.isLogin) void auth.fetchProfile()
})
</script>
