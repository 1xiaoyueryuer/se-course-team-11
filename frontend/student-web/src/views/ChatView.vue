<script setup lang="ts">
/**
 * 智能问答主界面：对话式交互。
 * - 回答通过 SSE 流式输出，「停止生成」中止请求并保留已收到的内容，不伪装成功。
 * - 回答正文只放 AI 的答复，检索到的来源资料单独以「来源卡片」展示，不混进正文。
 * - 逐条标注「AI 生成」并展示语料时效边界；失败 / 无依据时如实说明并引导转人工。
 * - 正文中的 [来源 N] 标记与下方来源卡片一一对应。
 */

import { computed, nextTick, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import * as aiApi from '@/api/ai'
import { CORPUS_CUTOFF_NOTICE } from '@/api/ai'
import { toApiError } from '@/api/client'
import type { ChatMessage, Citation, Conversation } from '@/types/api'

type GenerationStatus = ChatMessage['generation_status'] | 'streaming'

type DisplayMessage = Omit<ChatMessage, 'generation_status'> & {
  generation_status: GenerationStatus
}

interface ActiveStream {
  content: string
  citations: Citation[]
  status: GenerationStatus
  has_basis: boolean | null
  error_message: string | null
  created_at: string
}

const TRANSFER_KEYWORD = '转人工'

const router = useRouter()

// 状态
const question = ref('')
const sending = ref(false)
const messages = ref<ChatMessage[]>([])
const activeStream = ref<ActiveStream | null>(null)
const abortController = ref<AbortController | null>(null)
const conversations = ref<Conversation[]>([])
const currentConvId = ref<number | null>(null)
const showHistory = ref(false)
const msgContainer = ref<HTMLElement | null>(null)
const feedbacked = ref<Record<number, 'up' | 'down'>>({})

const displayMessages = computed<DisplayMessage[]>(() => {
  if (!activeStream.value) return messages.value
  const s = activeStream.value
  return [
    ...messages.value,
    {
      id: -1,
      conversation_id: currentConvId.value ?? 0,
      role: 'assistant',
      content: s.content,
      generation_status: s.status,
      has_basis: s.has_basis,
      error_message: s.error_message,
      model: null,
      latency_ms: null,
      created_at: s.created_at,
      citations: s.citations,
    },
  ]
})

function isTransferKeyword(text: string): boolean {
  return text.includes(TRANSFER_KEYWORD)
}

function toLocalMessage(stream: ActiveStream): ChatMessage {
  return {
    id: 0,
    conversation_id: currentConvId.value ?? 0,
    role: 'assistant',
    content: stream.content,
    generation_status: stream.status === 'streaming' ? 'failed' : stream.status,
    has_basis: stream.has_basis,
    error_message: stream.error_message,
    model: null,
    latency_ms: null,
    created_at: stream.created_at,
    citations: stream.citations,
  }
}

// 加载历史会话列表
async function loadConversations() {
  try {
    const page = await aiApi.listConversations(1, 50)
    conversations.value = page.items
  } catch { /* 静默 */ }
}

// 进入已有会话
async function openConversation(id: number) {
  try {
    const detail = await aiApi.getConversation(id)
    currentConvId.value = id
    messages.value = detail.messages
    showHistory.value = false
    scrollBottom()
  } catch (e) {
    ElMessage.error(toApiError(e).message)
  }
}

// 新建对话
function newConversation() {
  currentConvId.value = null
  messages.value = []
}

// 发送问题
async function send() {
  const q = question.value.trim()
  if (!q || sending.value) return
  // 关键词不走模型，也不写入对话，直接携带上一句真实问题转人工
  if (isTransferKeyword(q)) {
    question.value = ''
    transferToHuman()
    return
  }
  sending.value = true
  question.value = ''

  // 前端立即显示用户消息
  const userMsg: ChatMessage = {
    id: 0, conversation_id: 0, role: 'user', content: q,
    generation_status: 'completed', has_basis: null,
    error_message: null, model: null, latency_ms: null,
    created_at: new Date().toISOString(), citations: [],
  }
  messages.value.push(userMsg)
  activeStream.value = {
    content: '', citations: [], status: 'streaming',
    has_basis: null, error_message: null,
    created_at: new Date().toISOString(),
  }
  const controller = new AbortController()
  abortController.value = controller
  await scrollBottom()

  try {
    await aiApi.chatStream(q, currentConvId.value ?? undefined, {
      signal: controller.signal,
      onMeta: (conversationId) => {
        currentConvId.value = conversationId
      },
      onDelta: (chunk) => {
        if (activeStream.value) activeStream.value.content += chunk
        scrollBottom()
      },
      onCitations: (items) => {
        if (activeStream.value) activeStream.value.citations = items
      },
      onDone: (payload) => {
        if (activeStream.value) {
          activeStream.value.has_basis = payload.has_basis ?? null
          activeStream.value.status = 'completed'
        }
      },
    })

    const stream = activeStream.value
    if (stream?.status === 'completed' && currentConvId.value) {
      const convId = currentConvId.value
      try {
        // 同步服务端已保存的消息，获取真实 id 与引用，保证赞/踩可用
        const detail = await aiApi.getConversation(convId)
        messages.value = detail.messages
        activeStream.value = null
      } catch {
        messages.value.push(toLocalMessage(stream))
        activeStream.value = null
      }
    } else if (stream) {
      stream.status = 'failed'
      stream.error_message = '未收到完整答复，请重试或转人工咨询。'
      messages.value.push(toLocalMessage(stream))
      activeStream.value = null
    }
    loadConversations() // 更新侧边栏
  } catch (e) {
    const err = e as Error & { name?: string }
    const aborted = controller.signal.aborted || err?.name === 'AbortError'
    if (activeStream.value) {
      if (aborted) {
        activeStream.value.status = 'stopped'
        activeStream.value.error_message = null
      } else {
        activeStream.value.status = 'failed'
        activeStream.value.error_message = err?.message || '生成失败，请稍后重试或转人工咨询。'
      }
      messages.value.push(toLocalMessage(activeStream.value))
      activeStream.value = null
    }
    if (aborted) {
      ElMessage.info('已停止生成，保留已输出内容')
    }
    loadConversations()
  } finally {
    sending.value = false
    abortController.value = null
    await scrollBottom()
  }
}

// 停止生成：中止 SSE 连接，保留已收到的内容并标记为已停止
function stopGeneration() {
  if (!sending.value) return
  abortController.value?.abort()
}

// 复制回答正文
async function copyAnswer(content: string) {
  if (!content) return
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(content)
    } else {
      const textarea = document.createElement('textarea')
      textarea.value = content
      textarea.style.position = 'fixed'
      textarea.style.opacity = '0'
      document.body.appendChild(textarea)
      textarea.select()
      const copied = document.execCommand('copy')
      document.body.removeChild(textarea)
      if (!copied) throw new Error('copy failed')
    }
    ElMessage.success('已复制回答')
  } catch {
    ElMessage.error('复制失败，请手动选择文本复制')
  }
}

