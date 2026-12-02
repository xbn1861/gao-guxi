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

const COLUMNS = [
  { key: 'close', label: '现价', hide: 'hidden lg:table-cell' },
  { key: 'dividend_yield', label: '股息%', hide: '' },
  { key: 'pb', label: 'PB', hide: '' },
  { key: 'pe', label: 'PE', hide: 'hidden lg:table-cell' },
  { key: 'roe_3y', label: 'ROE', hide: 'hidden md:table-cell' },
  { key: 'turnover', label: '换手%', hide: 'hidden xl:table-cell' },
  { key: 'spread', label: '利差', hide: 'hidden xl:table-cell' },
  { key: 'cont_div_years', label: '连续分红', hide: '' },
  { key: 'div_yoy', label: '分红同比', hide: 'hidden md:table-cell' },
]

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
      <table class="w-full min-w-[860px] border-collapse text-sm">
        <thead>
          <tr class="text-terminal-gray">
            <th class="px-2 py-2 text-left font-normal">排名</th>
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
            <td class="px-2 py-2 text-right tabular-nums text-terminal-red">{{ r.dividend_yield ?? '--' }}</td>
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
            <td class="hidden md:table-cell px-2 py-2">
              <PositionBar :value="r.price_position" />
            </td>
            <td class="px-2 py-2 text-right">
              <ScoreBadge :score="r.score_total" :detail="r.score_detail" />
            </td>
            <td class="px-2 py-2">
              <div class="flex max-w-[180px] flex-wrap gap-1">
                <TagChip v-for="t in r.tags" :key="t" :tag="t" />
              </div>
            </td>
          </tr>
          <tr v-if="!view.length">
            <td colspan="14" class="px-2 py-10 text-center text-terminal-gray">暂无数据</td>
          </tr>
        </tbody>
      </table>
    </div>
  </div>
</template>
