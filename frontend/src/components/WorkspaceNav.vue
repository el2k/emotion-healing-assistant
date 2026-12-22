<template>
  <div class="workspace-nav">
    <div class="brand-row">
      <RouterLink class="nav-brand" to="/" @click="emit('close')">
        <BrandMark /><span>治愈小窝</span>
      </RouterLink>
      <button v-if="mobile" type="button" class="ui-icon-button" aria-label="关闭导航" @click="emit('close')">
        <AdmIcon name="close" />
      </button>
    </div>
    <nav class="nav-scroll" aria-label="主导航">
      <section v-for="group in groups" :key="group.label" class="nav-group">
        <h2>{{ group.label }}</h2>
        <RouterLink v-for="item in group.items" :key="item.to" :to="item.to" class="nav-link"
                    :class="{ current: item.routes.includes(route.name) }"
                    :aria-current="item.routes.includes(route.name) ? 'page' : undefined" @click="emit('close')">
          <AdmIcon :name="item.icon" :size="17" /><span>{{ item.label }}</span>
        </RouterLink>
      </section>
      <RouterLink v-if="auth.isAdmin" to="/admin" class="nav-link" @click="emit('close')">
        <AdmIcon name="grid" :size="17" /><span>管理后台</span>
      </RouterLink>
    </nav>
    <div class="nav-footer">
      <button class="nav-link pet-toggle" type="button" :aria-pressed="pet" @click="emit('update:pet', !pet); emit('close')">
        <AdmIcon name="masks" :size="17" /><span>桌面宠物</span><span class="switch" aria-hidden="true"></span>
      </button>
      <div class="account-row">
        <RouterLink to="/account" class="account-link" @click="emit('close')">
          <ProfileAvatar class="nav-avatar" :src="imageAvatar ? auth.avatar : ''"
                         :text="(!imageAvatar && auth.avatar) || auth.nickname?.[0] || '我'" />
          <span class="account-meta"><b>{{ auth.nickname || '我的账户' }}</b><small>个人信息</small></span>
        </RouterLink>
        <button type="button" class="ui-icon-button" aria-label="退出登录" title="退出登录" @click="logout">
          <AdmIcon name="logout" :size="17" />
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import AdmIcon from './AdmIcon.vue'
import BrandMark from './BrandMark.vue'
import ProfileAvatar from './ProfileAvatar.vue'

defineProps({ mobile: Boolean, pet: Boolean })
const emit = defineEmits(['close', 'update:pet'])
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const imageAvatar = computed(() => /^(\/uploads\/|https?:\/\/|data:image\/)/i.test(auth.avatar))
const groups = [
  { label: '陪伴', items: [
    { label: '对话', icon: 'message', to: '/', routes: ['chat'] },
    { label: '3D 陪伴', icon: 'box', to: '/vrm', routes: ['vrm'] },
    { label: '角色广场', icon: 'masks', to: '/personas', routes: ['personas'] },
    { label: '疗愈室', icon: 'heart', to: '/heal', routes: ['heal'] },
  ] },
  { label: '探索', items: [
    { label: '情绪档案', icon: 'chart', to: '/profile', routes: ['profile'] },
    { label: '知识库', icon: 'book', to: '/knowledge', routes: ['knowledge', 'knowledge-detail'] },
    { label: '社区', icon: 'users', to: '/forum', routes: ['forum', 'post', 'post-editor'] },
    { label: '测测', icon: 'spark', to: '/fortune', routes: ['fortune'] },
  ] },
]

function logout() {
  emit('close')
  auth.logout()
  void router.replace({ name: 'login' })
}
</script>

<style scoped>
.workspace-nav {
  height: 100%; min-height: 0; display: grid; grid-template-rows: auto minmax(0, 1fr) auto;
  gap: 23px; padding: 22px 14px 12px; background: var(--sidebar); border-right: 1px solid var(--border);
}
.brand-row { display: flex; justify-content: space-between; align-items: center; padding-inline: 5px; }
.nav-brand { display: flex; align-items: center; gap: 10px; color: var(--text); font-size: 16px; font-weight: 750; }
.nav-scroll { overflow-y: auto; }
.nav-group + .nav-group { margin-top: 20px; }
.nav-group h2 { font-size: 11px; font-weight: 650; letter-spacing: .09em; color: var(--text-soft); padding: 0 10px 6px; }
.nav-link {
  display: flex; width: 100%; min-height: 40px; gap: 10px; align-items: center;
  padding: 7px 10px; margin-bottom: 2px; border-radius: 9px;
  color: var(--text-soft); font-size: 13px; text-align: left;
}
.nav-link:hover { color: var(--text); background: var(--surface-hover); }
.nav-link.current { font-weight: 650; color: var(--primary-ink); background: var(--primary-soft); }
.nav-scroll > .nav-link { margin-top: 14px; }
.pet-toggle { border: 0; background: transparent; }
.switch { margin-left: auto; width: 29px; height: 17px; border-radius: 12px; background: var(--border-strong); padding: 2px; }
.switch::before { content: ''; display: block; width: 13px; height: 13px; border-radius: 50%; background: white; }
.pet-toggle[aria-pressed='true'] .switch { background: var(--primary); }
.pet-toggle[aria-pressed='true'] .switch::before { margin-left: auto; }
.account-row { border-top: 1px solid var(--border); margin-top: 6px; padding-top: 9px; display: flex; align-items: center; }
.account-link { display: flex; flex: 1; align-items: center; gap: 9px; min-width: 0; color: var(--text); padding: 5px; border-radius: 8px; }
.account-link:hover { background: var(--surface-hover); }
.nav-avatar {
  display: grid; place-items: center; flex: none; width: 34px; height: 34px; background: var(--primary-soft);
  border-radius: 50%; overflow: hidden; color: var(--primary-ink); font-size: 14px;
}
.account-meta { display: grid; min-width: 0; line-height: 1.45; }
.account-meta b { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 13px; }
.account-meta small { color: var(--text-soft); font-size: 11px; }
</style>
