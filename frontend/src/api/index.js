import axios from 'axios'

export const api = axios.create({
  baseURL: '/api',
  timeout: 60000,
})

export function expireSession(token) {
  if (!token || localStorage.getItem('eh_token') !== token) return
  localStorage.removeItem('eh_token')
  if (location.pathname !== '/login') location.assign('/login')
}

api.interceptors.request.use((config) => {
  const token = localStorage.getItem('eh_token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

api.interceptors.response.use(
  (res) => res,
  (err) => {
    if (err.response?.status === 401 && err.config?.url !== '/auth/login') {
      expireSession(err.config?.headers?.Authorization?.slice(7))
    }
    return Promise.reject(err)
  }
)
