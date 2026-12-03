async function request(path, options = {}) {
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...options
  })
  if (!res.ok) {
    let detail = `${res.status}`
    try {
      detail = (await res.json()).detail || detail
    } catch (e) { /* 忽略解析失败 */ }
    throw new Error(detail)
  }
  return res.json()
}

export const api = {
  health: () => request('/api/health'),
  users: () => request('/api/users'),
  orders: (userId) => request(`/api/orders?user_id=${encodeURIComponent(userId)}`),
  chat: (payload) => request('/api/chat', { method: 'POST', body: JSON.stringify(payload) }),
  tickets: () => request('/api/tickets?limit=100'),
  setTicketStatus: (id, status) =>
    request(`/api/tickets/${id}/status`, { method: 'POST', body: JSON.stringify({ status }) }),
  setBadcase: (id, flag) =>
    request(`/api/tickets/${id}/badcase`, { method: 'POST', body: JSON.stringify({ flag }) }),
  kb: () => request('/api/kb'),
  reindex: () => request('/api/kb/reindex', { method: 'POST' }),
  saveDoc: (filename, content) =>
    request('/api/kb/doc', { method: 'POST', body: JSON.stringify({ filename, content }) }),
  deleteDoc: (filename) => request(`/api/kb/doc/${encodeURIComponent(filename)}`, { method: 'DELETE' }),
  stats: () => request('/api/stats')
}
