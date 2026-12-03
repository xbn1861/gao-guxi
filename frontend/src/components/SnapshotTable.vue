<script setup>
import { computed, ref } from 'vue'
import ScoreBadge from './ScoreBadge.vue'
import TagChip from './TagChip.vue'

const props = defineProps({
  rows: { type: Array, required: true },
})
defineEmits(['select'])

/* 排序选择器：全指标可排序（主行只放核心指标，其余进行内副行小字） */
const sortKey = ref('score_total')
const sortDir = ref(-1)          // -1 降序（默认分数降序），1 升序
const SORT_OPTIONS = [
  { key: 'score_total', label: '得分' },
  { key: 'sustainable_yield', label: '可持续股息%' },
  { key: 'pb', label: 'PB' },
  { key: 'revenue_cagr_3y', label: '营收CAGR%' },
  { key: 'cont_div_years', label: '连续分红' },
  { key: 'pe', label: 'PE' },
  { key: 'roe_3y', label: 'ROE' },
  { key: 'ocf_to_np', label: '净现比' },
  { key: 'price_position', label: '位置%' },
]

/* 排名口径：rank_basis（overall_fallback = 行业映射未生效的全体排名）仅写入 title 提示 */
const rankTitle = computed(() => {
  const basis = props.rows[0]?.rank_basis
  return basis && basis !== 'overall_fallback' ? '组内排名（行业分组已生效）' : '排名（行业映射恢复前为全体排名）'
})

/* data.json 里 score_detail 为 JSON 字符串，解析供 ScoreBadge 气泡使用 */
function parseDetail(d) {
  if (typeof d === 'string') {
    try { return JSON.parse(d) } catch { return null }
  }
  return d
}

/* 副行明细（12-03 重设计）：次要指标收进第二行小字，主行只留核心指标 */
function detailChips(r) {
  const chips = []
  chips.push({ label: '现价', val: r.close ?? '--' })
  chips.push({ label: 'PE', val: r.pe ?? '--' })
  chips.push({ label: 'ROE', val: r.roe_3y ?? '--', cls: roeClass(r.roe_3y) })
  chips.push({ label: '换手', val: r.turnover != null ? r.turnover + '%' : '--' })
  if (r.spread != null) chips.push({ label: '利差', val: r.spread, cls: r.spread > 0 ? 'text-terminal-green' : '' })
  chips.push({ label: '分红同比', val: r.div_yoy != null ? (r.div_yoy > 0 ? '+' : '') + r.div_yoy + '%' : '--' })
  if (r.np_ocf_basis === 'na_bank_insurance') chips.push({ label: '净现比', val: '不适用(银保)' })
  else if (r.np_ocf_basis === 'na_field_missing') chips.push({ label: '净现比', val: '数据缺失' })
  else chips.push({ label: '净现比', val: r.ocf_to_np ?? '--', cls: r.ocf_to_np == null ? '' : r.ocf_to_np >= 0.8 ? 'text-terminal-green' : 'text-terminal-red' })
  if (r.ocf_cover_basis === 'na_bank_insurance') chips.push({ label: 'OCF覆盖', val: '不适用(银保)' })
  else if (r.ocf_cover_div_3y != null) chips.push({ label: 'OCF覆盖', val: r.ocf_cover_div_3y ? '达标' : '不足', cls: r.ocf_cover_div_3y ? 'text-terminal-green' : 'text-terminal-red' })
  if (r.price_position != null) chips.push({ label: '位置', val: r.price_position + '%' })
  return chips
}

/* 净现比/营收CAGR 等口径的取值与配色（缺失展示 — 不展示 0） */
function revCell(r) {
  if (r.revenue_cagr_3y == null) return '—'
  return (r.revenue_cagr_3y > 0 ? '+' : '') + r.revenue_cagr_3y
}
function revCellClass(r) {
  if (r.revenue_cagr_3y == null) return 'text-terminal-gray'
  return r.revenue_cagr_3y < 0 ? 'text-terminal-red' : 'text-terminal-green'
}

function setSort(key) {
  if (sortKey.value === key) {
    sortDir.value = -sortDir.value
  } else {
    sortKey.value = key
    sortDir.value = -1
  }
}

function roeClass(v) {
  if (v == null) return ''
  if (v >= 15) return 'text-terminal-green'   // ROE≥15% 优秀
  if (v >= 10) return 'text-terminal-gold'    // ROE≥10% 标金
  return ''
}

const view = computed(() => {
  let list = [...props.rows]
  const k = sortKey.value
  const dir = sortDir.value
  list.sort((a, b) => {
    const va = a[k]
    const vb = b[k]
    if (va == null && vb == null) return 0
    if (va == null) return 1            // 缺失排尾部
    if (vb == null) return -1
    return va < vb ? -dir : va > vb ? dir : 0
  })
  return list.map((r, i) => ({ ...r, rank: i + 1 }))
})
</script>

