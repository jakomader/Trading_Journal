import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useCallback } from 'react'
import { api } from './api'
import type { FinCategory, FinMeta, Holding, Wallet } from './finTypes'

export const useWallets = () =>
  useQuery({ queryKey: ['fin', 'wallets'], queryFn: () => api.get<Wallet[]>('/api/fin/wallets') })
export const useCategories = () =>
  useQuery({
    queryKey: ['fin', 'categories'],
    queryFn: () => api.get<FinCategory[]>('/api/fin/categories'),
  })
export const useFinMeta = () =>
  useQuery({
    queryKey: ['fin', 'meta'],
    queryFn: () => api.get<FinMeta>('/api/fin/meta'),
    staleTime: 300_000,
  })
export const useHoldings = () =>
  useQuery({
    queryKey: ['fin', 'holdings'],
    queryFn: () => api.get<Holding[]>('/api/fin/holdings'),
  })

/** После изменений в финансах обновляем и финансы, и счета (переводы меняют движения средств). */
export function useRefreshFin() {
  const queryClient = useQueryClient()
  return useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ['fin'] })
    queryClient.invalidateQueries({ queryKey: ['profile'] })
    queryClient.invalidateQueries({ queryKey: ['accounts'] })
    queryClient.invalidateQueries({ queryKey: ['portfolio'] })
    queryClient.invalidateQueries({ queryKey: ['cashflows'] })
    queryClient.invalidateQueries({ queryKey: ['summary'] })
  }, [queryClient])
}

export const WALLET_KIND_RU = {
  card: 'Карта',
  cash: 'Наличные',
  bank: 'Банковский счёт',
  broker: 'Брокерский счёт',
  crypto: 'Криптокошелёк',
  other: 'Другое',
} as const
export const OP_KIND_RU = {
  income: 'Доход',
  expense: 'Расход',
  transfer: 'Перевод',
  invest: 'Инвестиция',
} as const
export const HOLDING_KIND_RU = {
  stock: 'Акция',
  bond: 'Облигация',
  fund: 'Фонд',
  crypto: 'Крипта',
  deposit: 'Вклад',
  other: 'Другое',
} as const
export const UNIT_RU = { day: 'дн.', week: 'нед.', month: 'мес.', year: 'г.' } as const
export const PERIOD_RU = {
  week: 'Неделя',
  month: 'Месяц',
  quarter: 'Квартал',
  year: 'Год',
} as const

export const parseNum = (s: string) => Number(String(s).replace(/\s/g, '').replace(',', '.'))
