<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  quality: { type: Object, default: () => ({}) },
})

const sortKey = ref('quality_score')
const sortDir = ref(-1)
const SORT_OPTIONS = [
  { key: 'quality_score', label: '质量分' },
  { key: 'roe_3y_min', label: 'ROE(3年最低)' },
  { key: 'revenue_cagr_3y', label: '营收CAGR' },
  { key: 'np_cagr_3y', label: '净利CAGR' },
  { key: 'ded_ratio_median', label: '扣非占比中位' },
  { key: 'ocf_ratio_median', label: '净现比中位' },
  { key: 'cont_div_years', label: '连续分红' },
]

function setSort(key) {
  if (sortKey.value === key) sortDir.value = -sortDir.value
  else { sortKey.value = key; sortDir.value = -1 }
}

function roeMin(list) {
  return (list || []).length ? Math.min(...list) : null
}

const view = computed(() => {
  const passed = props.quality?.passed || []
  const k = sortKey.value
  const dir = sortDir.value
  return [...passed].sort((a, b) => {
    const va = k === 'roe_3y_min' ? roeMin(a.roe_3y) : a[k]
    const vb = k === 'roe_3y_min' ? roeMin(b.roe_3y) : b[k]
    if (va == null && vb == null) return 0
    if (va == null) return 1
    if (vb == null) return -1
    return va < vb ? -dir : va > vb ? dir : 0
  })
})

const nearMiss = computed(() => props.quality?.near_miss || [])
const pendingDiv = computed(() => props.quality?.pending_div || [])
const candidates = computed(() => props.quality?.candidates ?? 0)

function pct(v) {
  return v != null ? (v > 0 ? '+' : '') + v + '%' : '—'
}
</script>

<template>
  <div>
    <div class="mb-2 flex items-center justify-between text-xs text-terminal-gray">
      <span>海选 {{ candidates }} 只 → 质量白马池 {{ view.length }} 只 · 求质：ROE15%+盈利质量+分红稳健</span>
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
            <th class="px-3 py-2 text-right font-normal">ROE 3年ⓘ</th>
            <th class="px-3 py-2 text-right font-normal">营收CAGR</th>
            <th class="px-3 py-2 text-right font-normal">净利CAGR</th>
            <th class="px-3 py-2 text-right font-normal">扣非占比中位</th>
            <th class="px-3 py-2 text-right font-normal">净现比中位</th>
            <th class="px-3 py-2 text-right font-normal">连续分红</th>
            <th class="px-3 py-2 text-right font-normal">质量分</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="r in view" :key="r.symbol">
            <tr class="row-hover border-t border-terminal-line">
              <td class="px-3 py-2.5 text-terminal-gray tabular-nums">{{ r.quality_rank }}</td>
              <td class="whitespace-nowrap px-3 py-2.5">
                <div class="font-medium">{{ r.name }}</div>
                <div class="text-xs text-terminal-gray">{{ r.symbol }}<span v-if="r.industry" class="opacity-70"> · {{ r.industry }}</span></div>
              </td>
              <td class="px-3 py-2.5 text-right tabular-nums text-terminal-green">
                {{ (r.roe_3y || []).map(v => v.toFixed(1)).join(' / ') || '—' }}
              </td>
              <td class="px-3 py-2.5 text-right tabular-nums text-terminal-green">{{ pct(r.revenue_cagr_3y) }}</td>
              <td class="px-3 py-2.5 text-right tabular-nums text-terminal-green">{{ pct(r.np_cagr_3y) }}</td>
              <td class="px-3 py-2.5 text-right tabular-nums">{{ r.ded_ratio_median ?? '—' }}</td>
              <td class="px-3 py-2.5 text-right tabular-nums">{{ r.ocf_ratio_median ?? '—' }}</td>
              <td class="px-3 py-2.5 text-right tabular-nums">{{ r.cont_div_years || '—' }}</td>
              <td class="px-3 py-2.5 text-right font-semibold tabular-nums">{{ r.score }}</td>
            </tr>
            <tr class="row-hover">
              <td></td>
              <td colspan="8" class="px-3 pb-2 pt-0">
                <div class="flex flex-wrap items-center gap-x-4 gap-y-0.5 text-[11px] text-terminal-gray">
                  <span>PE <span class="tabular-nums">{{ r.pe ?? '—' }}</span></span>
                  <span>PB <span class="tabular-nums">{{ r.pb ?? '—' }}</span></span>
                  <span>分红率中位 <span class="tabular-nums">{{ r.payout_median != null ? r.payout_median + '%' : '未知' }}</span></span>
                  <span>股息率均值 <span class="tabular-nums">{{ r.div_yield_avg != null ? r.div_yield_avg + '%' : '未知' }}</span></span>
                  <span class="opacity-60">打分明细：<template v-for="(v, k) in (r.detail || {})" :key="k">{{ k }} {{ v }}　</template></span>
                </div>
              </td>
            </tr>
          </template>
          <tr v-if="!view.length">
            <td colspan="9" class="px-3 py-10 text-center text-terminal-gray">质量白马池暂无达标个股</td>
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
          <span class="ml-auto text-terminal-gray">质量分 <span class="tabular-nums">{{ r.score }}</span></span>
        </div>
      </div>
    </div>
    <!-- 待补分红数据观察名单：分红缺失放行，不进正式池 -->
    <div v-if="pendingDiv.length" class="mt-4">
      <div class="mb-2 text-xs font-medium text-terminal-gray">待补分红数据观察名单（分红缺失，补数据后自动重筛）</div>
      <div class="card p-3">
        <div v-for="r in pendingDiv" :key="r.symbol"
             class="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-terminal-line py-1.5 text-xs last:border-0">
          <span class="font-medium">{{ r.name }}</span>
          <span class="text-terminal-gray">{{ r.symbol }}</span>
          <span class="rounded border border-terminal-line px-1 text-[10px] opacity-70"
                v-for="f in (r.fails || [])" :key="f">{{ f }}</span>
          <span class="ml-auto text-terminal-gray">质量分 <span class="tabular-nums">{{ r.score }}</span></span>
        </div>
      </div>
    </div>
  </div>
</template>
