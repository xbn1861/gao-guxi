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
const onlyPass = ref(false)    // 仅看四大门槛全达标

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

    <main class="mx-auto w-full max-w-[1200px] flex-1 px-6 pb-10">
      <!-- Hero：Apple 风格渐变大标题 -->
      <section class="pb-8 pt-12 text-center">
        <h1
          class="bg-gradient-to-r bg-clip-text text-4xl font-semibold tracking-tight text-transparent sm:text-5xl"
          style="background-image: linear-gradient(90deg, var(--grad-from), var(--grad-to))"
        >
          A股高股息监测
        </h1>
        <!-- 副标题：三个胶囊短语，与大标题形成层次 -->
        <div class="mt-5 flex flex-wrap items-center justify-center gap-3">
          <span
            v-for="t in ['攒股收息', '每日更新', '逐股体检']"
            :key="t"
            class="rounded-full bg-terminal-panel px-4 py-1.5 text-sm font-medium tracking-wide text-terminal-gray"
          >{{ t }}</span>
        </div>
      </section>

      <p v-if="fetchFailed" class="mb-4 rounded-2xl border border-terminal-red px-4 py-3 text-sm text-terminal-red">
        ⚠ 今日数据拉取失败，请稍后再试
        <span v-if="state.error" class="ml-2 text-xs opacity-70">{{ state.error }}</span>
      </p>

      <!-- 筛选栏：池页签居左，门槛开关居右 -->
      <div class="mb-4 flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <PoolTabs v-model="pool" :rows="state.rows" />

        <label
          class="flex cursor-pointer items-center gap-2.5 text-sm text-terminal-gray"
          title="PB≤1 · PE≤15 · 换手≤1% · 股息≥5%"
        >
          <span>四大门槛全达标</span>
          <button
            role="switch"
            class="relative h-6 w-11 shrink-0 rounded-full transition-colors duration-200"
            :class="onlyPass ? 'bg-terminal-blue' : 'bg-terminal-line'"
            @click.prevent="onlyPass = !onlyPass"
          >
            <span
              class="absolute top-0.5 left-0.5 h-5 w-5 rounded-full bg-white shadow transition-transform duration-200"
              :class="onlyPass ? 'translate-x-5' : 'translate-x-0'"
            />
          </button>
        </label>
      </div>

      <SnapshotTable :rows="visible" :only-pass="onlyPass" @select="selected = $event" />
    </main>

    <DisclaimerBar
      source="data.json"
      :updated-at="state.generatedAt"
      note="每日收盘后由 GitHub Actions 自动生成"
    />

    <StockDrawer :row="selected" @close="selected = null" />
  </div>
</template>
