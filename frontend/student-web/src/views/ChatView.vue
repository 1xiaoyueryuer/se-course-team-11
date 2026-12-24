<script setup lang="ts">
/**
 * 智能问答主界面：简洁对话式交互。
 * - 问题发送后显示检索结果（有依据/无依据）或模型回答。
 * - 无依据时提示原因并显示转人工按钮。
 * - 每次回答展示来源卡片。
 */

import { nextTick, onMounted, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import * as aiApi from '@/api/ai'
import { toApiError } from '@/api/client'
import type { ChatMessage, Conversation, Citation } from '@/types/api'

const router = useRouter()

// 状态
const question = ref('')
const sending = ref(false)
const messages = ref<ChatMessage[]>([])
const conversations = ref<Conversation[]>([])
const currentConvId = ref<number | null>(null)
const showHistory = ref(false)
const msgContainer = ref<HTMLElement | null>(null)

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
  await scrollBottom()

  try {
    const resp = await aiApi.chat(q, currentConvId.value ?? undefined)
    currentConvId.value = resp.conversation_id
    messages.value.push(resp.message)
    loadConversations() // 更新侧边栏
  } catch (e) {
    const err = toApiError(e)
    messages.value.push({
      id: 0, conversation_id: 0, role: 'assistant',
      content: `抱歉，${err.message}`,
      generation_status: 'failed', has_basis: null,
      error_message: err.message, model: null, latency_ms: null,
      created_at: new Date().toISOString(), citations: [],
    })
  } finally {
    sending.value = false
    await scrollBottom()
  }
}

// 赞/踩
async function feedback(msgId: number, rating: 'up' | 'down') {
  try {
    await aiApi.sendFeedback(msgId, rating)
    ElMessage.success(rating === 'up' ? '感谢反馈' : '已记录')
  } catch (e) {
    ElMessage.error(toApiError(e).message)
  }
}

// 转人工
function transferToHuman() {
  const lastUser = messages.value.filter(m => m.role === 'user').pop()
  const text = lastUser?.content ?? ''
  router.push({ name: 'consult', query: { prefill: text } })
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
  <div style="display:flex;height:100%">
    <!-- 侧边栏 -->
    <div v-if="showHistory" style="width:260px;background:#fff;border-right:1px solid #e4e7ed;overflow-y:auto;padding:12px">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
        <strong>历史对话</strong>
        <el-button size="small" text @click="newConversation">＋新对话</el-button>
      </div>
      <div v-for="c in conversations" :key="c.id"
           style="padding:8px;cursor:pointer;border-radius:4px;margin-bottom:4px"
           :style="{ background: c.id === currentConvId ? '#ecf5ff' : 'transparent' }"
           @click="openConversation(c.id)">
        <div style="font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">{{ c.title }}</div>
        <div class="muted">{{ c.updated_at.slice(0,10) }}</div>
      </div>
    </div>

    <!-- 聊天区 -->
    <div style="flex:1;display:flex;flex-direction:column;min-width:0">
      <!-- 顶部 -->
      <div style="padding:8px 16px;background:#fff;border-bottom:1px solid #e4e7ed;display:flex;align-items:center;gap:8px">
        <el-button size="small" @click="showHistory = !showHistory">{{ showHistory ? '✕' : '☰'}}</el-button>
        <span style="font-weight:600">智能问答</span>
        <span style="flex:1"></span>
        <el-button size="small" @click="newConversation">新对话</el-button>
      </div>

      <!-- 消息列表 -->
      <div ref="msgContainer" style="flex:1;overflow-y:auto;padding:16px">
        <div v-if="messages.length === 0" style="text-align:center;padding:80px 0;color:#909399">
          <div style="font-size:48px;margin-bottom:16px">💬</div>
          <div>我是校园事务智能问答助手</div>
          <div class="muted">请输入你想了解的问题，我会根据公开答复为你查找信息</div>
        </div>

        <div v-for="msg in messages" :key="msg.id || msg.content.slice(0,20)" style="margin-bottom:16px">
          <!-- 用户消息 -->
          <div v-if="msg.role === 'user'" style="display:flex;justify-content:flex-end">
            <div style="max-width:70%;background:#409EFF;color:#fff;padding:10px 14px;border-radius:12px 12px 4px 12px;line-height:1.6">
              {{ msg.content }}
            </div>
          </div>

          <!-- AI 消息 -->
          <div v-else style="display:flex;gap:8px">
            <div style="flex-shrink:0;width:32px;height:32px;background:#ecf5ff;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:16px">🤖</div>
            <div style="max-width:75%">
              <!-- 失败 -->
              <el-alert v-if="msg.generation_status === 'failed'" :title="msg.content" type="warning" :closable="false" />

              <!-- 无依据 -->
              <div v-else-if="msg.has_basis === false" style="background:#fef0f0;padding:10px 14px;border-radius:8px;border:1px solid #fde2e2">
                <div style="white-space:pre-wrap;line-height:1.6">{{ msg.content }}</div>
                <el-button size="small" type="warning" style="margin-top:8px" @click="transferToHuman">
                  📝 转人工咨询
                </el-button>
              </div>

              <!-- 正常回答 -->
              <div v-else style="background:#f5f7fa;padding:10px 14px;border-radius:8px;line-height:1.7">
                <div style="white-space:pre-wrap">{{ msg.content }}</div>
                <div style="font-size:11px;color:#909399;margin-top:4px" v-if="msg.generation_status !== 'completed'">
                  {{ msg.generation_status === 'stopped' ? '已停止生成' : '生成中…' }}
                </div>

                <!-- 来源 -->
                <div v-if="msg.citations.length" style="margin-top:8px;padding-top:8px;border-top:1px solid #e4e7ed">
                  <div style="font-size:12px;color:#909399;margin-bottom:4px">📎 来源</div>
                  <div v-for="c in msg.citations" :key="c.rank" style="font-size:12px;margin-bottom:4px;padding:4px 8px;background:#fff;border-radius:4px">
                    <div><strong>[{{ c.rank }}]</strong> {{ c.unit_name }}
                      <span v-if="c.published_at" class="muted">· {{ c.published_at.slice(0,10) }}</span>
                    </div>
                    <div class="muted">{{ c.snippet }}</div>
                    <a v-if="c.source_url" :href="c.source_url" target="_blank" style="font-size:11px">查看原文</a>
                  </div>
                </div>

                <!-- 反馈 -->
                <div v-if="msg.generation_status === 'completed' && msg.id" style="margin-top:6px;display:flex;gap:4px">
                  <el-button size="small" text @click="feedback(msg.id, 'up')">👍</el-button>
                  <el-button size="small" text @click="feedback(msg.id, 'down')">👎</el-button>
                  <el-button size="small" text @click="transferToHuman">📝 转人工</el-button>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 输入框 -->
      <div style="padding:12px 16px;background:#fff;border-top:1px solid #e4e7ed">
        <div style="display:flex;gap:8px">
          <el-input v-model="question" placeholder="输入你想了解的问题…" :maxlength="500" show-word-limit
                    @keyup.enter="send" :disabled="sending" />
          <el-button type="primary" :loading="sending" @click="send">发送</el-button>
        </div>
      </div>
    </div>
  </div>
</template>