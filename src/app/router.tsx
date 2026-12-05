import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'

function Placeholder({ name }: { name: string }) {
  return <div className="p-6 text-sm text-[#94a3b8]">Placeholder: {name}</div>
}

export function AppRouter() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Navigate to="/dashboard" replace />} />
        <Route path="/login" element={<Placeholder name="Login" />} />
        <Route path="/dashboard" element={<Placeholder name="Dashboard" />} />
        <Route path="/projects" element={<Placeholder name="Projects" />} />
        <Route path="/projects/new" element={<Placeholder name="Register Project Wizard" />} />
        <Route path="/scans/:scanId" element={<Placeholder name="Live Scan Monitoring" />} />
        <Route path="/findings" element={<Placeholder name="Findings" />} />
        <Route path="/findings/:findingId" element={<Placeholder name="Finding Detail" />} />
        <Route path="/reports" element={<Placeholder name="Reports" />} />
        <Route path="/retesting" element={<Placeholder name="Retest & Verification" />} />
        <Route path="/ai-settings" element={<Placeholder name="AI Provider Settings" />} />
        <Route path="/audit-logs" element={<Placeholder name="Audit Logs" />} />
        <Route path="/403" element={<Placeholder name="403 Forbidden" />} />
        <Route path="*" element={<Placeholder name="404 Not Found" />} />
      </Routes>
    </BrowserRouter>
  )
}

