import { createRouter, createWebHistory } from 'vue-router'
import Dashboard from '../views/Dashboard.vue'

// 单页看板路由；预留扩展位（如 /history 回测页）
const routes = [
  { path: '/', name: 'dashboard', component: Dashboard },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

export default createRouter({
  history: createWebHistory(),
  routes,
})
