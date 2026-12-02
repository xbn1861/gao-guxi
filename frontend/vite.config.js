import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 纯静态架构：无后端，数据来自 public/data.json（build_static.py 生成）。
// 部署到 GitHub Pages 子路径时，设置环境变量 VITE_BASE=/<仓库名>/。
export default defineConfig({
  plugins: [vue()],
  base: process.env.VITE_BASE || '/',
  server: {
    port: 5173,
  },
})
