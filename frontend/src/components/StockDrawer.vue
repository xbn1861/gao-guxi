<script setup>
import { computed } from 'vue'
import TagChip from './TagChip.vue'

const props = defineProps({ row: { type: Object, default: null } })
const emit = defineEmits(['close'])

// 防陷阱因子：每项 {label, bad, note}
const traps = computed(() => {
  const r = props.row
  if (!r) return []
  return [
    {
      label: '现金流恶化',
      bad: !!r.cashflow_bad,
      note: r.np_ocf_basis === 'na_bank_insurance'
        ? '不适用(银保)'
        : r.ocf_to_np != null
          ? `净现比 ${r.ocf_to_np}（≥0.8 达标）`
          : r.np_ocf_basis === 'na_field_missing' ? '数据缺失' : '净现比缺失',
    },
    {
      label: r.div_gap_count > 0 ? `分红断档 ${r.div_gap_count} 年` : '分红断档',
      bad: r.div_gap_count > 0,
      note: r.div_gap_count > 0 ? '近 5 年内存在无分红年份' : '近 5 年每年分红',
    },
    {
      label: '近一年无分红',
      bad: !!r.no_recent_dividend,
      note: r.no_recent_dividend ? '最近年度未派息' : '最近年度有派息',
    },
    {
      label: '异常高息',
      bad: !!r.fake_high_yield,
      note: r.fake_high_yield ? '股息率异常偏高，警惕不可持续' : '股息率处于正常区间',
    },
  ]
})

const gates = computed(() => {
  const r = props.row
  if (!r?.gates) return []
  return Object.entries(r.gates).map(([k, v]) => ({ key: k, pass: !!v }))
})

const details = computed(() => {
  let d = props.row?.score_detail
  if (typeof d === 'string') {
    try { d = JSON.parse(d) } catch { d = null }
  }
  if (!d) return { bonus: [], deductions: [], total: props.row?.score_total ?? '—', bonusMax: 103 }
  return {
    bonus: Object.entries(d.detail || {}),          // [label, pts]
    deductions: d.deductions || [],                 // [label, pts]（负数）
    total: d.total ?? props.row?.score_total,
    bonusMax: d.bonus_max || 103,
  }
})
</script>

<template>
  <div
    v-if="row"
    class="fixed inset-0 z-40 flex justify-end bg-black/50"
    @click.self="emit('close')"
  >
    <aside class="h-full w-full max-w-xl overflow-y-auto border-l border-terminal-line bg-terminal-bg p-5 shadow-2xl">
      <!-- 头部 -->
      <div class="mb-4 flex items-start justify-between">
        <div>
          <div class="flex items-center gap-2">
            <h2 class="text-lg font-semibold">{{ row.name }}</h2>
            <span class="text-sm text-terminal-gray">{{ row.symbol }}</span>
            <span class="rounded border border-terminal-line px-1.5 text-xs text-terminal-gray">{{ row.industry }}</span>
          </div>
          <div class="mt-1 flex flex-wrap gap-1">
            <TagChip v-for="t in row.tags" :key="t" :tag="t" />
          </div>
        </div>
        <button
          class="rounded border border-terminal-line px-2 py-0.5 text-terminal-gray hover:border-terminal-red hover:text-terminal-red"
          @click="emit('close')"
        >✕</button>
      </div>

      <!-- 防陷阱因子 -->
      <section class="mb-4 rounded-2xl bg-terminal-panel p-4">
        <h3 class="mb-2 text-sm font-medium text-terminal-gray">防陷阱因子</h3>
        <ul class="space-y-1.5">
          <li v-for="t in traps" :key="t.label" class="flex items-center justify-between gap-2 text-sm">
            <span :class="t.bad ? 'text-terminal-red' : 'text-terminal-green'">
              {{ t.bad ? '⚠' : '✓' }} {{ t.label }}
            </span>
            <span class="text-xs text-terminal-gray">{{ t.note }}</span>
          </li>
        </ul>
      </section>

      <!-- 四大门槛 -->
      <section class="mb-4 rounded-2xl bg-terminal-panel p-4">
        <h3 class="mb-2 text-sm font-medium text-terminal-gray">四大门槛</h3>
        <div class="flex flex-wrap gap-2">
          <span
            v-for="g in gates"
            :key="g.key"
            class="rounded px-2 py-0.5 text-xs"
            :class="g.pass ? 'bg-terminal-green/15 text-terminal-green' : 'bg-terminal-red/15 text-terminal-red'"
          >{{ g.pass ? '✓' : '✗' }} {{ g.key }}</span>
        </div>
      </section>

      <!-- 打分明细 -->
      <section class="rounded-2xl bg-terminal-panel p-4">
        <h3 class="mb-2 flex items-center justify-between text-sm font-medium text-terminal-gray">
          <span>打分明细</span>
          <span class="text-terminal-gray">
            总分 <span class="text-terminal-red tabular-nums">{{ details.total }}</span>
            <span class="text-xs"> / {{ details.bonusMax }}</span>
          </span>
        </h3>
        <ul class="space-y-1 text-sm">
          <li v-for="[label, pts] in details.bonus" :key="label" class="flex justify-between">
            <span class="text-terminal-gray">{{ label }}</span>
            <span class="text-terminal-green tabular-nums">+{{ pts }}</span>
          </li>
          <li v-for="[label, pts] in details.deductions" :key="label" class="flex justify-between">
            <span class="text-terminal-gray">{{ label }}</span>
            <span class="text-terminal-red tabular-nums">{{ pts }}</span>
          </li>
        </ul>
      </section>
    </aside>
  </div>
</template>
