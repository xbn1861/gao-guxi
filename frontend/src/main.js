import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import './styles/tokens.css'

// v2 build: data_date+失败回退+幂等部署（12-02）
const BUILD_ID = '2026-12-03T21:40'
createApp(App).use(router).mount('#app')
