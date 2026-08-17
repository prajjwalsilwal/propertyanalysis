import type { ReactNode } from "react";

export function Card({
  children,
  className = "",
  title,
}: {
  children: ReactNode;
  className?: string;
  title?: string;
}) {
  return (
    <section
      className={`rounded-xl border border-surface-border bg-surface-card p-4 shadow-sm dark:border-zinc-700 dark:bg-zinc-900 ${className}`}
      aria-label={title}
    >
      {title ? <h3 className="mb-3 text-sm font-semibold tracking-wide text-zinc-700 dark:text-zinc-200">{title}</h3> : null}
      {children}
    </section>
  );
}

export function Section({
  id,
  title,
  children,
  testId,
}: {
  id: string;
  title: string;
  children: ReactNode;
  testId?: string;
}) {
  return (
    <section id={id} data-testid={testId ?? id} className="scroll-mt-24 space-y-4" aria-labelledby={`${id}-heading`}>
      <h2 id={`${id}-heading`} className="text-lg font-semibold tracking-tight text-zinc-900 dark:text-zinc-50">
        {title}
      </h2>
      {children}
    </section>
  );
}

export function Stat({
  label,
  value,
  title,
  hint,
}: {
  label: string;
  value: string;
  title?: string;
  hint?: string;
}) {
  return (
    <div className="rounded-lg border border-surface-border bg-surface-muted px-3 py-2 dark:border-zinc-700 dark:bg-zinc-800">
      <div className="text-[11px] uppercase tracking-wide text-zinc-500 dark:text-zinc-400">{label}</div>
      <div className="num text-base font-semibold text-zinc-900 dark:text-zinc-50" title={title ?? label}>
        {value}
      </div>
      {hint ? <div className="text-xs text-zinc-500">{hint}</div> : null}
    </div>
  );
}

export function Badge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "critical" | "high" | "medium" | "info" | "ok" | "neutral" | "verdict";
}) {
  const tones: Record<string, string> = {
    critical: "bg-severity-critical text-white",
    high: "bg-severity-high text-white",
    medium: "bg-severity-medium text-white",
    info: "bg-severity-info text-zinc-700",
    ok: "bg-emerald-600 text-white",
    neutral: "bg-zinc-200 text-zinc-700 dark:bg-zinc-700 dark:text-zinc-100",
    verdict: "bg-zinc-900 text-white dark:bg-zinc-100 dark:text-zinc-900",
  };
  return (
    <span className={`inline-block rounded px-1.5 py-0.5 text-xs font-semibold uppercase tracking-wide ${tones[tone]}`}>
      {children}
    </span>
  );
}

export function Chip({ label, title }: { label: string; title?: string }) {
  return (
    <span
      className="chip ml-1 inline-block border border-zinc-700 px-1 text-[10px] uppercase dark:border-zinc-300"
      title={title ?? label}
    >
      {label}
    </span>
  );
}

export function ProvenanceCell({
  children,
  title,
  className = "",
}: {
  children: ReactNode;
  title: string;
  className?: string;
}) {
  // Never put text-red / text-amber on .num — e2e forbids error styling on numbers.
  return (
    <span className={`num ${className}`} title={title}>
      {children}
    </span>
  );
}

export function Meter({ value, max = 1, label }: { value: number; max?: number; label?: string }) {
  return (
    <div className="flex items-center gap-2">
      {label ? <span className="text-xs text-zinc-500">{label}</span> : null}
      <meter className="w-full" max={max} value={value} aria-label={label ?? "confidence"} />
    </div>
  );
}

export function EmptyState({ children }: { children: ReactNode }) {
  return <p className="rounded-lg border border-dashed border-zinc-300 px-3 py-6 text-center text-sm text-zinc-500 dark:border-zinc-600">{children}</p>;
}

export function ChartFrame({
  title,
  children,
  height = 220,
  testId,
}: {
  title: string;
  children: ReactNode;
  height?: number;
  testId?: string;
}) {
  return (
    <Card title={title} className="min-w-0">
      <div data-testid={testId} className="w-full print:h-[180px]" style={{ height }}>
        {children}
      </div>
    </Card>
  );
}

export function DataTable({
  headers,
  rows,
  testId,
}: {
  headers: string[];
  rows: ReactNode[][];
  testId?: string;
}) {
  return (
    <div className="overflow-x-auto" data-testid={testId}>
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-surface-border text-left text-xs uppercase tracking-wide text-zinc-500">
            {headers.map((h) => (
              <th key={h} className="px-2 py-1.5 font-medium">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-b border-zinc-100 dark:border-zinc-800">
              {row.map((cell, j) => (
                <td key={j} className="px-2 py-1.5 align-top">
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
