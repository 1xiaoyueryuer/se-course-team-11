export type MessageType = 'consultation_closed' | 'supervision_timeout' | 'privacy_decided'

export interface MessageItem {
  id: number
  type: MessageType
  title: string
  body: string
  consultation_id: number | null
  supervision_id: number | null
  created_at: string
  read_at: string | null
  is_read: boolean
}

export interface MessageReadResult {
  id: number
  read_at: string
  is_read: boolean
}
