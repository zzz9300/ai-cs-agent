<script setup>
import { ref, computed, onMounted } from 'vue'
import { api } from '../api.js'

const props = defineProps({ users: Array })

const tickets = ref([])
const loading = ref(false)
const msg = ref('')
const filterLevel = ref('全部')
const filterStatus = ref('全部')

const userName = computed(() => {
  const m = {}
  for (const u of props.users || []) m[u.user_id] = u.name
  return m
})

const filtered = computed(() =>
  tickets.value.filter(
    (t) =>
      (filterLevel.value === '全部' || t.level === filterLevel.value) &&
      (filterStatus.value === '全部' || t.status === filterStatus.value)
  )
)

async function load() {
  loading.value = true
  msg.value = ''
  try {
    tickets.value = await api.tickets()
  } catch (e) {
    msg.value = `加载失败：${e.message}`
  } finally {
    loading.value = false
  }
}

async function setStatus(t, status) {
  try {
    const updated = await api.setTicketStatus(t.ticket_id, status)
    Object.assign(t, updated)
    msg.value = `${t.ticket_id} 状态已更新为「${status}」`
  } catch (e) {
    msg.value = `操作失败：${e.message}`
  }
}

async function toggleBadcase(t) {
  try {
    const updated = await api.setBadcase(t.ticket_id, t.is_badcase ? 0 : 1)
    Object.assign(t, updated)
    msg.value = updated.is_badcase ? `${t.ticket_id} 已标记为 badcase，可用于复盘` : `${t.ticket_id} 已取消 badcase 标记`
  } catch (e) {
    msg.value = `操作失败：${e.message}`
  }
}

onMounted(load)
</script>

<template>
  <div class="card">
    <div class="row">
      <h2 style="margin: 0">工单列表（{{ filtered.length }}）</h2>
      <div class="grow"></div>
      <select v-model="filterLevel">
        <option>全部</option><option>L1</option><option>L2</option><option>L3</option><option>L4</option>
      </select>
      <select v-model="filterStatus">
        <option>全部</option><option>待处理</option><option>处理中</option><option>已解决</option><option>已关闭</option>
      </select>
      <button class="btn" @click="load" :disabled="loading">刷新</button>
    </div>

    <div class="ok-text" style="margin-top: 8px" v-if="msg">{{ msg }}</div>

    <table style="margin-top: 12px">
      <thead>
        <tr>
          <th>工单号</th><th>时间</th><th>用户</th><th>类型</th><th>级别</th>
          <th>问题</th><th>安全</th><th>状态</th><th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="t in filtered" :key="t.ticket_id">
          <td style="white-space: nowrap">{{ t.ticket_id }}</td>
          <td class="muted" style="white-space: nowrap">{{ t.created_at }}</td>
          <td>{{ userName[t.user_id] || t.user_id }}</td>
          <td>{{ t.type }}<div class="muted">{{ t.category }}</div></td>
          <td>
            <span class="badge" :class="{ red: t.level === 'L3' || t.level === 'L4', orange: t.level === 'L2' }">
              {{ t.level }}
            </span>
            <div class="muted">{{ t.sla }}</div>
          </td>
          <td style="max-width: 320px">
            {{ t.issue }}
            <div class="muted">情绪：{{ t.emotion }}<span v-if="t.order_id"> · {{ t.order_id }}</span></div>
          </td>
          <td><span class="badge red" v-if="t.safety_flag">安全</span><span v-else class="muted">—</span></td>
          <td>
            <span class="badge" :class="{ green: t.status === '已解决', orange: t.status === '处理中' }">{{ t.status }}</span>
            <div v-if="t.is_badcase"><span class="badge red">badcase</span></div>
          </td>
          <td style="white-space: nowrap">
            <select :value="t.status" @change="setStatus(t, $event.target.value)">
              <option>待处理</option><option>处理中</option><option>已解决</option><option>已关闭</option>
            </select>
            <button class="btn danger" style="margin-left: 6px" @click="toggleBadcase(t)">
              {{ t.is_badcase ? '取消标记' : '标 badcase' }}
            </button>
          </td>
        </tr>
        <tr v-if="!filtered.length">
          <td colspan="9" class="empty">暂无工单。去「客服对话」里问一句「充电器发烫」试试。</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
