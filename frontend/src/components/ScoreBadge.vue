<script setup>
defineProps({
  score: { type: Number, default: null },
  // 后端 score_detail：{ detail: {label: +分}, deductions: [[label, -分]], bonus_max }
  detail: { type: Object, default: null },
})
</script>

<template>
  <div v-if="score !== null" class="group relative inline-block">
    <span class="cursor-default text-sm font-semibold tabular-nums">{{ score }}</span>
    <!-- 悬浮气泡：加分绿、扣分红（spec §4 结论分数列） -->
    <div
      v-if="detail && (Object.keys(detail.detail || {}).length || (detail.deductions || []).length)"
      class="invisible absolute right-0 z-30 mt-1 w-60 rounded border border-terminal-line bg-terminal-panel p-3 opacity-0 shadow-xl transition-opacity group-hover:visible group-hover:opacity-100"
    >
      <div class="mb-1.5 flex justify-between text-[11px] text-terminal-gray">
        <span>打分明细</span>
        <span>基础上限 {{ detail.bonus_max }}</span>
      </div>
      <div
        v-for="(pts, label) in detail.detail || {}"
        :key="label"
        class="flex justify-between py-px text-xs"
      >
        <span class="text-terminal-gray">{{ label }}</span>
        <span class="tabular-nums text-terminal-green">+{{ pts }}</span>
      </div>
      <div
        v-for="([label, pts]) in detail.deductions || []"
        :key="label"
        class="flex justify-between py-px text-xs"
      >
        <span class="text-terminal-gray">{{ label }}</span>
        <span class="tabular-nums text-terminal-red">{{ pts }}</span>
      </div>
    </div>
  </div>
  <span v-else class="text-terminal-gray">--</span>
</template>
