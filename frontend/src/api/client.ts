import axios from 'axios'
import { ElMessage } from 'element-plus'

const http = axios.create({
  baseURL: '/api',
  timeout: 180000,
})

http.interceptors.response.use(
  (resp) => resp,
  (error) => {
    const detail = error?.response?.data?.detail
    let message = error?.message || '请求失败'
    if (typeof detail === 'string') {
      message = detail
    } else if (detail && typeof detail === 'object') {
      message = detail.message || JSON.stringify(detail)
    } else if (Array.isArray(detail) && detail.length) {
      message = detail.map((d: { msg?: string }) => d.msg).join('；')
    }
    if (error?.response?.status === 0 || error.code === 'ERR_NETWORK') {
      message = '无法连接后端服务，请确认后端已启动（默认 http://127.0.0.1:8000）。'
    }
    ElMessage.error(message)
    return Promise.reject(new Error(message))
  },
)

export default http