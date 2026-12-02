<script setup>
const props = defineProps({ tag: { type: String, required: true } })

// docs/03 §3 Tag 徽标样式 + 色彩语义（红=达标/高危，橙=杠类，灰=中性）
const STYLE = {
  国: 'border border-terminal-red text-terminal-red',        // 红色描边空心
  区: 'border border-terminal-orange text-terminal-orange',  // 橙色描边 + 角标 -8
  红减: 'bg-terminal-red text-white',                        // 红底白字实心
  红降: 'bg-terminal-red text-white',
  橙杠: 'bg-terminal-orange text-white',                     // 橙底白字实心
  现金流恶化: 'bg-terminal-red text-white',
  异常高息: 'bg-terminal-red text-white',
  PB历史低位: 'border border-terminal-gold text-terminal-gold',
}

function style() {
  const t = props.tag
  if (STYLE[t]) return STYLE[t]
  if (t.startsWith('断档')) return 'bg-terminal-orange text-white'
  return 'border border-terminal-line text-terminal-gray'    // 兕底灰描边
}
</script>

<template>
  <span
    class="inline-flex items-center rounded px-1.5 py-px text-[11px] leading-4"
    :class="style()"
  >
    {{ tag }}<span v-if="tag === '区'" class="ml-0.5 text-[10px] opacity-70">-8</span>
  </span>
</template>
