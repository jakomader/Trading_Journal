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
  { id: 'vscode', name: 'VS Code', dark: true, swatch: ['#1e1e1e', '#252526', '#007acc', '#d4d4d4'] },
  { id: 'terminal', name: 'Terminal', dark: true, swatch: ['#191a1b', '#202122', '#79a617', '#e7eae0'] },
  { id: 'bybit', name: 'Bybit', dark: true, swatch: ['#101014', '#17181e', '#f7a600', '#ffffff'] },
  { id: 'hyper', name: 'Hyper', dark: true, swatch: ['#050505', '#0c0c0c', '#f3c3a0', '#6be3b4'] },
]

export const themeById = (id: string) => THEMES.find((t) => t.id === id) ?? THEMES[0]
