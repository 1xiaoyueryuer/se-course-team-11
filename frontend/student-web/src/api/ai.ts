/** 智能问答接口：简易检索版，经网关访问 ai-service。 */

import { http } from '@/api/client'
import type { AiChatResponse } from '@/types/api'

export async function askAi(question: string): Promise<AiChatResponse> {
  const { data } = await http.post<AiChatResponse>('/api/v1/ai/chat', { question })
  return data
}
