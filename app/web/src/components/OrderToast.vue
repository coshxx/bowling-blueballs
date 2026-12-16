<script lang="ts">
export interface OrderFeedback {
  text: string;
  error?: boolean;
  canUndo?: boolean;
}
</script>

<script setup lang="ts">
defineProps<{ feedback: OrderFeedback }>();
const emit = defineEmits<{ undo: [] }>();
</script>

<template>
  <div class="toast" :class="{ error: feedback.error }" role="status">
    <span>{{ feedback.text }}</span>
    <button v-if="feedback.canUndo" type="button" @click="emit('undo')">Rückgängig</button>
  </div>
</template>

<style scoped>
.toast {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 0.5rem;
  min-width: 0;
  min-height: 2.75rem;
  padding: 0 0.75rem;
  border-radius: 0.6rem;
  background: #20262e;
  color: #fff;
  font-size: 0.9rem;
  line-height: 1.25;
}
.toast.error {
  background: var(--status-failed);
}
.toast span {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.toast button {
  flex: none;
  width: auto;
  min-height: 44px;
  margin: 0;
  padding: 0 0.25rem;
  border: 0;
  background: none;
  color: #8fd0ff;
  font-size: inherit;
  font-weight: 700;
}
</style>
