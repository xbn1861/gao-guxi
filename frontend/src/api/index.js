/**
 * 纯静态数据层：直接读取 public/data.json（无后端 API）。
 * data.json 由根目录 build_static.py 生成，GitHub Actions 每交易日自动更新。
 */
const DATA_URL = import.meta.env.VITE_DATA_URL || '/data.json'

/** 拉取静态数据；?t= 时间戳防托管平台缓存旧文件 */
export async function fetchStaticData() {
  const resp = await fetch(`${DATA_URL}?t=${Date.now()}`)
  if (!resp.ok) {
    throw new Error(`data.json 加载失败 (HTTP ${resp.status})`)
  }
  return await resp.json()
}
