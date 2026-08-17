import { useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";
import AnalysisPage from "./pages/AnalysisPage";
import DealUnderwrite from "./pages/DealUnderwrite";
import DealsList from "./pages/DealsList";
import MarketReport from "./pages/MarketReport";

function useDarkMode() {
  const [dark, setDark] = useState(() => {
    if (typeof window === "undefined") return false;
    return window.localStorage.getItem("theme") === "dark" || document.documentElement.classList.contains("dark");
  });
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    window.localStorage.setItem("theme", dark ? "dark" : "light");
  }, [dark]);
  return { dark, setDark };
}

export default function App() {
  const { dark, setDark } = useDarkMode();
  return (
    <div className="min-h-screen bg-surface-page text-zinc-900 dark:bg-zinc-950 dark:text-zinc-50">
      <nav className="flex items-center gap-4 border-b border-surface-border bg-surface-card px-4 py-3 text-sm print:hidden dark:border-zinc-800 dark:bg-zinc-900" aria-label="Primary">
        <NavLink to="/" className="font-semibold">
          Analyze
        </NavLink>
        <NavLink to="/saved">Saved</NavLink>
        <NavLink to="/markets/sulphur_la">Sulphur market</NavLink>
        <button
          type="button"
          className="ml-auto rounded border border-zinc-300 px-2 py-1 text-xs dark:border-zinc-600"
          onClick={() => setDark(!dark)}
          aria-pressed={dark}
        >
          {dark ? "Light" : "Dark"}
        </button>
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
