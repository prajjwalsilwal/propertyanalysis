import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api";

export default function DealsList() {
  const q = useQuery({ queryKey: ["deals"], queryFn: api.deals });
  const rows = [...(q.data?.deals ?? [])].sort((a, b) => {
    const da = Number(a.delta_to_ask ?? Number.NEGATIVE_INFINITY);
    const db = Number(b.delta_to_ask ?? Number.NEGATIVE_INFINITY);
    return db - da;
  });
  if (q.isLoading) return <p className="p-3 text-sm">Loading deals…</p>;
  return (
    <main className="p-3">
      <h1 className="mb-2 text-lg font-semibold">Deals</h1>
      <table className="w-full border-collapse text-sm">
        <thead>
          <tr className="border-b text-left">
            <th>Name</th>
            <th>Address</th>
            <th className="num">Units</th>
            <th className="num">Ask</th>
            <th className="num">$/unit</th>
            <th className="num">Max price</th>
            <th>Recommendation</th>
            <th>Confidence</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.id} className="border-b border-zinc-200">
              <td>
                <Link className="underline" to={`/deals/${row.id}`}>
                  {row.name}
                </Link>
              </td>
              <td>{row.address}</td>
              <td className="num">{row.units}</td>
              <td className="num" title="purchase_price">
                {row.ask}
              </td>
              <td className="num" title="derived">
                {row.price_per_unit}
              </td>
              <td className="num" title={row.mode}>
                {row.max_supportable_price ?? row.mode}
              </td>
              <td>{row.recommendation}</td>
              <td>
                <meter
                  max={1}
                  value={Number(row.confidence_weight)}
                  title={`${row.verified_count} of ${row.verified_denominator} verified`}
                />
                <span className="ml-1 text-xs">
                  {row.verified_count}/{row.verified_denominator}
                </span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </main>
  );
}
