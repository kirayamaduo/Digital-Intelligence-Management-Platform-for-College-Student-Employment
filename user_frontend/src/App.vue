<template>
  <router-view />
  <ToastHost />
</template>

<script setup lang="ts">
import { onMounted, onBeforeUnmount } from 'vue'
import { useAuthStore } from './stores/auth'
import ToastHost from './components/ToastHost.vue'
import { toast, dismissToast } from './utils/toast'

const authStore = useAuthStore()
let offlineToastId = -1

function onOffline() {
  offlineToastId = toast.error('网络已断开，请检查网络连接', { dedupeKey: 'net-offline', duration: 0 })
}
function onOnline() {
  if (offlineToastId > 0) {
    dismissToast(offlineToastId)
    offlineToastId = -1
  }
  toast.success('网络已恢复', { dedupeKey: 'net-online' })
}

onMounted(() => {
  authStore.checkAuth()
  window.addEventListener('offline', onOffline)
  window.addEventListener('online', onOnline)
})

onBeforeUnmount(() => {
  window.removeEventListener('offline', onOffline)
  window.removeEventListener('online', onOnline)
})
</script>
