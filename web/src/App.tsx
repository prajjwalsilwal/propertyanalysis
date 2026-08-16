import { NavLink, Route, Routes } from "react-router-dom";
import AnalysisPage from "./pages/AnalysisPage";
import DealUnderwrite from "./pages/DealUnderwrite";
import DealsList from "./pages/DealsList";
import MarketReport from "./pages/MarketReport";

export default function App() {
  return (
    <div className="min-h-screen bg-zinc-50 text-zinc-900">
      <nav className="flex gap-4 border-b border-zinc-200 bg-white px-4 py-3 text-sm print:hidden">
        <NavLink to="/" className="font-semibold">
          Analyze
        </NavLink>
        <NavLink to="/saved">Saved</NavLink>
        <NavLink to="/markets/sulphur_la">Sulphur market</NavLink>
      </nav>
      <Routes>
        <Route path="/" element={<AnalysisPage />} />
        <Route path="/analyses/:id" element={<AnalysisPage />} />
        <Route path="/analyses/:a/diff/:b" element={<AnalysisPage />} />
        <Route path="/saved" element={<DealsList />} />
        <Route path="/deals/:id" element={<DealUnderwrite />} />
        <Route path="/markets/:id" element={<MarketReport />} />
      </Routes>
    </div>
  );
}
