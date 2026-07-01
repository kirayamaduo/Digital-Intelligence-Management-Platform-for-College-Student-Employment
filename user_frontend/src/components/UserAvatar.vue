<template>
  <div class="user-avatar" :style="sizeStyle">
    <img v-if="src" :src="src" :alt="name" @error="onError" />
    <span v-else>{{ initial }}</span>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'

const props = defineProps<{ src?: string | null; name?: string; size?: number }>()
const broken = ref(false)

watch(() => props.src, () => { broken.value = false })

const src = computed(() => (broken.value ? '' : (props.src || '')))
const initial = computed(() => (props.name || '?').trim().slice(0, 1).toUpperCase())
const sizeStyle = computed(() => {
  const s = `${props.size || 40}px`
  return { width: s, height: s, fontSize: `${(props.size || 40) * 0.4}px` }
})

function onError() { broken.value = true }
</script>

<style scoped>
.user-avatar {
  border-radius: 50%;
  background: var(--bg-tertiary, #eee);
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 600;
  color: var(--text-secondary);
  flex-shrink: 0;
  overflow: hidden;
}
.user-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
</style>