// 赞/踩
async function feedback(msgId: number, rating: 'up' | 'down') {
  try {
    await aiApi.sendFeedback(msgId, rating)
    feedbacked.value[msgId] = rating
    ElMessage.success(rating === 'up' ? '感谢反馈' : '已记录')
  } catch (e) {
    ElMessage.error(toApiError(e).message)
  }
}

// 转人工：把提问带到「发起咨询」页并预填正文（不自动提交）
function transferToHuman() {
  const lastUser = messages.value
    .filter(m => m.role === 'user' && !isTransferKeyword(m.content))
    .pop()
  const text = lastUser?.content ?? ''
  router.push({ name: 'submit', query: text ? { content: text } : {} })
}

// 回答正文渲染：[来源 N] 渲染成小标签
function renderContent(content: string): string {
  const escaped = content
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
  // 粗体 **x**
  let html = escaped.replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
  // [来源 N] → 上标标签
  html = html.replace(/\[来源\s*(\d+)\]/g, '<span class="cite-chip">[$1]</span>')
  return html.replace(/\n/g, '<br>')
}

// 来源卡片上是否被正文引用
function isReferenced(c: Citation): boolean {
  return c.referenced
}

function scrollBottom() {
  nextTick(() => {
    if (msgContainer.value) {
      msgContainer.value.scrollTop = msgContainer.value.scrollHeight
    }
  })
}

onMounted(() => loadConversations())
</script>

