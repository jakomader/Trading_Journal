/** Цветовые темы. Токены каждой темы - в index.css (`:root[data-theme='…']`). */
export interface ThemeDef {
  id: string
  name: string
  dark: boolean
  /** Образцы для выбора: фон, поверхность, акцент, текст */
  swatch: [string, string, string, string]
}

export const THEMES: ThemeDef[] = [
  { id: 'light', name: 'Лента', dark: false, swatch: ['#e0e8dc', '#17221c', '#2340b8', '#c1271a'] },
  {
    id: 'dark',
    name: 'Ночная лента',
    dark: true,
    swatch: ['#0f1c17', '#e4ecdf', '#9bb0fa', '#ff7d69'],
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