<template>
  <div>
    <!-- 排序工具条：全指标下拉 + 方向切换 -->
    <div class="mb-2 flex items-center justify-end gap-2 text-xs text-terminal-gray">
      <span>排序</span>
      <select
        v-model="sortKey"
        class="rounded-lg border border-terminal-line bg-terminal-panel px-2 py-1 text-xs text-terminal-gray outline-none"
      >
        <option v-for="o in SORT_OPTIONS" :key="o.key" :value="o.key">{{ o.label }}</option>
      </select>
      <button
        class="rounded-lg border border-terminal-line bg-terminal-panel px-2 py-1 hover:text-terminal-blue"
        :title="sortDir === -1 ? '当前降序' : '当前升序'"
        @click="sortDir = -sortDir"
      >{{ sortDir === -1 ? '↓ 降序' : '↑ 升序' }}</button>
    </div>

    <div class="card table-sticky max-h-[72vh] overflow-auto">
      <table class="w-full border-collapse text-sm">
        <thead>
          <tr class="text-terminal-gray">
            <th class="px-3 py-2 text-left font-normal" :title="rankTitle">排名</th>
            <th class="px-3 py-2 text-left font-normal">代码/名称</th>
            <th class="px-3 py-2 text-right font-normal">
              可持续股息%<span class="ml-1 opacity-60" title="口径见副行：近3年分红中位数÷市值">ⓘ</span>
            </th>
            <th class="px-3 py-2 text-right font-normal">PB</th>
            <th class="px-3 py-2 text-right font-normal">
              营收CAGR%<span class="ml-1 opacity-60" title="近3年营收复合增速；硬门槛 <-5% 出局">ⓘ</span>
            </th>
            <th class="px-3 py-2 text-right font-normal">连续分红</th>
            <th class="px-3 py-2 text-right font-normal">得分</th>
            <th class="px-3 py-2 text-left font-normal">Tag</th>
          </tr>
        </thead>
        <tbody>
          <template v-for="r in view" :key="r.symbol">
            <!-- 主行：核心指标 -->
            <tr
              class="row-hover cursor-pointer border-t border-terminal-line"
              @click="$emit('select', r)"
            >
              <td class="px-3 py-2.5 text-terminal-gray tabular-nums">{{ r.rank }}</td>
              <td class="whitespace-nowrap px-3 py-2.5">
                <div class="font-medium">{{ r.name }}</div>
                <div class="text-xs text-terminal-gray">{{ r.symbol }}</div>
              </td>
              <td class="px-3 py-2.5 text-right tabular-nums text-terminal-red">
                {{ r.sustainable_yield ?? '—' }}
                <span v-if="r.div_anomaly" class="ml-1 rounded border border-terminal-gold px-1 text-[10px] text-terminal-gold" title="div_anomaly">特别分红</span>
              </td>
              <td class="px-3 py-2.5 text-right tabular-nums">{{ r.pb ?? '--' }}</td>
              <td class="px-3 py-2.5 text-right tabular-nums" :class="revCellClass(r)">{{ revCell(r) }}</td>
              <td class="px-3 py-2.5 text-right tabular-nums">{{ r.cont_div_years ?? '--' }}</td>
              <td class="px-3 py-2.5 text-right">
                <ScoreBadge :score="r.score_total" :detail="parseDetail(r.score_detail)" />
              </td>
              <td class="px-3 py-2.5">
                <div class="flex max-w-[150px] flex-wrap gap-1">
                  <TagChip v-for="t in r.tags" :key="t" :tag="t" />
                  <span v-if="r.revenue_decline_flag" class="rounded border border-terminal-red px-1 text-[10px] text-terminal-red" title="revenue_decline_flag">营收下滑</span>
                  <span v-if="r.growth_quality_flag === 'revenue_declining'" class="rounded border border-terminal-gold px-1 text-[10px] text-terminal-gold" title="growth_quality_flag">成长减半</span>
                  <span v-if="r.truncated" class="rounded border border-terminal-line px-1 text-[10px] text-terminal-gray" title="truncated">分数截断</span>
                  <span v-if="r.possible_bank_insurance" class="rounded border border-terminal-line px-1 text-[10px] text-terminal-gray" title="possible_bank_insurance">疑似银保</span>
                </div>
              </td>
            </tr>
            <!-- 副行：次要指标小字一行 -->
            <tr class="row-hover cursor-pointer" @click="$emit('select', r)">
              <td></td>
              <td colspan="7" class="px-3 pb-2 pt-0">
                <div class="flex flex-wrap items-center gap-x-4 gap-y-0.5 text-[11px] text-terminal-gray">
                  <span v-for="c in detailChips(r)" :key="c.label" :class="c.cls || ''">
                    {{ c.label }} <span class="tabular-nums">{{ c.val }}</span>
                  </span>
                  <span class="opacity-60">单年股息 {{ r.dividend_yield ?? '—' }}<template v-if="r.yield_basis"> · {{ r.yield_basis === 'median_3y' ? '3年中位' : r.yield_basis === 'min_3y' ? '3年最低' : r.yield_basis }}</template></span>
                </div>
              </td>
            </tr>
          </template>
          <tr v-if="!view.length">
            <td colspan="8" class="px-3 py-10 text-center text-terminal-gray">暂无数据</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
