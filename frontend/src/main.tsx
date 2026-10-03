import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import './index.css'
import Charts from './pages/Charts'
import Dashboard from './pages/Dashboard'
import Goals from './pages/Goals'
import ImportExport from './pages/ImportExport'
import Limits from './pages/Limits'
import NoteEditor from './pages/NoteEditor'
import Notes from './pages/Notes'
import Portfolio from './pages/Portfolio'
import SettingsPage from './pages/Settings'
import Stats from './pages/Stats'
import TradeForm from './pages/TradeForm'
import Trades from './pages/Trades'
import { AppProvider, ToastProvider } from './store'

const qc = new QueryClient({
  defaultOptions: { queries: { staleTime: 15_000, refetchOnWindowFocus: false, retry: 1, placeholderData: (prev: unknown) => prev } },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <AppProvider>
        <ToastProvider>
          <BrowserRouter>
            <Routes>
              <Route element={<Layout />}>
                <Route index element={<Dashboard />} />
                <Route path="trades" element={<Trades />} />
                <Route path="trades/new" element={<TradeForm />} />
                <Route path="trades/:id" element={<TradeForm />} />
                <Route path="stats" element={<Stats />} />
                <Route path="charts" element={<Charts />} />
                <Route path="limits" element={<Limits />} />
                <Route path="goals" element={<Goals />} />
                <Route path="notes" element={<Notes />} />
                <Route path="notes/new" element={<NoteEditor />} />
                <Route path="notes/:id" element={<NoteEditor />} />
                <Route path="portfolio" element={<Portfolio />} />
                <Route path="import" element={<ImportExport />} />
                <Route path="settings" element={<SettingsPage />} />
              </Route>
            </Routes>
          </BrowserRouter>
        </ToastProvider>
      </AppProvider>
    </QueryClientProvider>
  </StrictMode>,
)
