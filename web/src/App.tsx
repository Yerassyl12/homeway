import { useState } from 'react'
import { NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { prettyPhone } from './lib/phone'
import { t } from './strings'
import { ArchivePage } from './features/archive/ArchivePage'
import { AuditPage } from './features/audit/AuditPage'
import { useAuth } from './features/auth/useAuth'
import { ChangePasswordPage } from './features/auth/ChangePasswordPage'
import { LoginPage } from './features/auth/LoginPage'
import { DriversPage } from './features/drivers/DriversPage'
import { EmployeesPage } from './features/employees/EmployeesPage'
import { RoadMapPage } from './features/roadmap/RoadMapPage'
import { LateAnswersNotifier } from './features/shift/LateAnswersNotifier'
import { StaffPage } from './features/staff/StaffPage'
import { ShiftPage } from './features/shift/ShiftPage'
import { StopNotifier } from './features/trips/StopNotifier'
import { UsersPage } from './features/users/UsersPage'
import { VenuesPage } from './features/venues/VenuesPage'

function WrongPlatform() {
  const { logout } = useAuth()
  return (
    <div className="auth-screen">
      <div className="card auth-card">
        <h1>{t.wrongPlatform.title}</h1>
        <p className="hint">{t.wrongPlatform.text}</p>
        <button type="button" className="btn" onClick={() => void logout()}>
          {t.nav.logout}
        </button>
      </div>
    </div>
  )
}

function Layout() {
  const { user, logout } = useAuth()
  const [late, setLate] = useState(0)
  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-name">{t.appName}</span>
          <span className="brand-sub">{t.appSubtitle}</span>
        </div>
        <nav>
          <NavLink to="/shift">
            {t.nav.shift}
            {late > 0 && <span className="badge badge-warn nav-badge">{t.shift.lateBadge(late)}</span>}
          </NavLink>
          <NavLink to="/venues">{t.nav.venues}</NavLink>
          <NavLink to="/employees">{t.nav.employees}</NavLink>
          <NavLink to="/drivers">{t.nav.drivers}</NavLink>
          <NavLink to="/roadmap">{t.nav.roadmap}</NavLink>
          <NavLink to="/users">{t.nav.users}</NavLink>
          <NavLink to="/archive">{t.nav.archive}</NavLink>
          <NavLink to="/audit">{t.nav.audit}</NavLink>
        </nav>
        <div className="sidebar-user">
          <div>{user?.full_name}</div>
          <div className="muted small">{user && prettyPhone(user.phone)}</div>
          <button type="button" className="btn btn-small" onClick={() => void logout()}>
            {t.nav.logout}
          </button>
        </div>
      </aside>
      <LateAnswersNotifier onCount={setLate} />
      <main className="content">
        <StopNotifier />
        <Routes>
          <Route path="/shift" element={<ShiftPage />} />
          <Route path="/venues" element={<VenuesPage />} />
          <Route path="/employees" element={<EmployeesPage />} />
          <Route path="/drivers" element={<DriversPage />} />
          <Route path="/roadmap" element={<RoadMapPage />} />
          <Route path="/users" element={<UsersPage />} />
          <Route path="/archive" element={<ArchivePage />} />
          <Route path="/audit" element={<AuditPage />} />
          <Route path="*" element={<Navigate to="/shift" replace />} />
        </Routes>
      </main>
    </div>
  )
}

export function App() {
  const { status, user } = useAuth()
  const { pathname } = useLocation()
  // Ссылка персоналу открывается без входа.
  const staff = /^\/t\/([\w-]+)$/.exec(pathname)
  if (staff) return <StaffPage token={staff[1]} />

  if (status === 'loading') return <div className="auth-screen muted">{t.common.loading}</div>
  if (status === 'anonymous' || !user) return <LoginPage />
  if (user.role !== 'company_admin') return <WrongPlatform />
  if (user.must_change_password) return <ChangePasswordPage />
  return <Layout />
}
