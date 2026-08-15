import { NavLink, Route, Routes } from "react-router-dom";
import DealUnderwrite from "./pages/DealUnderwrite";
import DealsList from "./pages/DealsList";
import MarketReport from "./pages/MarketReport";

export default function App() {
  return (
    <div className="min-h-screen">
      <nav className="flex gap-4 border-b border-zinc-300 bg-white px-3 py-2 text-sm">
        <NavLink to="/" className="font-semibold">
          Deals
        </NavLink>
        <NavLink to="/markets/sulphur_la">Market · Sulphur</NavLink>
      </nav>
      <Routes>
        <Route path="/" element={<DealsList />} />
        <Route path="/deals/:id" element={<DealUnderwrite />} />
        <Route path="/markets/:id" element={<MarketReport />} />
      </Routes>
    </div>
  );
}
