<script setup>
import { ref, onMounted } from 'vue'

defineProps({
  date: { type: String, default: null },   // 数据日期（来自 data.json）
  teny: { type: Number, default: null },   // 10Y 国债收益率 %
  stats: { type: Object, default: () => ({}) },
  loading: { type: Boolean, default: false },
})
const emit = defineEmits(['refresh'])

/* 主题切换：auto 跟随系统深浅色（macOS/Windows 通用）；
   light/dark 手动固定，优先于系统设置，localStorage 记住选择 */
const THEME_KEY = 'gaoxi-theme'
const theme = ref('auto')

function applyTheme(val) {
  const root = document.documentElement
  if (val === 'light' || val === 'dark') root.dataset.theme = val
  else delete root.dataset.theme   // auto：交给 CSS 媒体查询跟随系统
}
function setTheme(val) {
  theme.value = val
  applyTheme(val)
  try { localStorage.setItem(THEME_KEY, val) } catch (e) {}
}
onMounted(() => {
  try {
    const saved = localStorage.getItem(THEME_KEY)
    if (saved === 'light' || saved === 'dark' || saved === 'auto') theme.value = saved
  } catch (e) {}
  applyTheme(theme.value)
})
</script>

<template>
  <header class="glass-nav sticky top-0 z-40 border-b border-terminal-line px-4 py-3">
    <div class="mx-auto flex max-w-[1200px] flex-wrap items-center gap-x-5 gap-y-2">
      <div class="flex items-center gap-2">
        <span class="text-lg">📈</span>
        <span class="text-base font-semibold tracking-tight">三池点金</span>
        <span class="rounded-full border border-terminal-line px-2 py-px text-[11px] text-terminal-gray">稳者收息 · 进者逐涨 · 质者藏锋</span>
      </div>

      <div class="text-sm text-terminal-gray">
        数据更新于
        <span class="tabular-nums text-terminal-gray">{{ date || '--' }}</span>
      </div>

      <div v-if="teny !== null" class="text-sm text-terminal-gray">
        10Y国债 <span class="tabular-nums">{{ teny }}%</span>
      </div>

      <div class="text-sm text-terminal-gray">
        入池 <span class="tabular-nums text-terminal-red">{{ stats.zangu ?? 0 }}</span>
        / 候选 <span class="tabular-nums">{{ stats.total ?? 0 }}</span>
      </div>

      <div class="segmented ml-auto" role="group" aria-label="主题">
        <button :class="{ on: theme === 'light' }" title="固定浅色主题" @click="setTheme('light')">浅色</button>
        <button :class="{ on: theme === 'auto' }" title="跟随系统深浅色" @click="setTheme('auto')">自动</button>
        <button :class="{ on: theme === 'dark' }" title="固定深色主题" @click="setTheme('dark')">深色</button>
      </div>

      <button
        class="rounded-full bg-terminal-blue px-4 py-1.5 text-sm font-medium text-white transition-opacity hover:opacity-85 disabled:opacity-50"
        :disabled="loading"
        @click="emit('refresh')"
      >
        <span :class="loading ? 'inline-block animate-spin' : ''">⟳</span> 刷新
      </button>
    </div>
  </header>
</template>
