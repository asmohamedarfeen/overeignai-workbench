import { Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "../layouts/AppLayout";
import { RagPage } from "../pages/RagPage";
import { SandboxPage } from "../pages/SandboxPage";
import { SovereigntyPage } from "../pages/SovereigntyPage";
import { WorkbenchPage } from "../pages/WorkbenchPage";

/** Top-level client router wrapping AppLayout and all workspace pages. */
export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<WorkbenchPage />} />
        <Route path="/rag" element={<RagPage />} />
        <Route path="/sandbox" element={<SandboxPage />} />
        <Route path="/tools" element={<Navigate to="/sandbox" replace />} />
        <Route path="/sovereignty" element={<SovereigntyPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default AppRoutes;
