<script setup>
import { ref, nextTick } from 'vue'
import { api } from '../api.js'

const props = defineProps({ users: Array })

const userId = ref('')
const currentUser = ref({})
const messages = ref([])
const input = ref('')
const sessionId = ref(null)
const loading = ref(false)
const err = ref('')
const msgsEl = ref(null)
const orders = ref([])

const QUICK = [
  '我的耳机怎么还没到？',
  '耳机右边没声音了，怎么办',
  '退款一般几天能到账？',
  '保修期是多久？',
  '充电器充电时特别烫，还有焦味',
  '你们发错货了，必须赔我500，不然我投诉到12315',
  '你们这款耳机能连 PS5 吗？',
  '帮我写一份周报'
]

async function pickUser(u) {
  userId.value = u.user_id
  currentUser.value = u
  orders.value = await api.orders(u.user_id)
  resetSession()
}

function resetSession() {
  sessionId.value = null
  messages.value = []
  err.value = ''
}

async function send(text) {
  const content = (text ?? input.value).trim()
  if (!content || loading.value) return
  if (!userId.value) {
    err.value = '请先在左侧选择一个用户身份'
    return
  }
  err.value = ''
  input.value = ''
  messages.value.push({ role: 'user', content })
  loading.value = true
  scroll()
  try {
    const r = await api.chat({ user_id: userId.value, message: content, session_id: sessionId.value })
    sessionId.value = r.session_id
    messages.value.push({ role: 'assistant', content: r.answer, ...r })
  } catch (e) {
    err.value = `请求失败：${e.message}`
  } finally {
    loading.value = false
    scroll()
  }
}

function scroll() {
  nextTick(() => {
    if (msgsEl.value) msgsEl.value.scrollTop = msgsEl.value.scrollHeight
  })
}
</script>

<template>
  <div class="chat-wrap">
    <div>
      <div class="card">
        <h2>选择用户身份</h2>
        <div
          v-for="u in props.users"
          :key="u.user_id"
          class="user-item"
          :class="{ on: userId === u.user_id }"
          @click="pickUser(u)"
        >
          <div class="u-ava">{{ u.name.charAt(0) }}</div>
          <div>
            <div class="n">{{ u.name }}</div>
            <div class="muted">{{ u.user_id }} · {{ u.member_level }}</div>
            <div class="muted">{{ u.phone_masked }} · {{ u.order_count }} 笔订单 · {{ u.points }} 积分</div>
          </div>
        </div>
      </div>

      <div class="card" v-if="orders.length">
        <h2>该用户的订单</h2>
        <div v-for="o in orders" :key="o.order_id" class="order-item">
          <div style="font-size: 13px">{{ o.product_name }}</div>
          <div class="muted">
            {{ o.order_id }} ·
            <span class="badge" :class="{ green: o.status === '已完成', orange: o.status === '运输中' || o.status === '待发货', blue: o.status === '已签收', red: o.status === '退款中' }">{{ o.status }}</span>
          </div>
        </div>
      </div>

      <div class="card">
        <h2>快速提问</h2>
        <div class="chips">
          <button v-for="q in QUICK" :key="q" class="btn chip" @click="send(q)">{{ q }}</button>
        </div>
      </div>
    </div>

    <div class="card chat-box">
      <div class="row" style="margin-bottom: 10px">
        <h2 style="margin: 0">对话</h2>
        <div class="grow"></div>
        <span class="muted" v-if="sessionId">会话 {{ sessionId }}</span>
        <button class="btn" @click="resetSession">新建会话</button>
      </div>

      <div class="msgs" ref="msgsEl">
        <div v-if="!messages.length" class="empty">
          先在左侧选择一个用户身份，然后提问。<br />
          试试「充电器充电时特别烫，还有焦味」——看规则层如何直接拦截。
        </div>

        <div v-for="(m, i) in messages" :key="i" class="msg" :class="m.role === 'user' ? 'me' : 'bot'">
          <div class="ava bot-ava" v-if="m.role !== 'user'">
            <svg viewBox="0 0 24 24"><path d="M12 2a9 9 0 0 0-9 9v5.5A3.5 3.5 0 0 0 6.5 20H9v-8H5.1v-1a6.9 6.9 0 0 1 13.8 0v1H15v8h2.5a3.5 3.5 0 0 0 3.5-3.5V11a9 9 0 0 0-9-9z"/></svg>
          </div>
          <div class="bubble">
            <div>{{ m.content }}</div>

            <template v-if="m.role === 'assistant'">
              <div class="ticket-card" v-if="m.ticket">
                已创建工单 <b>{{ m.ticket.ticket_id }}</b>
                <span class="badge red">{{ m.ticket.level }}</span>
                响应时效：{{ m.ticket.sla }}
              </div>

              <div class="meta-line">
                <span class="badge" :class="m.intent_label && m.intent_label.indexOf('规则拦截') === 0 ? 'red' : 'blue'">{{ m.intent_label }}</span>
                <span class="badge" :class="m.escalated ? 'orange' : 'green'">
                  {{ m.escalated ? '已转人工' : 'AI 自助' }}
                </span>
                <span class="badge">工具轮次 {{ m.steps }}</span>
                <span class="badge">
                  {{ m.usage.prompt_tokens + m.usage.completion_tokens }} tokens · {{ m.cost }} 元
                </span>
                <span class="badge red" v-if="m.violations && m.violations.length">
                  合规拦截 {{ m.violations.length }} 项
                </span>
              </div>

              <div class="cite" v-if="m.citations && m.citations.length">
                依据：{{ m.citations.map(c => c.doc.replace(/^\d+_/, '') + ' · ' + c.section).join('；') }}
              </div>

              <details class="trace">
                <summary>决策轨迹（{{ (m.trace || []).length }} 步）</summary>
                <pre>{{ JSON.stringify(m.trace, null, 2) }}</pre>
              </details>
            </template>
          </div>
          <div class="ava me-ava" v-if="m.role === 'user'">{{ (currentUser.name || '我').charAt(0) }}</div>
        </div>

        <div v-if="loading" class="msg bot">
          <div class="ava bot-ava">
            <svg viewBox="0 0 24 24"><path d="M12 2a9 9 0 0 0-9 9v5.5A3.5 3.5 0 0 0 6.5 20H9v-8H5.1v-1a6.9 6.9 0 0 1 13.8 0v1H15v8h2.5a3.5 3.5 0 0 0 3.5-3.5V11a9 9 0 0 0-9-9z"/></svg>
          </div>
          <div class="bubble typing"><span></span><span></span><span></span></div>
        </div>
      </div>

      <div class="err" v-if="err">{{ err }}</div>

      <div class="input-bar">
        <input
          type="text"
          v-model="input"
          placeholder="输入售后问题，回车发送"
          @keyup.enter="send()"
          :disabled="loading"
        />
        <button class="btn primary" @click="send()" :disabled="loading || !input.trim()">发送</button>
      </div>
    </div>
  </div>
</template>