<template>
  <div class="ai-page">
    <!-- 历史对话侧栏 -->
    <div v-if="showHistory" class="history-panel">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
        <strong>历史对话</strong>
        <el-button size="small" text @click="newConversation">＋新对话</el-button>
      </div>
      <div v-if="conversations.length === 0" class="muted" style="padding:12px 4px">还没有历史对话</div>
      <div v-for="c in conversations" :key="c.id"
           class="history-item"
           :class="{ active: c.id === currentConvId }"
           @click="openConversation(c.id)">
        <div style="font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{{ c.title }}</div>
        <div class="muted">{{ c.updated_at.slice(0, 10) }}</div>
      </div>
    </div>

    <!-- 聊天区 -->
    <div class="chat-panel">
      <div class="chat-header">
        <el-button size="small" @click="showHistory = !showHistory">{{ showHistory ? '✕' : '☰' }}</el-button>
        <span style="font-weight:600">智能问答</span>
        <span class="muted">根据学校各部门公开答复回答问题，不相关或查不到时会如实告知</span>
        <span style="flex:1"></span>
        <el-button size="small" @click="newConversation">新对话</el-button>
      </div>
      <div class="cutoff-banner" role="note">{{ CORPUS_CUTOFF_NOTICE }}</div>

      <!-- 消息列表 -->
      <div ref="msgContainer" class="message-list">
        <div v-if="messages.length === 0" class="empty-state">
          <div style="font-size:48px;margin-bottom:16px">💬</div>
          <div style="font-size:16px;margin-bottom:6px">你好，我是校园事务智能问答助手</div>
          <div class="muted">
            我只负责宁大校园内的教学管理、学生事务、后勤服务等校园事务。<br>
            可以问我宿舍报修、图书馆开放时间、校园卡办理之类的校园问题～
          </div>
          <div class="suggestions">
            <el-button size="small" round @click="question='宿舍怎么报修'; send()">宿舍怎么报修？</el-button>
            <el-button size="small" round @click="question='图书馆开放时间是什么'; send()">图书馆开放时间？</el-button>
            <el-button size="small" round @click="question='校园卡丢了怎么补办'; send()">校园卡丢了怎么补办？</el-button>
          </div>
        </div>

        <div
          v-for="(msg, index) in displayMessages"
          :key="`${msg.role}-${msg.id || 'local'}-${index}`"
          class="message-turn"
        >
          <!-- 用户消息 -->
          <div v-if="msg.role === 'user'" class="user-row">
            <div class="user-bubble">{{ msg.content }}</div>
          </div>

          <!-- AI 消息 -->
          <div v-else class="ai-row">
            <div class="ai-avatar">🤖</div>
            <div class="ai-body">
              <div class="ai-meta">
                <span class="ai-label">AI 生成</span>
                <span v-if="msg.generation_status === 'streaming'" class="ai-status">正在生成…</span>
                <span v-else-if="msg.generation_status === 'stopped'" class="ai-status stopped">已停止生成</span>
                <span v-else-if="msg.generation_status === 'failed'" class="ai-status failed">生成失败</span>
                <el-button v-if="msg.content" size="small" text @click="copyAnswer(msg.content)">📋 复制</el-button>
              </div>

              <!-- 失败原因（不伪造回答） -->
              <el-alert
                v-if="msg.generation_status === 'failed' && msg.error_message"
                :title="`生成失败：${msg.error_message}`"
                type="error"
                :closable="false"
              />

              <div v-if="msg.content" :class="msg.has_basis === false ? 'refusal-box' : 'answer-box'">
                <!-- 正文：只放 AI 文本，不混入检索资料 -->
                <div class="answer-text" v-html="renderContent(msg.content)"></div>

                <div v-if="msg.has_basis === false" class="refusal-actions">
                  <el-button size="small" type="warning" @click="transferToHuman">📝 转人工咨询</el-button>
                </div>

                <!-- 来源卡片（独立展示） -->
                <div v-else-if="msg.citations.length" class="sources-block">
                  <div class="sources-title">📎 来源参考（{{ msg.citations.length }} 条公开答复）</div>
                  <div class="source-grid">
                    <div v-for="c in msg.citations" :key="c.rank" class="source-card"
                         :class="{ dimmed: !isReferenced(c) }">
                      <div class="source-head">
                        <span class="source-rank">[{{ c.rank }}]</span>
                        <span class="source-unit">{{ c.unit_name }}</span>
                        <span v-if="c.published_at" class="muted">· {{ c.published_at.slice(0, 10) }}</span>
                      </div>
                      <div class="source-snippet">{{ c.snippet }}…</div>
                      <a v-if="c.source_url" :href="c.source_url" target="_blank" rel="noopener" class="source-link">
                        查看原文 ↗
                      </a>
                    </div>
                  </div>
                </div>

                <!-- 反馈 / 转人工 -->
                <div v-if="msg.generation_status === 'completed' && msg.id" class="msg-actions">
                  <el-button size="small" text :type="feedbacked[msg.id] === 'up' ? 'primary' : ''"
                             @click="feedback(msg.id, 'up')">👍 有帮助</el-button>
                  <el-button size="small" text :type="feedbacked[msg.id] === 'down' ? 'primary' : ''"
                             @click="feedback(msg.id, 'down')">👎 没帮助</el-button>
                  <el-button size="small" text @click="transferToHuman">📝 转人工</el-button>
                </div>
                <div v-else-if="msg.generation_status === 'stopped' || msg.generation_status === 'failed'"
                     class="msg-actions">
                  <el-button size="small" type="warning" text @click="transferToHuman">📝 转人工咨询</el-button>
                </div>
              </div>
              <div v-else-if="msg.generation_status === 'failed'" class="msg-actions">
                <el-button size="small" type="warning" text @click="transferToHuman">📝 转人工咨询</el-button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 输入框 -->
      <div class="input-bar">
        <div style="display:flex;gap:8px;align-items:center">
          <el-input v-model="question" placeholder="输入你想了解的校园事务问题…" :maxlength="500" show-word-limit
                    @keyup.enter="send" :disabled="sending" />
          <el-button type="primary" :loading="sending" :disabled="sending" @click="send">发送</el-button>
          <el-button type="danger" plain :disabled="!sending" @click="stopGeneration">停止生成</el-button>
        </div>
        <div class="muted" style="margin-top:4px;font-size:11px">
          回答依据学校各部门公开答复生成，仅供参考；如需正式答复请通过意见通平台咨询。
        </div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.ai-page {
  display: flex;
  height: 100%;
  min-height: 0;
  overflow: hidden;
}

