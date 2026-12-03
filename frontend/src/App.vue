<script setup>
import { ref, onMounted } from 'vue'
import { api } from './api.js'
import ChatPanel from './components/ChatPanel.vue'
import TicketPanel from './components/TicketPanel.vue'
import KbPanel from './components/KbPanel.vue'
import StatsPanel from './components/StatsPanel.vue'

const tab = ref('chat')
const users = ref([])
const health = ref(null)
const err = ref('')

const TABS = [
  { key: 'chat', label: '客服对话', icon: 'M4 4h16v12H8l-4 4V4z' },
  { key: 'tickets', label: '工单后台', icon: 'M3 7h18v3a2 2 0 0 0 0 4v3H3v-3a2 2 0 0 0 0-4V7z' },
  { key: 'kb', label: '知识库管理', icon: 'M5 2h14v20H5a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zm2 4v2h8V6H7z' },
  { key: 'stats', label: '指标看板', icon: 'M4 20v-9h3v9H4zm6.5 0V4h3v16h-3zM17 20v-6h3v6h-3z' }
]

onMounted(async () => {
  try {
    health.value = await api.health()
    users.value = await api.users()
  } catch (e) {
    err.value = `后端连接失败：${e.message}。请先运行 run.py 启动服务。`
  }
})
</script>

<template>
  <header class="top">
    <div class="brand">
      <div class="logo">
        <svg viewBox="0 0 24 24"><path d="M12 2a9 9 0 0 0-9 9v5.5A3.5 3.5 0 0 0 6.5 20H9v-8H5.1v-1a6.9 6.9 0 0 1 13.8 0v1H15v8h2.5a3.5 3.5 0 0 0 3.5-3.5V11a9 9 0 0 0-9-9z"/></svg>
      </div>
      <div>
        <h1>星澜数码 · 售后 AI 客服智能体</h1>
        <div class="sub">
          <span class="pill ok" v-if="health"><i class="dot"></i>服务正常 · 知识库 {{ health.kb_chunks }} 个文本块</span>
          <span class="pill" v-else><i class="dot"></i>正在连接后端…</span>
        </div>
      </div>
    </div>
    <nav class="tabs">
      <button v-for="t in TABS" :key="t.key" :class="{ on: tab === t.key }" @click="tab = t.key">
        <svg viewBox="0 0 24 24"><path :d="t.icon" /></svg>{{ t.label }}
      </button>
    </nav>
  </header>

  <div v-if="err" class="card err">{{ err }}</div>

  <ChatPanel v-if="tab === 'chat' && !err" :users="users" />
  <TicketPanel v-else-if="tab === 'tickets' && !err" :users="users" />
  <KbPanel v-else-if="tab === 'kb' && !err" />
  <StatsPanel v-else-if="tab === 'stats' && !err" />
</template>
