<script setup>
import { computed } from 'vue'

const props = defineProps({
  rows: { type: Array, required: true },   // 全量行（未按池过滤）
  modelValue: { type: String, default: '全部' },
})
const emit = defineEmits(['update:modelValue'])

const TABS = [
  { key: '全部', color: 'text-terminal-gray' },
  { key: '攒股池', color: 'text-terminal-red' },
  { key: '差一点·等达标', color: 'text-terminal-orange' },
  { key: '优质公司·等好价', color: 'text-terminal-gold' },
  { key: '未入池', color: 'text-terminal-gray' },
]

const counts = computed(() => {
  const c = { 全部: props.rows.length }
  for (const r of props.rows) c[r.pool] = (c[r.pool] || 0) + 1
  return c
})
</script>

<template>
  <div class="flex flex-wrap gap-2">
    <button
      v-for="t in TABS"
      :key="t.key"
      class="rounded border px-3 py-1.5 text-sm transition-colors"
      :class="[
        modelValue === t.key
          ? 'border-terminal-blue bg-terminal-blue/10 ' + t.color
          : 'border-terminal-line text-terminal-gray hover:border-terminal-blue hover:text-terminal-gray',
      ]"
      @click="emit('update:modelValue', t.key)"
    >
      {{ t.key }} <span class="tabular-nums opacity-70">{{ counts[t.key] || 0 }}</span>
    </button>
  </div>
</template>
