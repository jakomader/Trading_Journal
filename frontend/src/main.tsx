import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import Layout from './components/Layout'
import './index.css'
import './friendly.css'
import Charts from './pages/Charts'
import Dashboard from './pages/Dashboard'
import Goals from './pages/Goals'
import ImportExport from './pages/ImportExport'
import Limits from './pages/Limits'
import NoteEditor from './pages/NoteEditor'
import Notes from './pages/Notes'
import Portfolio from './pages/Portfolio'
import Reports, { ReportPage } from './pages/Reports'
import Cards, { CardPage } from './pages/Cards'
import ProfilePage from './pages/Profile'
import SearchAll from './pages/SearchAll'
import SettingsPage from './pages/Settings'
import Stats from './pages/Stats'
import TradeForm from './pages/TradeForm'
import Trades from './pages/Trades'
import Budgets from './pages/fin/Budgets'
import Capital from './pages/fin/Capital'
import FinSettings from './pages/fin/FinSettings'
import Investments from './pages/fin/Investments'
import Operations from './pages/fin/Operations'
import Periods from './pages/fin/Periods'
import ThreeFloors from './components/fin/ThreeFloors'
import Wishes from './pages/fin/Wishes'
import Growth from './pages/fin/Growth'
import Backtests from './pages/Backtests'
import BacktestPage from './pages/BacktestPage'
import Planner from './pages/Planner'
import RecurringPage from './pages/fin/Recurring'
import Wallets from './pages/fin/Wallets'
import { AppProvider, ToastProvider } from './store'

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      refetchOnWindowFocus: false,
      retry: 1,
      placeholderData: (prev: unknown) => prev,
    },
  },
})

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <AppProvider>
        <ToastProvider>
          <BrowserRouter>
            <Routes>
              <Route element={<Layout />}>
                <Route index element={<Capital />} />
                <Route path="fin/operations" element={<Operations />} />
                <Route path="fin/wallets" element={<Wallets />} />
                <Route path="fin/budgets" element={<Budgets />} />
                <Route path="fin/recurring" element={<RecurringPage />} />
                <Route path="fin/investments" element={<Investments />} />
                <Route path="fin/periods" element={<Periods />} />
                <Route path="fin/floors" element={<ThreeFloors />} />
                <Route path="fin/wishes" element={<Wishes />} />
                <Route path="fin/growth" element={<Growth />} />
                <Route path="fin/settings" element={<FinSettings />} />
                <Route path="trading" element={<Dashboard />} />
                <Route path="trades" element={<Trades />} />
                <Route path="trades/new" element={<TradeForm />} />
                <Route path="trades/:id" element={<TradeForm />} />
                <Route path="stats" element={<Stats />} />
                <Route path="charts" element={<Charts />} />
                <Route path="limits" element={<Limits />} />
                <Route path="goals" element={<Goals />} />
                <Route path="notes" element={<Notes />} />
                <Route path="planner" element={<Planner />} />
                <Route path="backtests" element={<Backtests />} />
                <Route path="backtests/:id" element={<BacktestPage />} />
                <Route path="notes/new" element={<NoteEditor />} />
                <Route path="notes/:id" element={<NoteEditor />} />
                <Route path="portfolio" element={<Portfolio />} />
                <Route path="reports" element={<Reports />} />
                <Route path="reports/:kind/:start" element={<ReportPage />} />
                <Route path="cards" element={<Cards />} />
                <Route path="cards/:kind/:start" element={<CardPage />} />
                <Route path="search" element={<SearchAll />} />
                <Route path="profile" element={<ProfilePage />} />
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
