<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'

import { askAi } from '@/api/ai'
import { toApiError } from '@/api/client'
import type { AiCitation } from '@/types/api'

interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  citations?: AiCitation[]
  notice?: string
  mode?: string
  question?: string
  suggestions?: string[]
}

interface HistoryItem {
  id: string
  question: string
  answer: string
  citations: AiCitation[]
  notice: string
  mode: string
  created_at: string
}

const HISTORY_KEY = 'se-student-ai-history'
const MAX_HISTORY = 20
const MAX_QUESTION_LENGTH = 500

const CATEGORIES = [
  { icon: '🎓', label: '教务事务', desc: '选课、考试与成绩' },
  { icon: '🪪', label: '学籍与证明', desc: '学籍异动与在读证明' },
  { icon: '🏠', label: '住宿管理', desc: '宿舍分配、退宿与调整' },
  { icon: '🍚', label: '食堂服务', desc: '就餐、餐卡与服务' },
  { icon: '🌐', label: '校园网络', desc: '账号、无线网与故障' },
  { icon: '🛡️', label: '校园安全', desc: '门禁、户籍与通行' },
  { icon: '🔧', label: '后勤维修', desc: '水电、报修与物业' },
  { icon: '💰', label: '收费与资助', desc: '学费、奖助与贷款' },
  { icon: '💼', label: '就业与实习', desc: '就业手续与招聘实习' },
  { icon: '🏫', label: '学院事务', desc: '教学、导师与实验室' },
  { icon: '📚', label: '图书馆服务', desc: '借阅、文献与研讨间' },
  { icon: '📋', label: '其他', desc: '其他未归类问题' },
]

const RECOMMENDATIONS = [
  '宿舍空调不制冷怎么报修',
  '校园网无法连接怎么办',
  '图书馆开放时间',
  '食堂就餐建议',
  '成绩单怎么办理',
  '选课问题咨询',
  '学费缴纳方式',
  '就业手续办理',
  '宿舍退宿流程',
  '校园网账号问题',
  '在读证明怎么开',
  '助学金申请条件',
]

const HOT_SERVICES = [
  { label: '公开大厅', name: 'public' },
  { label: '发起咨询', name: 'submit' },
  { label: '我的咨询', name: 'mine' },
  { label: '个人中心', name: 'profile' },
]

const router = useRouter()
const messagesRef = ref<HTMLElement | null>(null)
const input = ref('')
const sending = ref(false)
const messages = ref<ChatMessage[]>([])
const history = ref<HistoryItem[]>([])
const recommendationOffset = ref(0)
let messageSeq = 0

const visibleRecommendations = computed(() =>
  Array.from(
    { length: 6 },
    (_, index) => RECOMMENDATIONS[(recommendationOffset.value + index) % RECOMMENDATIONS.length],
  ),
)

function nextId(prefix: string): string {
  messageSeq += 1
  return `${prefix}-${Date.now()}-${messageSeq}`
}

function welcomeMessage(): ChatMessage {
  return {
    id: nextId('welcome'),
    role: 'assistant',
    content:
      '您好，我是校园事务智能问答助手（简易版）。我会在平台已办结并公开的咨询答复中为您查找依据；若未找到相关公开答复，会如实说明并引导您转人工提问。',
    notice: '当前为简易检索版，未接入大模型，只引用平台已办结公开答复。',
    mode: 'welcome',
    suggestions: ['教务事务', '住宿管理', '校园网络', '图书馆服务'],
  }
}

function loadHistory(): HistoryItem[] {
  try {
    const raw = localStorage.getItem(HISTORY_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? (parsed as HistoryItem[]) : []
  } catch {
    return []
  }
}

function persistHistory(): void {
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(history.value))
  } catch {
    // 本地存储不可用时仅保留当前会话历史，不影响问答
  }
}

async function scrollToBottom(): Promise<void> {
  await nextTick()
  if (messagesRef.value) {
    messagesRef.value.scrollTop = messagesRef.value.scrollHeight
  }
}

function addHistory(question: string, answer: string, citations: AiCitation[], notice: string, mode: string): void {
  history.value = [
    {
      id: nextId('history'),
      question,
      answer,
      citations,
      notice,
      mode,
      created_at: new Date().toISOString(),
    },
    ...history.value,
  ].slice(0, MAX_HISTORY)
  persistHistory()
}

