<script setup>
defineProps({
  date: { type: String, default: null },   // 数据日期（来自 data.json）
  teny: { type: Number, default: null },   // 10Y 国债收益率 %
  stats: { type: Object, default: () => ({}) },
  loading: { type: Boolean, default: false },
})
const emit = defineEmits(['refresh'])
</script>

<template>
  <header class="border-b border-terminal-line bg-terminal-panel px-4 py-3">
    <div class="mx-auto flex max-w-[1600px] flex-wrap items-center gap-x-5 gap-y-2">
      <div class="flex items-center gap-2">
        <span class="text-lg">�06</span>
        <span class="font-semibold tracking-wide">A股高股息监测</span>
        <span class="rounded border border-terminal-line px-1.5 text-[11px] text-terminal-gray">攒股收息</span>
      </div>

      <div class="text-sm text-terminal-gray">
        数据更新于
        <span class="text-terminal-gray">{{ date || '--' }}</span>
      </div>

      <div v-if="teny !== null" class="text-sm text-terminal-gray">
        10Y国债 <span class="tabular-nums text-terminal-gray">{{ teny }}%</span>
      </div>

      <div class="text-sm text-terminal-gray">
        入池 <span class="tabular-nums text-terminal-red">{{ stats.zangu ?? 0 }}</span>
        / 候选 <span class="tabular-nums text-terminal-gray">{{ stats.total ?? 0 }}</span>
      </div>

      <button
        class="ml-auto rounded border border-terminal-line px-3 py-1 text-sm text-terminal-gray transition-colors hover:border-terminal-blue hover:text-terminal-blue disabled:opacity-50"
        :disabled="loading"
        @click="emit('refresh')"
      >
        <span :class="loading ? 'inline-block animate-spin' : ''">⟳</span> 刷新
      </button>
    </div>
  </header>
</template>
