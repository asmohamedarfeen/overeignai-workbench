import { Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "../layouts/AppLayout";
import { RagPage } from "../pages/RagPage";
import { SovereigntyPage } from "../pages/SovereigntyPage";
import { ToolsPage } from "../pages/ToolsPage";
import { WorkbenchPage } from "../pages/WorkbenchPage";

/** Top-level client router wrapping AppLayout and all four workbench pages. */
export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<WorkbenchPage />} />
        <Route path="/rag" element={<RagPage />} />
        <Route path="/tools" element={<ToolsPage />} />
        <Route path="/sovereignty" element={<SovereigntyPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default AppRoutes;
