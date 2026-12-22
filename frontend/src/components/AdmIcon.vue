<template>
  <svg :width="size" :height="size" viewBox="0 0 24 24" fill="none"
       stroke="currentColor" :stroke-width="width" stroke-linecap="round" stroke-linejoin="round"
       aria-hidden="true">
    <template v-if="name === 'grid'">
      <rect x="3" y="3" width="7" height="7" rx="1.6" />
      <rect x="14" y="3" width="7" height="7" rx="1.6" />
      <rect x="3" y="14" width="7" height="7" rx="1.6" />
      <rect x="14" y="14" width="7" height="7" rx="1.6" />
    </template>
    <template v-else-if="name === 'users'">
      <path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" />
      <circle cx="9" cy="7" r="4" />
      <path d="M22 21v-2a4 4 0 0 0-3-3.87" />
      <path d="M16 3.13a4 4 0 0 1 0 7.75" />
    </template>
    <template v-else-if="name === 'heart'">
      <path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8l8.8 8.8 8.8-8.8a5.5 5.5 0 0 0 0-7.8z" />
    </template>
    <template v-else-if="name === 'masks'">
      <circle cx="12" cy="12" r="9" />
      <path d="M8 14s1.6 2.2 4 2.2 4-2.2 4-2.2" />
      <path d="M9 9.2h.01M15 9.2h.01" />
    </template>
    <template v-else-if="name === 'message'">
      <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
    </template>
    <template v-else-if="name === 'layers'">
      <path d="M12 2 2 7l10 5 10-5-10-5z" />
      <path d="m2 17 10 5 10-5" />
      <path d="m2 12 10 5 10-5" />
    </template>
    <template v-else-if="name === 'sliders'">
      <path d="M4 21v-7M4 10V3M12 21v-9M12 8V3M20 21v-5M20 12V3" />
      <path d="M1 14h6M9 8h6M17 16h6" />
    </template>
    <template v-else-if="name === 'spark'">
      <path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1" />
      <circle cx="12" cy="12" r="3.4" />
    </template>
    <template v-else-if="name === 'arrow-left'">
      <path d="M19 12H5M12 19l-7-7 7-7" />
    </template>
    <template v-else-if="name === 'arrow-right'">
      <path d="M5 12h14m-6-6 6 6-6 6" />
    </template>
    <template v-else-if="name === 'plus'">
      <path d="M12 5v14M5 12h14" />
    </template>
    <template v-else-if="name === 'close'">
      <path d="m6 6 12 12M18 6 6 18" />
    </template>
    <template v-else-if="name === 'menu'">
      <path d="M4 6h16M4 12h16M4 18h16" />
    </template>
    <template v-else-if="name === 'leaf'">
      <path d="M5 17C1 8 9 4 20 4c0 11-5 18-14 14m-2 3L15 10" />
    </template>
    <template v-else-if="name === 'book'">
      <path d="M12 6C9 4 5 4 3 5v14c3-1 6-1 9 1 3-2 6-2 9-1V5c-2-1-6-1-9 1Zm0 0v14" />
    </template>
    <template v-else-if="name === 'box'">
      <path d="M12 3 3.5 7.5v9L12 21l8.5-4.5v-9L12 3Zm0 9 8.5-4.5M12 12 3.5 7.5M12 12v9" />
    </template>
    <template v-else-if="name === 'chart'">
      <path d="M3 4v16h18M8 15v-3m5 3V8m5 7v-5" />
    </template>
    <template v-else-if="name === 'history'">
      <path d="M3 12a9 9 0 1 1 2.6 6.4M3 6v6h6m3-5v5l3 2" />
    </template>
    <template v-else-if="name === 'edit'">
      <path d="m14 5 5 5M4 20l4.5-1 11-11a2 2 0 0 0 0-3l-.5-.5a2 2 0 0 0-3 0l-11 11L4 20Z" />
    </template>
    <template v-else-if="name === 'image'">
      <rect x="3" y="3" width="18" height="18" rx="3" />
      <circle cx="9" cy="9" r="2" />
      <path d="m21 16-5-5L5 21" />
    </template>
    <template v-else-if="name === 'mic'">
      <rect x="9" y="3" width="6" height="12" rx="3" />
      <path d="M5 11v1a7 7 0 0 0 14 0v-1m-7 8v3m-3 0h6" />
    </template>
    <template v-else-if="name === 'send'">
      <path d="M12 20V4m-6 6 6-6 6 6" />
    </template>
    <template v-else-if="name === 'logout'">
      <path d="M10 4H5v16h5m4-12 4 4-4 4m-5-4h9" />
    </template>
    <template v-else>
      <circle cx="12" cy="12" r="9" />
    </template>
  </svg>
</template>

<script setup>
defineProps({
  name: { type: String, default: 'dot' },
  size: { type: [Number, String], default: 18 },
  width: { type: [Number, String], default: 1.7 },
})
</script>
