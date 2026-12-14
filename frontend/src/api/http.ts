import axios from 'axios'

export const API_BASE = (import.meta.env.VITE_API_BASE as string) || '/api'
// 旧版本曾把明文密码保存在这里。升级后只使用 HttpOnly 会话。
localStorage.removeItem('admin_password')
export const http = axios.create({ baseURL: API_BASE, timeout: 30000, withCredentials: true })
