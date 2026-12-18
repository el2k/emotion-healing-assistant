import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'

export function useRouteRecord(path) {
  const route = useRoute()
  const record = ref(null)
  const error = ref('')

  watch(() => route.params.id, async (id, _, onCleanup) => {
    record.value = null
    error.value = ''
    if (!id) return
    const controller = new AbortController()
    onCleanup(() => controller.abort())
    try {
      const { data } = await api.get(`${path}/${id}`, { signal: controller.signal })
      if (!controller.signal.aborted) record.value = data
    } catch (err) {
      if (!controller.signal.aborted) error.value = err.response?.data?.detail || '加载失败，请重试'
    }
  }, { immediate: true })

  return { record, error }
}