.history-panel {
  width: 260px;
  flex-shrink: 0;
  background: #fff;
  border-right: 1px solid #e4e7ed;
  overflow-y: auto;
  padding: 12px;
}

.history-item {
  padding: 8px;
  cursor: pointer;
  border-radius: 6px;
  margin-bottom: 4px;
}

.history-item:hover {
  background: #f5f7fa;
}

.history-item.active {
  background: #ecf5ff;
}

.chat-panel {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.chat-header {
  padding: 10px 16px;
  background: #fff;
  border-bottom: 1px solid #e4e7ed;
  display: flex;
  align-items: center;
  gap: 10px;
}

.cutoff-banner {
  padding: 6px 16px;
  background: #fdf6ec;
  border-bottom: 1px solid #faecd8;
  color: #b88230;
  font-size: 12px;
  line-height: 1.5;
}

.message-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 20px 16px;
  overscroll-behavior: contain;
}

.message-turn {
  margin-bottom: 18px;
}

.empty-state {
  text-align: center;
  padding: 64px 0 40px;
  color: #606266;
}

.suggestions {
  margin-top: 20px;
  display: flex;
  gap: 8px;
  justify-content: center;
  flex-wrap: wrap;
}

.user-row {
  display: flex;
  justify-content: flex-end;
}

.user-bubble {
  max-width: 70%;
  background: #409eff;
  color: #fff;
  padding: 10px 14px;
  border-radius: 12px 12px 4px 12px;
  line-height: 1.6;
  white-space: pre-wrap;
  word-break: break-word;
}

.ai-row {
  display: flex;
  gap: 10px;
}

.ai-avatar {
  flex-shrink: 0;
  width: 34px;
  height: 34px;
  background: #ecf5ff;
  border-radius: 50%;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 17px;
}

.ai-body {
  max-width: 78%;
  min-width: 0;
}

.ai-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 4px;
  font-size: 12px;
}

.ai-label {
  display: inline-block;
  padding: 1px 6px;
  color: #409eff;
  background: #ecf5ff;
  border: 1px solid #d9ecff;
  border-radius: 3px;
  font-weight: 600;
}

.ai-status {
  color: #909399;
}

.ai-status.stopped {
  color: #e6a23c;
}

.ai-status.failed {
  color: #f56c6c;
}

.answer-box {
  background: #f5f7fa;
  border: 1px solid #e9edf2;
  padding: 12px 16px;
  border-radius: 4px 12px 12px 12px;
  line-height: 1.75;
}

.answer-text {
  word-break: break-word;
}

.answer-text :deep(.cite-chip) {
  display: inline-block;
  margin: 0 1px;
  padding: 0 4px;
  font-size: 11px;
  color: #409eff;
  background: #ecf5ff;
  border-radius: 3px;
}

.refusal-box {
  background: #fdf6ec;
  padding: 12px 16px;
  border-radius: 4px 12px 12px 12px;
  border: 1px solid #faecd8;
}

.refusal-actions {
  margin-top: 10px;
}

.sources-block {
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px dashed #dcdfe6;
}

.sources-title {
  font-size: 12px;
  color: #909399;
  margin-bottom: 6px;
}

.source-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 8px;
}

.source-card {
  font-size: 12px;
  padding: 8px 10px;
  background: #fff;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  line-height: 1.5;
}

.source-card.dimmed {
  opacity: 0.72;
}

.source-head {
  margin-bottom: 4px;
}

.source-rank {
  font-weight: 700;
  color: #409eff;
  margin-right: 4px;
}

.source-unit {
  color: #303133;
}

.source-snippet {
  color: #606266;
  word-break: break-word;
}

.source-link {
  display: inline-block;
  margin-top: 4px;
  font-size: 11px;
  color: #409eff;
  text-decoration: none;
}

.msg-actions {
  margin-top: 8px;
  display: flex;
  gap: 4px;
  flex-wrap: wrap;
}

.input-bar {
  flex: 0 0 auto;
  padding: 12px 16px;
  background: #fff;
  border-top: 1px solid #e4e7ed;
  padding-bottom: max(12px, env(safe-area-inset-bottom));
}
</style>
