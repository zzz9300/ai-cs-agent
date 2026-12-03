<script setup>
import { ref, onMounted } from 'vue'
import { api } from '../api.js'

const kb = ref(null)
const filename = ref('')
const content = ref('')
const busy = ref(false)
const msg = ref('')
const err = ref('')

const TEMPLATE = `# 文档标题

生效日期：2026-12-03　文档版本：v1.0　适用范围：星澜数码官方旗舰店

## 一、小节标题

- 规则要点一
- 规则要点二

## 二、常见问题

1. **问题**：处理方式与时效。
`

async function load() {
  err.value = ''
  try {
    kb.value = await api.kb()
  } catch (e) {
    err.value = `加载失败：${e.message}`
  }
}

async function reindex() {
  busy.value = true
  msg.value = ''
  err.value = ''
  try {
    const r = await api.reindex()
    msg.value = `重建完成：${r.docs} 篇文档 → ${r.chunks} 个文本块（内部块 ${r.internal_chunks} 个）`
    await load()
  } catch (e) {
    err.value = `重建失败：${e.message}`
  } finally {
    busy.value = false
  }
}

async function save() {
  if (!filename.value.endsWith('.md')) {
    err.value = '文件名必须以 .md 结尾'
    return
  }
  busy.value = true
  msg.value = ''
  err.value = ''
  try {
    const r = await api.saveDoc(filename.value, content.value)
    msg.value = `已保存 ${r.saved} 并重建索引：${r.chunks} 个文本块`
    filename.value = ''
    content.value = ''
    await load()
  } catch (e) {
    err.value = `保存失败：${e.message}`
  } finally {
    busy.value = false
  }
}

async function remove(doc) {
  if (!confirm(`确认删除 ${doc.filename}？删除后会自动重建索引。`)) return
  busy.value = true
  err.value = ''
  try {
    const r = await api.deleteDoc(doc.filename)
    msg.value = `已删除 ${r.deleted}，索引重建为 ${r.chunks} 个文本块`
    await load()
  } catch (e) {
    err.value = `删除失败：${e.message}`
  } finally {
    busy.value = false
  }
}

function useTemplate() {
  content.value = TEMPLATE
}

onMounted(load)
</script>

<template>
  <div class="card">
    <div class="row">
      <h2 style="margin: 0">知识库（{{ kb ? kb.total_chunks : '…' }} 个文本块，其中内部块 {{ kb ? kb.internal_chunks : '…' }} 个）</h2>
      <div class="grow"></div>
      <button class="btn" @click="load">刷新</button>
      <button class="btn primary" @click="reindex" :disabled="busy">重建索引</button>
    </div>
    <p class="muted" style="margin: 8px 0 0">
      标「内部」的文档只用于让 Agent 判断如何处理，答复时不会作为引用来源展示给用户。
    </p>

    <table style="margin-top: 12px" v-if="kb">
      <thead>
        <tr><th>文档</th><th>文本块</th><th>内部块</th><th>字数</th><th>密级</th><th>已入库</th><th>操作</th></tr>
      </thead>
      <tbody>
        <tr v-for="d in kb.docs" :key="d.filename">
          <td>{{ d.filename }}</td>
          <td>{{ d.chunks }}</td>
          <td>{{ d.internal_chunks }}</td>
          <td>{{ d.chars }}</td>
          <td><span class="badge" :class="d.doc_internal ? 'red' : 'green'">{{ d.doc_internal ? '内部' : '对外' }}</span></td>
          <td><span class="badge" :class="d.indexed ? 'blue' : 'orange'">{{ d.indexed ? '是' : '未入库' }}</span></td>
          <td><button class="btn danger" @click="remove(d)" :disabled="busy">删除</button></td>
        </tr>
      </tbody>
    </table>

    <div class="ok-text" style="margin-top: 8px" v-if="msg">{{ msg }}</div>
    <div class="err" v-if="err">{{ err }}</div>
  </div>

  <div class="card">
    <h2>新增 / 覆盖文档</h2>
    <div class="row" style="margin-bottom: 10px">
      <input type="text" v-model="filename" placeholder="文件名，例如 11_以旧换新政策.md" style="width: 320px" />
      <button class="btn" @click="useTemplate">插入模板</button>
    </div>
    <textarea v-model="content" rows="12" placeholder="粘贴 Markdown 内容，保存后会自动切分、向量化并重建索引"></textarea>
    <div class="row" style="margin-top: 10px">
      <button class="btn primary" @click="save" :disabled="busy || !filename || !content">保存并重建索引</button>
      <span class="muted">保存会调用向量化接口，约需数秒</span>
    </div>
  </div>
</template>
