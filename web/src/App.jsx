import { lazy, Suspense, useEffect } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import Sidebar from "./components/Sidebar.jsx";
import CodePromptHost from "./components/CodePrompt.jsx";
import { AppDataProvider, useAppData } from "./lib/appdata.jsx";
import { isMock } from "./lib/api.js";
import { rememberOrigin } from "./lib/origin.js";
import Assistant from "./pages/Assistant.jsx";
import Approvals from "./pages/Approvals.jsx";
import Claim from "./pages/Claim.jsx";
import Escalations from "./pages/Escalations.jsx";

const Claims = lazy(() => import("./pages/Claims.jsx"));
const Board = lazy(() => import("./pages/Board.jsx"));
const Batch = lazy(() => import("./pages/Batch.jsx"));
const Policy = lazy(() => import("./pages/Policy.jsx"));
const Overview = lazy(() => import("./pages/Overview.jsx"));
const Settings = lazy(() => import("./pages/Settings.jsx"));
const Landing = lazy(() => import("./pages/Landing.jsx"));

export function StatusBanners() {
  const { launcherOk } = useAppData();
  return (
    <>
      {isMock() ? (
        <div className="banner ok" role="status">
          <span className="grow">
            Demo data. Nothing here touches the launcher or TrueForge. Add <code>?mock=0</code> to the address to go back to live data.
          </span>
        </div>
      ) : null}
      {launcherOk === false ? (
        <div className="banner cut" role="alert">
          <span className="grow">
            Can't reach the launcher on 127.0.0.1:8765. Start it with <code>python -m claimaudit.server</code>
          </span>
        </div>
      ) : null}
    </>
  );
}

function Shell() {
  const { pathname, search } = useLocation();
  // the policy wording offers a link back to wherever it was opened from
  useEffect(() => rememberOrigin(pathname, search), [pathname, search]);
  if (pathname === "/welcome") {
    return (
      <Suspense fallback={null}>
        <Landing />
      </Suspense>
    );
  }
  return (
    <div className="app">
      <Sidebar />
      <Suspense fallback={<div className="page" aria-busy="true" />}>
        <Routes>
          <Route path="/" element={<Assistant />} />
          <Route path="/chat/:runId" element={<Assistant />} />
          <Route path="/session/:sessionId" element={<Assistant />} />
          <Route path="/approvals" element={<Approvals />} />
          <Route path="/approvals/:id" element={<Approvals />} />
          <Route path="/claims" element={<Claims />} />
          <Route path="/claims/:caseId" element={<Claim />} />
          <Route path="/board" element={<Board />} />
          <Route path="/batch" element={<Batch />} />
          <Route path="/escalations" element={<Escalations />} />
          <Route path="/policy" element={<Navigate to="/policy/basic" replace />} />
          <Route path="/policy/:policyId" element={<Policy />} />
          <Route path="/overview" element={<Overview />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<NotFound />} />
        </Routes>
      </Suspense>
    </div>
  );
}

function NotFound() {
  return (
    <div className="page">
      <StatusBanners />
      <main className="main">
        <div className="empty">
          <b>This page doesn't exist</b>
          <a href="/">Back to the assistant</a>
        </div>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <AppDataProvider>
      <Shell />
      <CodePromptHost />
    </AppDataProvider>
  );
}
