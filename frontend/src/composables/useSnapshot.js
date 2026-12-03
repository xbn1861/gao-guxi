import { reactive } from 'vue'
import { fetchStaticData } from '../api'

function safeParse(v) {
  if (typeof v === 'string' && v) {
    try { return JSON.parse(v) } catch { return v }
  }
  return v
}

function normalize(row) {
  const r = { ...row }
  for (const k of ['tags', 'gates', 'score_detail', 'alert']) {
    r[k] = safeParse(r[k])
  }
  r.tags = Array.isArray(r.tags) ? r.tags : []
  r.gates = r.gates && typeof r.gates === 'object' ? r.gates : {}
  r.score_detail = r.score_detail && typeof r.score_detail === 'object'
    ? r.score_detail : null
  r.alert = Array.isArray(r.alert) ? r.alert : []
  return r
}

/** data.json 状态封装：拉取/错误状态（纯静态，无日期参数） */
export function useSnapshot() {
  const state = reactive({
    rows: [],
    status: null,        // ok / error
    date: null,          // 数据日期
    generatedAt: null,   // 生成时间
    teny: null,          // 10Y 国债收益率 %
    bonusMax: 105,
    paramsVersion: null,
    growth: { passed: [], near_miss: [], candidates: 0 },  // 成长池（双策略并行）
    quality: { passed: [], near_miss: [], pending_div: [], candidates: 0 }, // 质量白马池（三池并行）
    loading: false,
    error: null,
  })

  async function load() {
    state.loading = true
    state.error = null
    try {
      const data = await fetchStaticData()
      state.status = data.status || 'ok'
      state.rows = (data.rows || []).map(normalize)
      state.date = data.date || null
      state.generatedAt = data.generated_at || null
      state.teny = data.teny_yield ?? null
      state.bonusMax = data.bonus_max || 105
      state.paramsVersion = data.params_version || null
      state.growth = data.growth && typeof data.growth === 'object'
        ? data.growth : { passed: [], near_miss: [], candidates: 0 }
      state.quality = data.quality && typeof data.quality === 'object'
        ? data.quality : { passed: [], near_miss: [], pending_div: [], candidates: 0 }
      if (data.status === 'error') {
        state.error = data.error || '今日数据拉取失败'
      }
    } catch (e) {
      state.status = 'error'
      state.error = e.message
    } finally {
      state.loading = false
    }
  }

  return { state, load }
}
