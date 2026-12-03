<script setup>
import { computed, ref } from 'vue'
import PositionBar from './PositionBar.vue'
import ScoreBadge from './ScoreBadge.vue'
import TagChip from './TagChip.vue'

const props = defineProps({
  rows: { type: Array, required: true },
})
defineEmits(['select'])

const sortKey = ref('score_total')
const sortDir = ref(-1)          // -1 降序（默认分数降序），1 升序

/* 排名口径：rank_basis（overall_fallback = 行业映射未生效的全体排名）仅写入 title 提示 */
const rankTitle = computed(() => {
  const basis = props.rows[0]?.rank_basis
  return basis && basis !== 'overall_fallback' ? '组内排名（行业分组已生效）' : '排名（行业映射恢复前为全体排名）'
})

const COLUMNS = [
  { key: 'close', label: '现价', hide: 'hidden lg:table-cell' },
  { key: 'sustainable_yield', label: '可持续股息%', hide: '' },
  { key: 'pb', label: 'PB', hide: '' },
  { key: 'pe', label: 'PE', hide: 'hidden lg:table-cell' },
  { key: 'roe_3y', label: 'ROE', hide: 'hidden md:table-cell' },
  { key: 'turnover', label: '换手%', hide: 'hidden xl:table-cell' },
  { key: 'spread', label: '利差', hide: 'hidden xl:table-cell' },
  { key: 'cont_div_years', label: '连续分红', hide: '' },
  { key: 'div_yoy', label: '分红同比', hide: 'hidden md:table-cell' },
  { key: 'ocf_to_np', label: '净现比', hide: 'hidden md:table-cell' },
  { key: 'revenue_cagr_3y', label: '营收CAGR%', hide: '' },
  { key: 'ocf_cover_div_3y', label: 'OCF覆盖股息', hide: '' },
]

/* 可持续股息率口径标注（yield_basis） */
const YIELD_BASIS_LABEL = { median_3y: '3年中位', min_3y: '3年最低' }

/* data.json 里 score_detail 为 JSON 字符串，解析供 ScoreBadge 气泡使用 */
function parseDetail(d) {
  if (typeof d === 'string') {
    try { return JSON.parse(d) } catch { return null }
  }
  return d
}

/* 净现比列：na 标记降级展示（阶段6最终拍板），缺失展示 — 不展示 0 */
function ocfCell(r) {
  if (r.np_ocf_basis === 'na_bank_insurance') return '不适用(银保)'
  if (r.np_ocf_basis === 'na_field_missing') return '数据缺失'
  return r.ocf_to_np ?? '—'
}
function ocfCellClass(r) {
  if (r.np_ocf_basis) return 'text-terminal-gray'
  if (r.ocf_to_np == null) return 'text-terminal-gray'
  return r.ocf_to_np >= 0.8 ? 'text-terminal-green' : 'text-terminal-red'
}

/* 营收CAGR列（阶段7）：缺失显示 — 不显示 0 */
function revCell(r) {
  if (r.revenue_cagr_3y == null) return '—'
  return (r.revenue_cagr_3y > 0 ? '+' : '') + r.revenue_cagr_3y
}
function revCellClass(r) {
  if (r.revenue_cagr_3y == null) return 'text-terminal-gray'
  return r.revenue_cagr_3y < 0 ? 'text-terminal-red' : 'text-terminal-green'
}

/* OCF覆盖股息列（阶段7）：达标/不足/—，银保口径不适用 */
function ocfDivCell(r) {
  if (r.ocf_cover_basis === 'na_bank_insurance') return '不适用(银保)'
  if (r.ocf_cover_div_3y == null) return '—'
  return r.ocf_cover_div_3y ? '达标' : '不足'
}
function ocfDivCellClass(r) {
  if (r.ocf_cover_div_3y == null) return 'text-terminal-gray'
  return r.ocf_cover_div_3y ? 'text-terminal-green' : 'text-terminal-red'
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
  if (v == null) return 'text-terminal-gray'
  if (v >= 15) return 'text-terminal-green'   // ROE≥15% 优秀
  if (v >= 10) return 'text-terminal-gold'    // ROE≥10% 标金
  return ''
}

