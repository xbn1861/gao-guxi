/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js}'],
  theme: {
    extend: {
      colors: {
        // docs/03-前端UI设计规范.md §2 色彩规范（深色金融终端）
        terminal: {
          bg: '#0D1117',     // 页面底色
          panel: '#161B22',  // 面板/表头
          line: '#30363D',   // 边框
          red: '#F85149',    // 达标✓/上涨/高危/攒股池页签
          green: '#3FB950',  // ROE≥15%/下跌/低位信号
          gold: '#D29922',   // ROE≥10%/优质公司·等好价/金牌标的
          gray: '#8B949E',   // 未达标✗/中性数据/未入池
          orange: '#F0883E', // 橙杠/区域银行
          blue: '#58A6FF',   // 悬浮/链接/选中行
        },
      },
    },
  },
  plugins: [],
}