async function sendQuestion(raw?: string): Promise<void> {
  const question = (raw ?? input.value).trim().slice(0, MAX_QUESTION_LENGTH)
  if (!question || sending.value) {
    return
  }
  input.value = ''
  messages.value.push({ id: nextId('user'), role: 'user', content: question })
  sending.value = true
  void scrollToBottom()
  try {
    const result = await askAi(question)
    messages.value.push({
      id: nextId('assistant'),
      role: 'assistant',
      content: result.answer,
      citations: result.citations,
      notice: result.notice,
      mode: result.mode,
      question,
    })
    addHistory(question, result.answer, result.citations, result.notice, result.mode)
  } catch (error) {
    messages.value.push({
      id: nextId('assistant'),
      role: 'assistant',
      content: `智能问答服务暂时不可用：${toApiError(error).message}。请稍后重试，或点击“转人工提问”提交咨询。`,
      notice: '本次未获取到回复，未生成任何内容。',
      mode: 'error',
      question,
    })
  } finally {
    sending.value = false
    void scrollToBottom()
  }
}

function askCategory(label: string): void {
  void sendQuestion(`${label}相关问题`)
}

function transferToHuman(question: string | undefined): void {
  const content = (question ?? '').trim().slice(0, 1000)
  void router.push({ name: 'submit', query: content ? { content } : {} })
}

function openPublic(consultationId: number): void {
  void router.push({ name: 'public-detail', params: { id: consultationId } })
}

function clearChat(): void {
  messages.value = [welcomeMessage()]
  void scrollToBottom()
}

function clearHistory(): void {
  history.value = []
  try {
    localStorage.removeItem(HISTORY_KEY)
  } catch {
    // ignore
  }
  ElMessage.success('历史记录已清空')
}

function loadHistoryItem(item: HistoryItem): void {
  messages.value = [
    welcomeMessage(),
    { id: nextId('user'), role: 'user', content: item.question },
    {
      id: nextId('assistant'),
      role: 'assistant',
      content: item.answer,
      citations: item.citations,
      notice: item.notice,
      mode: item.mode,
      question: item.question,
    },
  ]
  void scrollToBottom()
}

function shuffleRecommendations(): void {
  recommendationOffset.value = (recommendationOffset.value + 6) % RECOMMENDATIONS.length
}

function survey(): void {
  ElMessage.info('服务评价功能尚未开放，感谢您的关注。')
}

onMounted(() => {
  messages.value = [welcomeMessage()]
  history.value = loadHistory()
})
</script>

