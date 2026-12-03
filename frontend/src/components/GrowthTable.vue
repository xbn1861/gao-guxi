<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  growth: { type: Object, default: () => ({}) },
})

const sortKey = ref('growth_score')
const sortDir = ref(-1)
const SORT_OPTIONS = [
  { key: 'growth_score', label: '成长分' },
  { key: 'sustainable_yield_3y_min', label: '股息率(3年最低)' },
  { key: 'np_cagr_3y', label: '净利CAGR' },
  { key: 'peg', label: 'PEG' },
  { key: 'ded_ratio', label: '扣非占比' },
  { key: 'cont_div_years', label: '连续分红' },
]

function setSort(key) {
  if (sortKey.value === key) sortDir.value = -sortDir.value
  else { sortKey.value = key; sortDir.value = -1 }
}

const view = computed(() => {
  const passed = props.growth?.passed || []
  const k = sortKey.value
  const dir = sortDir.value
  return [...passed].sort((a, b) => {
    const va = a[k], vb = b[k]
    if (va == null && vb == null) return 0
    if (va == null) return 1
    if (vb == null) return -1
    return va < vb ? -dir : va > vb ? dir : 0
  })
})

const nearMiss = computed(() => props.growth?.near_miss || [])
const candidates = computed(() => props.growth?.candidates ?? 0)

function yoyStr(list) {
  return (list || []).map(v => (v > 0 ? '+' : '') + v).join(' / ') || '—'
}
</script>

<template>
  <div>
    <div class="mb-2 flex items-center justify-between text-xs text-terminal-gray">
      <span>海选 {{ candidates }} 只 → 成长池 {{ view.length }} 只 · 求进：股息3%+成长10%+估值合理</span>
      <div class="flex items-center gap-2">
        <span>排序</span>
        <select
          v-model="sortKey"
          class="rounded-lg border border-terminal-line bg-terminal-panel px-2 py-1 text-xs text-terminal-gray outline-none"
        >
          <option v-for="o in SORT_OPTIONS" :key="o.key" :value="o.key">{{ o.label }}</option>
        </select>
        <button
          class="rounded-lg border border-terminal-line bg-terminal-panel px-2 py-1 hover:text-terminal-blue"
          @click="sortDir = -sortDir"
        >{{ sortDir === -1 ? '↓ 降序' : '↑ 升序' }}</button>
      </div>
    </div>

    <div class="card table-sticky max-h-[65vh] overflow-auto">
      <table class="w-full border-collapse text-sm">
        <thead>
          <tr class="text-terminal-gray">
            <th class="px-3 py-2 text-left font-normal">排名</th>
            <th class="px-3 py-2 text-left font-normal">代码/名称</th>
            <th class="px-3 py-2 text-right font-normal">股息率3年ⓘ</th>
            <th class="px-3 py-2 text-right font-normal">净利CAGRⓘ</th>
            <th class="px-3 py-2 text-right font-normal">PEG</th>
            <th class="px-3 py-2 text-right font-normal">扣非占比</th>
            <th class="px-3 py-2 text-right font-normal">连续分红</th>
            <th class="px-3 py-2 text-right font-normal">成长分</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="r in view" :key="r.symbol">
            <tr class="row-hover border-t border-terminal-line">
              <td class="px-3 py-2.5 text-terminal-gray tabular-nums">{{ r.growth_rank }}</td>
              <td class="whitespace-nowrap px-3 py-2.5">
                <div class="font-medium">{{ r.name }}</div>
                <div class="text-xs text-terminal-gray">{{ r.symbol }}<span v-if="r.industry" class="opacity-70"> · {{ r.industry }}</span></div>
              </td>
              <td class="px-3 py-2.5 text-right tabular-nums text-terminal-red">
                {{ (r.div_yields_3y || []).join(' / ') || '—' }}
              </td>
              <td class="px-3 py-2.5 text-right tabular-nums text-terminal-green">
                +{{ r.np_cagr_3y ?? '—' }}
              </td>
              <td class="px-3 py-2.5 text-right tabular-nums">{{ r.peg ?? '—' }}</td>
              <td class="px-3 py-2.5 text-right tabular-nums">{{ r.ded_ratio ?? '—' }}</td>
              <td class="px-3 py-2.5 text-right tabular-nums">{{ r.cont_div_years || '—' }}</td>
              <td class="px-3 py-2.5 text-right font-semibold tabular-nums">{{ r.score }}</td>
            </tr>
            <tr class="row-hover">
              <td></td>
              <td colspan="7" class="px-3 pb-2 pt-0">
                <div class="flex flex-wrap items-center gap-x-4 gap-y-0.5 text-[11px] text-terminal-gray">
                  <span>净利同比 {{ yoyStr(r.np_yoy_3y) }}</span>
                  <span>营收CAGR <span class="tabular-nums">{{ r.rev_cagr_3y != null ? (r.rev_cagr_3y > 0 ? '+' : '') + r.rev_cagr_3y + '%' : '—' }}</span></span>
                  <span>最新季 <span class="tabular-nums">{{ r.latest_q_yoy != null ? (r.latest_q_yoy > 0 ? '+' : '') + r.latest_q_yoy + '%' : '—' }}</span></span>
                  <span v-if="r.np_ocf_ratio_3y != null">净现比 <span class="tabular-nums">{{ r.np_ocf_ratio_3y }}</span></span>
                  <span class="opacity-60">打分明细：<template v-for="(v, k) in (r.detail || {})" :key="k">{{ k }} {{ v }}　</template></span>
                </div>
              </td>
            </tr>
          </template>
          <tr v-if="!view.length">
            <td colspan="8" class="px-3 py-10 text-center text-terminal-gray">成长池暂无达标个股</td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- 差点达标：未通过门槛原因 -->
    <div v-if="nearMiss.length" class="mt-4">
      <div class="mb-2 text-xs font-medium text-terminal-gray">差点达标（仅1项门槛未过）</div>
      <div class="card p-3">
        <div v-for="r in nearMiss" :key="r.symbol"
             class="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-terminal-line py-1.5 text-xs last:border-0">
          <span class="font-medium">{{ r.name }}</span>
          <span class="text-terminal-gray">{{ r.symbol }}</span>
          <span class="rounded border border-terminal-red px-1 text-[10px] text-terminal-red"
                v-for="f in (r.fails || [])" :key="f">{{ f }}</span>
          <span class="ml-auto text-terminal-gray">成长分 <span class="tabular-nums">{{ r.score }}</span></span>
        </div>
      </div>
    </div>
  </div>
</template>
