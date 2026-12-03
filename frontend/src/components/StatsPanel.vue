<script setup>
import { ref, computed, onMounted } from 'vue'
import { api } from '../api.js'

const s = ref(null)
const err = ref('')
const loading = ref(false)

const INTENT_CN = {
  logistics: '物流查询',
  aftersale: '售后办理',
  policy: '政策咨询',
  complaint: '投诉与情绪',
  chitchat: '寒暄闲聊',
  out_of_scope: '超出范围'
}

const intentRows = computed(() => {
  if (!s.value) return []
  const d = s.value.intent_distribution
  const max = Math.max(1, ...Object.values(d))
  return Object.entries(d).map(([k, v]) => ({ label: INTENT_CN[k] || k, value: v, pct: Math.round((v / max) * 100) }))
})

async function load() {
  loading.value = true
  err.value = ''
  try {
    s.value = await api.stats()
  } catch (e) {
    err.value = `加载失败：${e.message}`
  } finally {
    loading.value = false
  }
}

const pct = (v) => `${(v * 100).toFixed(1)}%`

onMounted(load)
</script>

<template>
  <div class="card">
    <div class="row">
      <h2 style="margin: 0">核心指标</h2>
      <div class="grow"></div>
      <button class="btn" @click="load" :disabled="loading">刷新</button>
    </div>
    <p class="muted" style="margin: 6px 0 0">
      全部由真实会话记录聚合得出，不使用假数据。数据源：SQLite messages 与 tickets 表。
    </p>
    <div class="err" v-if="err">{{ err }}</div>

    <div class="metrics" style="margin-top: 14px" v-if="s">
      <div class="metric"><div class="k">会话数</div><div class="v">{{ s.sessions }}</div></div>
      <div class="metric"><div class="k">自助解决率</div><div class="v" style="color: var(--ok)">{{ pct(s.self_solve_rate) }}</div></div>
      <div class="metric"><div class="k">转人工率</div><div class="v" style="color: var(--warn)">{{ pct(s.escalation_rate) }}</div></div>
      <div class="metric"><div class="k">平均轮次</div><div class="v">{{ s.avg_turns }}</div></div>
      <div class="metric"><div class="k">单会话成本</div><div class="v">{{ s.avg_cost_per_session }} 元</div></div>
      <div class="metric"><div class="k">累计成本</div><div class="v">{{ s.total_cost }} 元</div></div>
      <div class="metric"><div class="k">合规拦截次数</div><div class="v" :style="{ color: s.compliance_violations ? 'var(--danger)' : 'var(--ok)' }">{{ s.compliance_violations }}</div></div>
      <div class="metric"><div class="k">Token 消耗</div><div class="v" style="font-size: 17px">{{ s.prompt_tokens + s.completion_tokens }}</div></div>
    </div>
  </div>

  <div class="card" v-if="s">
    <h2>意图分布</h2>
    <div v-if="!intentRows.length" class="empty">暂无会话数据</div>
    <div v-for="r in intentRows" :key="r.label" class="bar-row">
      <div class="lbl">{{ r.label }}</div>
      <div class="bar-track"><div class="bar-fill" :style="{ width: r.pct + '%' }"></div></div>
      <div class="num">{{ r.value }}</div>
    </div>
  </div>

  <div class="card" v-if="s">
    <h2>工单情况</h2>
    <div class="metrics">
      <div class="metric"><div class="k">工单总数</div><div class="v">{{ s.tickets.total }}</div></div>
      <div class="metric"><div class="k">待处理</div><div class="v" style="color: var(--warn)">{{ s.tickets.open }}</div></div>
      <div class="metric"><div class="k">安全类</div><div class="v" style="color: var(--danger)">{{ s.tickets.safety }}</div></div>
      <div class="metric"><div class="k">标记 badcase</div><div class="v">{{ s.tickets.badcase }}</div></div>
    </div>
    <div class="row" style="margin-top: 12px">
      <div class="muted">按级别：</div>
      <span class="badge" v-for="(v, k) in s.tickets.by_level" :key="k">{{ k }}：{{ v }}</span>
    </div>
    <div class="row" style="margin-top: 6px">
      <div class="muted">按类型：</div>
      <span class="badge blue" v-for="(v, k) in s.tickets.by_category" :key="k">{{ k }}：{{ v }}</span>
    </div>
  </div>

  <div class="card">
    <h2>指标口径说明</h2>
    <table>
      <tbody>
        <tr><td style="width: 130px">自助解决率</td><td>未产生转人工工单的会话 ÷ 总会话数（北极星指标）</td></tr>
        <tr><td>转人工率</td><td>产生工单的会话 ÷ 总会话数。含规则强制升级与模型主动建单</td></tr>
        <tr><td>合规拦截次数</td><td>答复后置校验命中禁用承诺词、内部信息泄露或内部文档原文引用的次数，目标为 0</td></tr>
        <tr><td>单会话成本</td><td>累计 token 折算金额 ÷ 会话数，单价见 .env 中 PRICE_IN_PER_1K / PRICE_OUT_PER_1K</td></tr>
        <tr><td>护栏关系</td><td>自助解决率上升时，合规拦截次数与高风险误答率不得上升，否则视为「作弊式优化」</td></tr>
      </tbody>
    </table>
  </div>
</template>
