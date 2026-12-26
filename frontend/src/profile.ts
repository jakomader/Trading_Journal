import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from './api'

export type HeroId = 'fox' | 'bear' | 'bull' | 'owl'
export type HeroColor = 'red' | 'ochre' | 'blue' | 'sky' | 'brown'
export type ItemId = 'cap' | 'backpack' | 'glasses' | 'hat' | 'headphones' | 'scarf'
export type Sections = 'both' | 'money' | 'trade'

export interface Profile {
  name: string
  hero: HeroId
  color: HeroColor
  item: ItemId | null
  sections: Sections
  tour_done: boolean
  steps_hidden: boolean
  /** Профиль уже сохраняли - знакомство пройдено */
  created: boolean
  items: { id: ItemId; name: string; how: string; done: number; total: number; open: boolean }[]
  steps: { id: string; title: string; to: string; done: boolean }[]
}

export type ProfileEdit = Partial<
  Pick<Profile, 'name' | 'hero' | 'color' | 'item' | 'sections' | 'tour_done' | 'steps_hidden'>
>

export const HEROES: { id: HeroId; name: string }[] = [
  { id: 'fox', name: 'Лиса' },
  { id: 'bear', name: 'Медведь' },
  { id: 'bull', name: 'Бык' },
  { id: 'owl', name: 'Сова' },
]

export const HERO_COLORS: { id: HeroColor; name: string; value: string }[] = [
  { id: 'red', name: 'Красный', value: '#d8432b' },
  { id: 'ochre', name: 'Охра', value: '#e0a21a' },
  { id: 'blue', name: 'Синий', value: '#3f5bd0' },
  { id: 'sky', name: 'Голубой', value: '#7fa9c9' },
  { id: 'brown', name: 'Коричневый', value: '#96573c' },
]

export function useProfile() {
  return useQuery({
    queryKey: ['profile'],
    queryFn: () => api.get<Profile>('/api/profile'),
    refetchOnMount: (query) => Date.now() - query.state.dataUpdatedAt > 2000,
  })
}

export function useSaveProfile() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (data: ProfileEdit) => api.put<Profile>('/api/profile', data),
    // выбор виден сразу, при ошибке возвращается прежний
    onMutate: async (data) => {
      await queryClient.cancelQueries({ queryKey: ['profile'] })
      const before = queryClient.getQueryData<Profile>(['profile'])
      if (before?.created) queryClient.setQueryData(['profile'], { ...before, ...data })
      return before
    },
    onError: (_err, _data, before) => queryClient.setQueryData(['profile'], before),
    onSuccess: (data) => queryClient.setQueryData(['profile'], data),
  })
}

/** События, на которые отзываются каркас и персонаж: они живут в разных местах страницы. */
export const EVENTS = {
  cheer: 'journal:cheer',
  tour: 'journal:tour',
  addOperation: 'journal:add-operation',
} as const

export const emit = (name: string) => window.dispatchEvent(new Event(name))
