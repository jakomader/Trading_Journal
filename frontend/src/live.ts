import { useQuery } from '@tanstack/react-query'
import { api } from './api'
import type { LiveItem, LiveResp } from './types'

/** Цены открытых позиций: обновление раз в 40 секунд, пока вкладка активна (сервер кэширует цену на те же 40 с). */
export function useLive(enabled = true) {
  const dataQuery = useQuery({
    queryKey: ['live'],
    queryFn: () => api.get<LiveResp>('/api/market/live'),
    enabled,
    refetchInterval: (query) => (query.state.data?.ttl ?? 40) * 1000,
    refetchIntervalInBackground: false,
    staleTime: 30_000,
  })
  const byTrade = new Map<number, LiveItem>(
    (dataQuery.data?.items ?? []).map((x) => [x.trade_id, x]),
  )
  return { ...dataQuery, byTrade }
}