<template>
  <div class="ai-page">
    <aside class="ai-sidebar left-panel">
      <div class="brand-card">
        <div class="brand-icon">AI</div>
        <div>
          <strong>校园事务智能问答</strong>
          <p>简易检索版 · 仅依据公开答复</p>
        </div>
      </div>

      <div class="category-list">
        <button
          v-for="item in CATEGORIES"
          :key="item.label"
          type="button"
          class="category-item"
          @click="askCategory(item.label)"
        >
          <span class="category-icon">{{ item.icon }}</span>
          <span class="category-text">
            <strong>{{ item.label }}</strong>
            <small>{{ item.desc }}</small>
          </span>
        </button>
      </div>

      <div class="left-footer">
        <el-button plain round class="survey-button" @click="survey">服务评价</el-button>
      </div>
    </aside>

    <section class="chat-panel">
      <header class="chat-header">
        <div>
          <h2>智能问答</h2>
          <p class="muted">仅依据平台已办结且公开的咨询答复回答；未接入大模型</p>
        </div>
        <el-button text @click="clearChat">清空对话</el-button>
      </header>

      <div ref="messagesRef" class="chat-messages">
        <div
          v-for="message in messages"
          :key="message.id"
          class="message-row"
          :class="message.role"
        >
          <div v-if="message.role === 'assistant'" class="avatar assistant-avatar">AI</div>
          <div class="message-body">
            <div class="bubble" :class="[message.role, { error: message.mode === 'error' }]">
              <div v-if="message.role === 'assistant'" class="bubble-title">
                智能问答助手 · 简易版
              </div>
              <div class="bubble-text">{{ message.content }}</div>

              <div v-if="message.citations?.length" class="citations">
                <div
                  v-for="citation in message.citations"
                  :key="citation.consultation_id"
                  class="citation"
                  @click="openPublic(citation.consultation_id)"
                >
                  <span>
                    来源：咨询 #{{ citation.consultation_id }} · {{ citation.unit_name ?? '受理单位' }} ·
                    {{ citation.closed_at?.slice(0, 10) || '日期未知' }}
                  </span>
                  <span class="citation-link">查看公开详情 →</span>
                </div>
              </div>

              <div v-if="message.suggestions?.length" class="suggestions">
                <button
                  v-for="suggestion in message.suggestions"
                  :key="suggestion"
                  type="button"
                  class="suggestion-chip"
                  @click="sendQuestion(suggestion)"
                >
                  {{ suggestion }}
                </button>
              </div>

              <div v-if="message.question" class="bubble-actions">
                <el-button link type="primary" size="small" @click="transferToHuman(message.question)">
                  转人工提问
                </el-button>
              </div>
            </div>
            <div v-if="message.role === 'assistant' && message.notice" class="message-notice">
              {{ message.notice }}
            </div>
          </div>
          <div v-if="message.role === 'user'" class="avatar user-avatar">学</div>
        </div>
        <div v-if="sending" class="message-row assistant">
          <div class="avatar assistant-avatar">AI</div>
          <div class="message-body">
            <div class="bubble assistant thinking">正在检索平台公开答复…</div>
          </div>
        </div>
      </div>

      <footer class="chat-input-area">
        <el-input
          v-model="input"
          type="textarea"
          :rows="2"
          resize="none"
          :maxlength="MAX_QUESTION_LENGTH"
          show-word-limit
          placeholder="请描述您想咨询的问题，例如：宿舍空调不制冷怎么报修"
          @keydown.ctrl.enter="sendQuestion()"
        />
        <div class="input-actions">
          <span class="muted">Ctrl + Enter 发送</span>
          <div class="input-buttons">
            <el-button :disabled="sending" @click="clearChat">清空</el-button>
            <el-button type="primary" :loading="sending" :disabled="!input.trim()" @click="sendQuestion()">
              发送
            </el-button>
          </div>
        </div>
      </footer>
    </section>

    <aside class="ai-sidebar right-panel">
      <section class="side-section">
        <h3>热门服务</h3>
        <ul class="hot-services">
          <li v-for="service in HOT_SERVICES" :key="service.name">
            <button type="button" class="link-item" @click="router.push({ name: service.name })">
              {{ service.label }}
            </button>
          </li>
        </ul>
      </section>

      <section class="side-section">
        <h3>
          智能推荐
          <button type="button" class="refresh-button" @click="shuffleRecommendations">换一换</button>
        </h3>
        <div class="recommend-tags">
          <button
            v-for="item in visibleRecommendations"
            :key="item"
            type="button"
            class="recommend-tag"
            @click="sendQuestion(item)"
          >
            {{ item }}
          </button>
        </div>
      </section>

      <section class="side-section history-section">
        <h3>
          历史记录
          <button type="button" class="refresh-button" @click="clearHistory">清空</button>
        </h3>
        <div v-if="history.length === 0" class="muted">暂无历史记录</div>
        <div v-else class="history-list">
          <button
            v-for="item in history"
            :key="item.id"
            type="button"
            class="history-item"
            @click="loadHistoryItem(item)"
          >
            <span class="history-question">{{ item.question }}</span>
            <small>{{ item.created_at.slice(0, 10) }}</small>
          </button>
        </div>
      </section>
    </aside>
  </div>
</template>

<style scoped>
.ai-page {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr) 240px;
  gap: 14px;
  height: calc(100vh - 104px);
  min-height: 560px;
}

.ai-sidebar,
.chat-panel {
  background: #fff;
  border: 1px solid #e4e7ed;
  border-radius: 8px;
  overflow: hidden;
}

.ai-sidebar {
  display: flex;
  flex-direction: column;
  padding: 14px;
}

.brand-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px;
  border-radius: 8px;
  background: #f0f7ff;
  margin-bottom: 12px;
}

.brand-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  flex-shrink: 0;
  border-radius: 50%;
  background: #1677ff;
  color: #fff;
  font-weight: 700;
  font-size: 13px;
}

.brand-card strong {
  display: block;
  color: #1f2d3d;
  font-size: 13px;
}

.brand-card p {
  margin: 4px 0 0;
  color: #909399;
  font-size: 11px;
  line-height: 1.4;
}

.category-list {
  flex: 1;
  overflow-y: auto;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.category-item {
  display: flex;
  align-items: center;
  gap: 10px;
  width: 100%;
  padding: 8px;
  border: 1px solid transparent;
  border-radius: 8px;
  background: transparent;
  text-align: left;
  cursor: pointer;
  color: #303133;
}

.category-item:hover {
  background: #f5f9ff;
  border-color: #d9ecff;
}

.category-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 30px;
  height: 30px;
  border-radius: 50%;
  background: #eef5ff;
  font-size: 15px;
  flex-shrink: 0;
}

