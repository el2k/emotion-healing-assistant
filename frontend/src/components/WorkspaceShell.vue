<template>
  <div class="workspace">
    <header class="mobile-bar">
      <RouterLink class="brand" to="/"><BrandMark /><span>治愈小窝</span></RouterLink>
      <button class="ui-icon-button" type="button" aria-label="打开导航" @click="navigation.showModal()">
        <AdmIcon name="menu" :size="22" />
      </button>
    </header>
    <aside class="desktop-nav"><WorkspaceNav v-model:pet="petEnabled" /></aside>
    <dialog ref="navigation" class="navigation-dialog" aria-label="主导航" @click.self="navigation.close()">
      <WorkspaceNav v-model:pet="petEnabled" mobile @close="navigation.close()" />
    </dialog>
    <div id="workspace-content" ref="content" class="workspace-content"><slot /></div>
    <Pet v-if="petEnabled" />
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import AdmIcon from './AdmIcon.vue'
import BrandMark from './BrandMark.vue'
import Pet from './Pet.vue'
import WorkspaceNav from './WorkspaceNav.vue'

const route = useRoute()
const navigation = ref(null)
const content = ref(null)
const petEnabled = ref(localStorage.getItem('eh_show_pet') === '1')
watch(petEnabled, value => localStorage.setItem('eh_show_pet', value ? '1' : '0'))
watch(() => route.fullPath, () => navigation.value?.close())
watch(() => route.path, () => content.value?.scrollTo(0, 0), { flush: 'post' })
</script>

<style scoped>
.workspace {
  --workspace-nav: 218px;
  --mobile-bar: 0px;
  display: grid;
  grid-template-columns: var(--workspace-nav) minmax(0, 1fr);
  height: 100dvh;
  overflow: hidden;
}
.desktop-nav { height: 100%; min-height: 0; }
.workspace-content { min-width: 0; min-height: 0; overflow: auto; }
.mobile-bar, .navigation-dialog { display: none; }
.brand { display: flex; align-items: center; gap: 10px; color: var(--text); font-weight: 750; }
@media (max-width: 820px) {
  .workspace { --mobile-bar: 59px; grid-template: var(--mobile-bar) minmax(0, 1fr) / minmax(0, 1fr); }
  .desktop-nav { display: none; }
  .mobile-bar {
    display: flex; align-items: center; justify-content: space-between;
    padding: 0 15px; border-bottom: 1px solid var(--border); background: var(--card);
  }
  .mobile-bar .brand { --mark-size: 32px; }
  .navigation-dialog[open] {
    display: block; margin: 0; width: min(300px, 85vw); height: 100dvh; max-height: none;
    padding: 0; border: 0; background: var(--sidebar);
  }
  .navigation-dialog::backdrop { background: rgb(15 32 28 / .35); }
}
</style>
