/** Цветовые темы. Токены каждой темы - в index.css (`:root[data-theme='…']`). */
export interface ThemeDef {
  id: string
  name: string
  dark: boolean
  /** Образцы для выбора: фон, поверхность, акцент, текст */
  swatch: [string, string, string, string]
}

export const THEMES: ThemeDef[] = [
  { id: 'light', name: 'День', dark: false, swatch: ['#dfe9df', '#17573a', '#f0b429', '#2340b8'] },
  {
    id: 'dark',
    name: 'Ночь',
    dark: true,
    swatch: ['#101a1d', '#22352f', '#f0b429', '#9bb0fa'],
  },
  {
    id: 'gruvbox-dark',
    name: 'Gruvbox Dark',
    dark: true,
    swatch: ['#282828', '#32302f', '#d79921', '#ebdbb2'],
  },
  {
    id: 'vscode',
    name: 'VS Code',
    dark: true,
    swatch: ['#1e1e1e', '#252526', '#007acc', '#d4d4d4'],
  },
  {
    id: 'terminal',
    name: 'Terminal',
    dark: true,
    swatch: ['#191a1b', '#202122', '#79a617', '#e7eae0'],
  },
  { id: 'bybit', name: 'Bybit', dark: true, swatch: ['#101014', '#17181e', '#f7a600', '#ffffff'] },
]

export const themeById = (id: string) => THEMES.find((t) => t.id === id) ?? THEMES[0]