.category-text {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.category-text strong {
  font-size: 13px;
  font-weight: 600;
}

.category-text small {
  color: #909399;
  font-size: 11px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.left-footer {
  padding-top: 10px;
}

.survey-button {
  width: 100%;
}

.chat-panel {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.chat-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 12px 18px;
  border-bottom: 1px solid #ebeef5;
}

.chat-header h2 {
  margin: 0;
  font-size: 18px;
}

.chat-header p {
  margin: 4px 0 0;
}

.chat-messages {
  flex: 1;
  overflow-y: auto;
  padding: 18px;
  background: #f7f9fc;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.message-row {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}

.message-row.user {
  justify-content: flex-end;
}

.avatar {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 50%;
  flex-shrink: 0;
  font-size: 12px;
  font-weight: 700;
}

.assistant-avatar {
  background: #e6f2ff;
  color: #1677ff;
  border: 1px solid #b3d8ff;
}

.user-avatar {
  background: #1677ff;
  color: #fff;
}

.message-body {
  max-width: 78%;
  min-width: 0;
}

.message-row.user .message-body {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}

.bubble {
  padding: 10px 14px;
  border-radius: 10px;
  line-height: 1.65;
  font-size: 14px;
  word-break: break-word;
}

.bubble.assistant {
  background: #fff;
  border: 1px solid #e4e7ed;
  color: #303133;
}

.bubble.user {
  background: #1677ff;
  color: #fff;
  border-top-right-radius: 2px;
}

.bubble.error {
  border-color: #fbc4c4;
  background: #fef0f0;
}

.bubble.thinking {
  color: #909399;
}

.bubble-title {
  font-size: 12px;
  color: #1677ff;
  margin-bottom: 6px;
  font-weight: 600;
}

.bubble-text {
  white-space: pre-wrap;
}

.bubble-actions {
  margin-top: 8px;
  padding-top: 6px;
  border-top: 1px dashed #ebeef5;
}

.citations {
  margin-top: 10px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.citation {
  display: flex;
  justify-content: space-between;
  gap: 8px;
  padding: 6px 8px;
  border-radius: 6px;
  background: #f0f7ff;
  color: #606266;
  font-size: 12px;
  cursor: pointer;
}

.citation:hover {
  background: #e6f2ff;
}

.citation-link {
  color: #1677ff;
  white-space: nowrap;
}

.suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 10px;
}

.suggestion-chip {
  padding: 5px 12px;
  border: 1px solid #b3d8ff;
  border-radius: 16px;
  background: #f0f7ff;
  color: #1677ff;
  font-size: 12px;
  cursor: pointer;
}

.suggestion-chip:hover {
  background: #d9ecff;
}

.message-notice {
  margin-top: 4px;
  color: #909399;
  font-size: 11px;
}

.chat-input-area {
  padding: 12px 16px;
  border-top: 1px solid #ebeef5;
  background: #fff;
}

.input-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 8px;
}

.input-buttons {
  display: flex;
  gap: 8px;
}

.side-section {
  margin-bottom: 18px;
}

.side-section:last-child {
  margin-bottom: 0;
}

.side-section h3 {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin: 0 0 10px;
  font-size: 14px;
  color: #303133;
  padding-left: 8px;
  border-left: 3px solid #1677ff;
}

.refresh-button {
  border: none;
  background: transparent;
  color: #909399;
  font-size: 12px;
  cursor: pointer;
}

.refresh-button:hover {
  color: #1677ff;
}

.hot-services {
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.link-item {
  border: none;
  background: transparent;
  color: #606266;
  font-size: 13px;
  padding: 0;
  cursor: pointer;
}

.link-item:hover {
  color: #1677ff;
}

.recommend-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.recommend-tag {
  padding: 6px 8px;
  border: 1px solid #e4e7ed;
  border-radius: 6px;
  background: #fafafa;
  color: #606266;
  font-size: 12px;
  cursor: pointer;
  text-align: left;
}

.recommend-tag:hover {
  border-color: #b3d8ff;
  color: #1677ff;
  background: #f0f7ff;
}

.history-section {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
}

.history-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  overflow-y: auto;
}

.history-item {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
  padding: 8px;
  border: 1px solid #ebeef5;
  border-radius: 6px;
  background: #fff;
  cursor: pointer;
  text-align: left;
}

.history-item:hover {
  border-color: #b3d8ff;
  background: #f5f9ff;
}

.history-question {
  color: #303133;
  font-size: 12px;
  line-height: 1.4;
  word-break: break-word;
}

.history-item small {
  color: #909399;
  font-size: 11px;
}

@media (max-width: 1080px) {
  .ai-page {
    grid-template-columns: 1fr;
    height: auto;
  }

  .ai-sidebar {
    display: none;
  }

  .chat-panel {
    min-height: 650px;
  }
}
</style>
