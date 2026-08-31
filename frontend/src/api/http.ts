import axios from 'axios'

export const API_BASE = (import.meta.env.VITE_API_BASE as string) || '/api'

export const http = axios.create({
  baseURL: API_BASE,
  timeout: 30000,
})

// 管理接口自动携带密码头
http.interceptors.request.use((config) => {
  const pwd = localStorage.getItem('admin_password')
  if (pwd) config.headers['X-Admin-Password'] = pwd
  return config
})

export function adminPassword(): string {
  return localStorage.getItem('admin_password') || ''
}
