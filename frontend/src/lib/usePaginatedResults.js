import { computed, onBeforeUnmount, ref } from 'vue'

export function usePaginatedResults(fetchPage, pageSize = 12) {
  const items = ref([])
  const page = ref(1)
  const total = ref(0)
  const loading = ref(false)
  const error = ref('')
  const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
  let request

  async function load(filters, nextPage = 1) {
    request?.abort()
    const controller = new AbortController()
    request = controller
    loading.value = true
    error.value = ''
    try {
      const data = await fetchPage({ ...filters, page: nextPage, page_size: pageSize }, controller.signal)
      if (controller.signal.aborted) return
      const lastPage = Math.max(1, Math.ceil(data.total / pageSize))
      if (nextPage > lastPage) return load(filters, lastPage)
      items.value = data.items
      total.value = data.total
      page.value = nextPage
    } catch {
      if (!controller.signal.aborted) error.value = '加载失败，请重试'
    } finally {
      if (!controller.signal.aborted) loading.value = false
    }
  }

  onBeforeUnmount(() => request?.abort())
  return { items, page, pageCount, loading, error, load }
}
