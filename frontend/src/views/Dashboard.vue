<script setup>
import { computed, onMounted, ref } from 'vue'
import DisclaimerBar from '../components/DisclaimerBar.vue'
import GrowthTable from '../components/GrowthTable.vue'
import QualityTable from '../components/QualityTable.vue'
import SnapshotTable from '../components/SnapshotTable.vue'
import StockDrawer from '../components/StockDrawer.vue'
import TopBar from '../components/TopBar.vue'
import { useSnapshot } from '../composables/useSnapshot'

const { state, load } = useSnapshot()

const strategy = ref('收息池')   // 三策略切换：收息池（求稳）/ 成长池（求进）/ 质量白马池（求质）
const pool = ref('全部')       // 池别过滤
const pos = ref('全部')        // 价格位置过滤
const selected = ref(null)     // 抽屉选中的行

/** 价格位置切片（阈值与后端 position_advice 一致：40/90） */
const POS_TABS = [
  { key: '全部' },
  { key: '从容分批', test: v => v != null && v <= 40 },
  { key: '持有观察', test: v => v != null && v > 40 && v < 90 },
  { key: '等回调', label: '等待回调', test: v => v != null && v >= 90 },
]

/** 池别 + 价格位置双重过滤后的表格行 */
const visible = computed(() => {
  let list = pool.value === '全部' ? state.rows : state.rows.filter(r => r.pool === pool.value)
  const t = POS_TABS.find(x => x.key === pos.value)
  if (t && t.test) list = list.filter(r => t.test(r.price_position))
  return list
})

/** 位置页签计数（跟随当前池别动态变化） */
const posCount = (t) => {
  const base = pool.value === '全部' ? state.rows : state.rows.filter(r => r.pool === pool.value)
  return t.test ? base.filter(r => t.test(r.price_position)).length : base.length
}

const POOL_TABS = [
  { key: '全部', label: '全部' },
  { key: '攒股池', label: '攒股池' },
  { key: '差一点·等达标', label: '差点达标' },
  { key: '优质公司·等好价', label: '优质等价' },
  { key: '未入池', label: '尚未入池' },
]

const poolCount = (t) => (t === '全部' ? state.rows.length : state.rows.filter(r => r.pool === t).length)

const stats = computed(() => ({
  total: state.rows.length,
  zangu: state.rows.filter(r => r.pool === '攒股池').length,
}))

/** 拉取失败/数据 error 状态的统一提示 */
const fetchFailed = computed(() => state.status === 'error' || !!state.error)

/** 数据截至：全部行里最旧的 data_date（保守口径，直接反映数据新鲜度） */
const dataDate = computed(() => {
  const ds = state.rows.map(r => r.data_date).filter(Boolean)
  return ds.length ? ds.sort()[0] : null
})

onMounted(() => load())
</script>

<template>
  <div class="flex min-h-screen flex-col bg-terminal-bg text-terminal-gray">
    <TopBar
      :date="state.date"
      :teny="state.teny"
      :stats="stats"
      :loading="state.loading"
      @refresh="load"
    />

    <main class="mx-auto w-full max-w-[1200px] flex-1 px-6 pb-10">
      <!-- Hero：精简单行，信息真实（截至日期 + 入池统计） -->
      <section class="pb-5 pt-8 text-center">
        <h1
          class="bg-gradient-to-r bg-clip-text text-3xl font-semibold tracking-tight text-transparent"
          style="background-image: linear-gradient(90deg, var(--grad-from), var(--grad-to))"
        >
          三池点金
        </h1>
        <div class="mt-2 text-sm text-terminal-gray">
          稳者收息 · 进者逐涨 · 质者藏锋 ｜ 🛟
          <span class="tabular-nums text-terminal-red">{{ stats.zangu ?? 0 }}</span>
          / 🚀 <span class="tabular-nums">{{ state.growth?.passed?.length ?? 0 }}</span>
          / 💎 <span class="tabular-nums">{{ state.quality?.passed?.length ?? 0 }}</span>
          <template v-if="dataDate"> · 数据截至 <span class="tabular-nums">{{ dataDate }}</span></template>
        </div>
      </section>

      <!-- 策略切换：收息池（求稳）/ 成长池（求进），两套标准分开筛选、分开排名 -->
      <div class="mb-4 flex justify-center pt-2">
        <div class="segmented">
          <button :class="strategy === '收息池' ? 'on' : ''" @click="strategy = '收息池'">
            🛟 收息池<span class="seg-count">{{ stats.total }}</span>
          </button>
          <button :class="strategy === '成长池' ? 'on' : ''" @click="strategy = '成长池'">
            🚀 成长池<span class="seg-count">{{ state.growth?.passed?.length ?? 0 }}</span>
          </button>
          <button :class="strategy === '质量白马池' ? 'on' : ''" @click="strategy = '质量白马池'">
            💎 质量白马池<span class="seg-count">{{ state.quality?.passed?.length ?? 0 }}</span>
          </button>
        </div>
      </div>

      <template v-if="strategy === '收息池'">
      <p v-if="fetchFailed" class="mb-4 rounded-2xl border border-terminal-red px-4 py-3 text-sm text-terminal-red">
        ⚠ 今日数据拉取失败，请稍后再试
        <span v-if="state.error" class="ml-2 text-xs opacity-70">{{ state.error }}</span>
      </p>

      <!-- 筛选区：iOS 分段控件，池别 + 价格位置两行 -->
      <div class="card mb-5 space-y-3 p-4">
        <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
          <span class="w-20 shrink-0 text-xs font-medium text-terminal-gray">所属池别</span>
          <div class="segmented">
            <button
              v-for="t in POOL_TABS"
              :key="t.key"
              :class="pool === t.key ? 'on' : ''"
              @click="pool = t.key"
            >{{ t.label }}<span class="seg-count">{{ poolCount(t.key) }}</span></button>
          </div>
        </div>
        <div class="flex flex-wrap items-center gap-x-4 gap-y-2">
          <span class="w-20 shrink-0 text-xs font-medium text-terminal-gray">价格位置</span>
          <div class="segmented">
            <button
              v-for="t in POS_TABS"
              :key="t.key"
              :class="pos === t.key ? 'on' : ''"
              @click="pos = t.key"
            >{{ t.label || t.key }}<span class="seg-count">{{ posCount(t) }}</span></button>
          </div>
        </div>
      </div>

      <SnapshotTable :rows="visible" @select="selected = $event" />
      </template>

      <template v-else-if="strategy === '成长池'">
        <GrowthTable :growth="state.growth" />
      </template>

      <template v-else>
        <QualityTable :quality="state.quality" />
      </template>
    </main>

    <DisclaimerBar
      source="data.json"
      :updated-at="state.generatedAt"
      :data-date="dataDate"
      note="可持续股息率为硬门槛口径；行业映射恢复前分组排名未生效。每日收盘后由 GitHub Actions 自动生成"
    />

    <StockDrawer :row="selected" @close="selected = null" />
  </div>
</template>
