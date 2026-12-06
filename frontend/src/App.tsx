// Routage de l'application.

import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { ComponentPage } from "./pages/ComponentPage";
import { OverviewPage } from "./pages/OverviewPage";
import { RunDetailPage } from "./pages/RunDetailPage";
import { RunsPage } from "./pages/RunsPage";
import { SetsPage } from "./pages/SetsPage";

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<OverviewPage />} />
        <Route path="sets" element={<SetsPage />} />
        <Route path="components/:componentName" element={<ComponentPage />} />
        <Route path="runs" element={<RunsPage />} />
        <Route path="runs/:runId" element={<RunDetailPage />} />
        <Route path="*" element={<OverviewPage />} />
      </Route>
    </Routes>
  );
}
