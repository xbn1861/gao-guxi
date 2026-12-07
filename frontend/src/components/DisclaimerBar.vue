<script setup>
defineProps({
  source: { type: String, default: null },
  updatedAt: { type: String, default: null },
  dataDate: { type: String, default: null },
  note: { type: String, default: null },
})
</script>

<template>
  <footer class="px-4 pb-8 pt-2">
    <div class="mx-auto flex max-w-[1200px] flex-col items-center gap-1.5 text-center">
      <p class="text-[13px] font-medium text-terminal-gray">数据仅供参考，不构成投资建议</p>
      <p class="text-[11px] text-terminal-gray opacity-60">
        <template v-if="dataDate">底层数据截至 {{ dataDate }}</template>
        <template v-if="source"> · 数据源 {{ source }}</template>
        <template v-if="updatedAt"> · 更新时间 {{ updatedAt }}</template>
        <template v-if="note"> · {{ note }}</template>
      </p>
    </div>
  </footer>
</template>
