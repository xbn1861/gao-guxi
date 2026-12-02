/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js}'],
  theme: {
    extend: {
      colors: {
        // docs/03-前端UI设计规范.md §2 色彩规范——色值走 tokens.css 的 CSS 变量，
        // 跟随系统 prefers-color-scheme 自动切换深色/浅色主题
        terminal: {
          bg: 'var(--bg)',       // 页面底色
          panel: 'var(--panel)', // 面板/表头
          line: 'var(--line)',   // 边框
          red: 'var(--red)',     // 达标✓/上涨/高危/攒股池页签
          green: 'var(--green)', // ROE≥15%/下跌/低位信号
          gold: 'var(--gold)',   // ROE≥10%/优质公司·等好价/金牌标的
          gray: 'var(--gray)',   // 未达标✗/中性数据/未入池
          orange: 'var(--orange)', // 橙杠/区域银行
          blue: 'var(--blue)',   // 悬浮/链接/选中行
        },
      },
    },
  },
  plugins: [],
}
