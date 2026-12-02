<script setup>
defineProps({ value: { type: Number, default: null } })

// docs/03 §4：位置% ≤40% 从容分批绿标，≥90% 等回调灰标，内嵌迷你进度条
function barClass(v) {
  if (v <= 40) return 'bg-terminal-green'
  if (v >= 90) return 'bg-terminal-gray'
  return 'bg-terminal-gold'
}
function textClass(v) {
  if (v <= 40) return 'text-terminal-green'
  if (v >= 90) return 'text-terminal-gray'
  return ''
}
</script>

<template>
  <div v-if="value !== null" class="flex items-center gap-1.5">
    <div class="h-1.5 w-14 overflow-hidden rounded bg-terminal-line">
      <div
        class="h-full rounded"
        :class="barClass(value)"
        :style="{ width: Math.min(100, Math.max(0, value)) + '%' }"
      />
    </div>
    <span class="tabular-nums text-xs" :class="textClass(value)">{{ value }}%</span>
  </div>
  <span v-else class="text-terminal-gray">--</span>
</template>
