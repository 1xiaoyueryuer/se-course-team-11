import { http } from '@/api/client'

export type Status = 'pending' | 'processing' | 'supervising' | 'closed' | 'cancelled'

export interface Group {
  id: number
  name: string
  count: number
}

interface Ratings {
  count: number
  distribution: number[]
}

export interface Report {
  from: string
  to: string
  no_data: boolean
  total: number
  statuses: Record<Status, number>
  closed: number
  on_time: number
  missing_deadline: number
  on_time_rate: number | null
  average_hours: number | null
  ratings: Ratings & { average: number | null; satisfaction_rate: number | null }
  follow_ups: Ratings
  by_unit: Group[]
  by_topic: Group[]
  trend: {
    interval: 'day' | 'month' | 'year'
    items: { period: string; count: number }[]
  }
  supervision: {
    status: 'not_ready' | 'ready'
    overdue_count: number | null
    supervision_count: number | null
  }
}

export async function getReport(from: string, to: string): Promise<Report> {
  const { data } = await http.get<Report>('/api/v1/analytics/report', { params: { from, to } })
  return data
}
