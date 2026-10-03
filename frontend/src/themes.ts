/** Цветовые темы. Токены каждой темы — в index.css (`:root[data-theme='…']`). */
export interface ThemeDef {
  id: string
  name: string
  dark: boolean
  /** Образцы для выбора: фон, поверхность, акцент, текст */
  swatch: [string, string, string, string]
}

export const THEMES: ThemeDef[] = [
  { id: 'dark', name: 'Тёмная', dark: true, swatch: ['#000000', '#121317', '#3987e5', '#f3f4f6'] },
  { id: 'light', name: 'Светлая', dark: false, swatch: ['#f4f5f7', '#ffffff', '#2a78d6', '#0b0b0b'] },
  { id: 'gruvbox-dark', name: 'Gruvbox Dark', dark: true, swatch: ['#282828', '#32302f', '#d79921', '#ebdbb2'] },
]

export const themeById = (id: string) => THEMES.find((t) => t.id === id) ?? THEMES[0]
