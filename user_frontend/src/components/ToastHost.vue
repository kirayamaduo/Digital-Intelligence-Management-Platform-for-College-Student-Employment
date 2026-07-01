<template>
  <Teleport to="body">
    <div class="toast-host" aria-live="polite" aria-atomic="true">
      <TransitionGroup name="toast">
        <div
          v-for="t in toasts"
          :key="t.id"
          class="toast-item"
          :class="`toast-${t.type}`"
          role="status"
          @click="dismissToast(t.id)"
        >
          <span class="toast-icon" aria-hidden="true">{{ iconOf(t.type) }}</span>
          <span class="toast-msg">{{ t.message }}</span>
          <button class="toast-close" aria-label="关闭提示" @click.stop="dismissToast(t.id)">✕</button>
        </div>
      </TransitionGroup>
    </div>
  </Teleport>
</template>

<script setup lang="ts">
import { toasts, dismissToast, type ToastType } from '../utils/toast'

function iconOf(type: ToastType): string {
  switch (type) {
    case 'success': return '✓'
    case 'error': return '✕'
    case 'warning': return '!'
    default: return 'i'
  }
}
</script>

<style scoped>
.toast-host {
  position: fixed;
  top: 20px;
  left: 50%;
  transform: translateX(-50%);
  z-index: 9999;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  pointer-events: none;
  width: max-content;
  max-width: min(92vw, 460px);
}
.toast-item {
  pointer-events: auto;
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 220px;
  max-width: 100%;
  padding: 11px 14px;
  border-radius: 12px;
  background: #fffdf8;
  border: 1px solid rgba(0, 0, 0, 0.08);
  box-shadow: 0 8px 26px rgba(60, 40, 20, 0.16);
  font-size: 14px;
  line-height: 1.4;
  color: #3a352e;
  cursor: pointer;
}
.toast-icon {
  flex: 0 0 auto;
  width: 20px;
  height: 20px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  font-size: 13px;
  font-weight: 700;
  color: #fff;
  background: #8a8a8a;
}
.toast-msg { flex: 1 1 auto; word-break: break-word; }
.toast-close {
  flex: 0 0 auto;
  border: none;
  background: transparent;
  color: rgba(0, 0, 0, 0.35);
  font-size: 13px;
  cursor: pointer;
  padding: 2px 4px;
  line-height: 1;
}
.toast-close:hover { color: rgba(0, 0, 0, 0.6); }

.toast-success .toast-icon { background: #2f9e6f; }
.toast-error .toast-icon { background: #d0503b; }
.toast-warning .toast-icon { background: #d8942f; }
.toast-info .toast-icon { background: #b84d32; }

.toast-error { border-color: rgba(208, 80, 59, 0.35); }
.toast-warning { border-color: rgba(216, 148, 47, 0.35); }

.toast-enter-active, .toast-leave-active { transition: all 0.28s ease; }
.toast-enter-from { opacity: 0; transform: translateY(-12px); }
.toast-leave-to { opacity: 0; transform: translateY(-12px); }
.toast-move { transition: transform 0.28s ease; }
</style>
