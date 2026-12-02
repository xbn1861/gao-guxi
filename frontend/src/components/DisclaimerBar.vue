<script setup>
defineProps({
  source: { type: String, default: null },
  updatedAt: { type: String, default: null },
  note: { type: String, default: null },
})
</script>

<template>
  <footer class="border-t border-terminal-line bg-terminal-panel px-4 py-2">
    <div class="mx-auto flex max-w-[1600px] flex-wrap items-center gap-x-4 gap-y-1 text-xs text-terminal-gray">
      <span v-if="source">数据源：{{ source }}</span>
      <span v-if="updatedAt">更新时间：{{ updatedAt }}</span>
      <span v-if="note" class="opacity-80">{{ note }}</span>
      <span class="ml-auto text-terminal-gold">数据仅供参考，不构成投资建议</span>
    </div>
  </footer>
</template>
