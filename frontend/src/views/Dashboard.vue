<script setup>
import { computed, onMounted, ref } from 'vue'
import DisclaimerBar from '../components/DisclaimerBar.vue'
import PoolTabs from '../components/PoolTabs.vue'
import SnapshotTable from '../components/SnapshotTable.vue'
import StockDrawer from '../components/StockDrawer.vue'
import TopBar from '../components/TopBar.vue'
import { useSnapshot } from '../composables/useSnapshot'

const { state, load } = useSnapshot()

const pool = ref('全部')       // 池别过滤
const selected = ref(null)     // 抽屉选中的行

/** 池别过滤后的表格行 */
const visible = computed(() =>
  pool.value === '全部' ? state.rows : state.rows.filter(r => r.pool === pool.value))

const stats = computed(() => ({
  total: state.rows.length,
  zangu: state.rows.filter(r => r.pool === '攒股池').length,
}))

/** 拉取失败/数据 error 状态的统一提示 */
const fetchFailed = computed(() => state.status === 'error' || !!state.error)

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

    <main class="mx-auto w-full max-w-[1600px] flex-1 px-4 py-4">
      <p v-if="fetchFailed" class="mb-3 rounded border border-terminal-red bg-terminal-red/10 px-3 py-2 text-sm text-terminal-red">
        ⚠ 今日数据拉取失败，请稍后再试
        <span v-if="state.error" class="ml-2 text-xs opacity-70">{{ state.error }}</span>
      </p>

      <div class="mb-3">
        <PoolTabs v-model="pool" :rows="state.rows" />
      </div>

      <SnapshotTable :rows="visible" @select="selected = $event" />
    </main>

    <DisclaimerBar
      source="data.json"
      :updated-at="state.generatedAt"
      note="每日收盘后由 GitHub Actions 自动生成"
    />

    <StockDrawer :row="selected" @close="selected = null" />
  </div>
</template>
