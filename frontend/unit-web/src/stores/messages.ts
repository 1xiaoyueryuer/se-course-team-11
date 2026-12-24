import { ref } from 'vue'
import { defineStore } from 'pinia'

import { fetchUnreadCount } from '@/api/messages'

export const useMessageStore = defineStore('messages', () => {
  const unread = ref(0)
  const loadError = ref(false)

  async function refreshUnread(): Promise<void> {
    try {
      unread.value = await fetchUnreadCount()
      loadError.value = false
    } catch {
      // 徽标读取失败时保留旧值并标记失败，不把“读取失败”显示成 0 条未读。
      loadError.value = true
    }
  }

  function reset(): void {
    unread.value = 0
    loadError.value = false
  }

  return { unread, loadError, refreshUnread, reset }
})