function spreadClass(v) {
  if (v == null) return 'text-terminal-gray'
  return v > 0 ? 'text-terminal-green' : 'text-terminal-gray'  // 正利差绿，负利差灰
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
    <div class="card table-sticky max-h-[70vh] overflow-auto">
      <table class="w-full min-w-[1080px] border-collapse text-sm">
        <thead>
          <tr class="text-terminal-gray">
            <th class="px-2 py-2 text-left font-normal" :title="rankTitle">排名</th>
            <th class="px-2 py-2 text-left font-normal">代码/名称</th>
            <th
              v-for="c in COLUMNS"
              :key="c.key"
              class="cursor-pointer select-none whitespace-nowrap px-2 py-2 text-right font-normal hover:text-terminal-blue"
              :class="c.hide"
              @click="setSort(c.key)"
            >
              {{ c.label }}
              <span v-if="sortKey === c.key" class="text-terminal-blue">{{ sortDir === -1 ? '↓' : '↑' }}</span>
            </th>
            <th class="hidden md:table-cell px-2 py-2 text-left font-normal">位置%</th>
            <th
              class="cursor-pointer select-none whitespace-nowrap px-2 py-2 text-right font-normal hover:text-terminal-blue"
              @click="setSort('score_total')"
            >
              得分
              <span v-if="sortKey === 'score_total'" class="text-terminal-blue">{{ sortDir === -1 ? '↓' : '↑' }}</span>
            </th>
            <th class="px-2 py-2 text-left font-normal">Tag</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="r in view"
            :key="r.symbol"
            class="row-hover cursor-pointer border-t border-terminal-line"
            @click="$emit('select', r)"
          >
            <td class="px-2 py-2 text-terminal-gray tabular-nums">{{ r.rank }}</td>
            <td class="whitespace-nowrap px-2 py-2">
              <div class="font-medium">{{ r.name }}</div>
              <div class="text-xs text-terminal-gray">{{ r.symbol }}</div>
            </td>
            <td class="hidden lg:table-cell px-2 py-2 text-right tabular-nums">{{ r.close ?? '--' }}</td>
            <td class="px-2 py-2 whitespace-nowrap text-right">
              <div class="tabular-nums text-terminal-red">
                {{ r.sustainable_yield ?? '—' }}
                <span v-if="r.div_anomaly" class="ml-1 rounded border border-terminal-gold px-1 text-[10px] text-terminal-gold" title="div_anomaly">疑似特别分红</span>
              </div>
              <div class="text-[10px] text-terminal-gray opacity-70">
                单年 {{ r.dividend_yield ?? '—' }}
                <template v-if="r.yield_basis"> · {{ r.yield_basis === 'median_3y' ? '3年中位' : r.yield_basis === 'min_3y' ? '3年最低' : r.yield_basis }}</template>
              </div>
            </td>
            <td class="px-2 py-2 text-right tabular-nums">{{ r.pb ?? '--' }}</td>
            <td class="hidden lg:table-cell px-2 py-2 text-right tabular-nums">{{ r.pe ?? '--' }}</td>
            <td class="hidden md:table-cell px-2 py-2 text-right tabular-nums" :class="roeClass(r.roe_3y)">
              {{ r.roe_3y ?? '--' }}
            </td>
            <td class="hidden xl:table-cell px-2 py-2 text-right tabular-nums">{{ r.turnover ?? '--' }}</td>
            <td class="hidden xl:table-cell px-2 py-2 text-right tabular-nums" :class="spreadClass(r.spread)">
              {{ r.spread ?? '--' }}
            </td>
            <td class="px-2 py-2 text-right tabular-nums">{{ r.cont_div_years ?? '--' }}</td>
            <td class="hidden md:table-cell px-2 py-2 text-right tabular-nums">{{ r.div_yoy ?? '--' }}</td>
            <td class="hidden md:table-cell px-2 py-2 text-right tabular-nums" :class="ocfCellClass(r)">
              {{ ocfCell(r) }}
            </td>
            <td class="px-2 py-2 text-right tabular-nums" :class="revCellClass(r)">
              {{ revCell(r) }}
            </td>
            <td class="px-2 py-2 text-right whitespace-nowrap" :class="ocfDivCellClass(r)">
              {{ ocfDivCell(r) }}
            </td>
            <td class="hidden md:table-cell px-2 py-2">
              <PositionBar :value="r.price_position" />
            </td>
            <td class="px-2 py-2 text-right">
              <ScoreBadge :score="r.score_total" :detail="parseDetail(r.score_detail)" />
            </td>
            <td class="px-2 py-2">
              <div class="flex max-w-[180px] flex-wrap gap-1">
                <TagChip v-for="t in r.tags" :key="t" :tag="t" />
                <span v-if="r.revenue_decline_flag" class="rounded border border-terminal-red px-1 text-[10px] text-terminal-red" title="revenue_decline_flag">营收下滑</span>
                <span v-if="r.growth_quality_flag === 'revenue_declining'" class="rounded border border-terminal-gold px-1 text-[10px] text-terminal-gold" title="growth_quality_flag">成长减半</span>
                <span v-if="r.truncated" class="rounded border border-terminal-line px-1 text-[10px] text-terminal-gray" title="truncated">分数截断</span>
                <span v-if="r.possible_bank_insurance" class="rounded border border-terminal-line px-1 text-[10px] text-terminal-gray" title="possible_bank_insurance">疑似银保(行业未知)</span>
              </div>
            </td>
          </tr>
          <tr v-if="!view.length">
            <td colspan="17" class="px-2 py-10 text-center text-terminal-gray">暂无数据</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
