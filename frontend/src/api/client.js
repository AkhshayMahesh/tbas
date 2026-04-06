import axios from 'axios'

const backendBaseUrl = import.meta.env.VITE_BACKEND_URL || 'http://localhost:8000'

export const api = axios.create({
  baseURL: backendBaseUrl,
})

export function getTallyStatus() {
  return api.get('/api/v1/tally/status')
}

export function refreshMasterData() {
  return api.post('/api/v1/tally/master/refresh')
}

export function getMasterData() {
  return api.get('/api/v1/tally/master')
}

export function uploadBills(files) {
  const form = new FormData()
  for (const f of files) form.append('files', f)
  return api.post('/api/v1/bills/upload', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export function processBill(billId) {
  return api.post(`/api/v1/bills/${billId}/process`)
}

export function getBill(billId) {
  return api.get(`/api/v1/bills/${billId}`)
}

/** Review queue: optional comma-separated statuses (defaults on server). */
export function listBillsForReview(params = {}) {
  return api.get('/api/v1/bills', { params })
}

export function skipBill(billId, body) {
  return api.post(`/api/v1/bills/${billId}/skip`, body ?? {})
}

export function patchExtract(billId, payload) {
  return api.patch(`/api/v1/extract/${billId}`, payload)
}

export function resolveExtract(billId, payload) {
  return api.post(`/api/v1/extract/${billId}/resolve`, payload)
}

export function previewVoucher(billId) {
  return api.post(`/api/v1/vouchers/${billId}/preview`)
}

export function postVoucher(billId) {
  return api.post(`/api/v1/vouchers/${billId}/post`)
}

export function getAuditLog({ page = 1, pageSize = 20 } = {}) {
  return api.get('/api/v1/bills/audit', {
    params: { page, page_size: pageSize },
  })
}

