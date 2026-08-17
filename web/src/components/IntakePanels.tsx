import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";

export function ParcelPanel({ analysisId, onSaved }: { analysisId: string; onSaved: () => void }) {
  const [assessed, setAssessed] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [sourceName, setSourceName] = useState("");
  const [retrievedDate, setRetrievedDate] = useState("2026-08-15");
  const [enteredBy, setEnteredBy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: () =>
      api.putParcelFacts(analysisId, [
        {
          field_code: "assessed_value_total",
          value: assessed,
          source_url: sourceUrl,
          source_name: sourceName,
          retrieved_date: retrievedDate,
          entered_by: enteredBy,
        },
      ]),
    onSuccess: () => {
      setError(null);
      onSaved();
    },
    onError: (err: Error) => setError(err.message),
  });
  return (
    <section className="rounded-xl border border-surface-border bg-surface-card p-5 dark:border-zinc-700 dark:bg-zinc-900" data-testid="parcel-panel">
      <h2 className="text-lg font-semibold tracking-tight">Verified from public record</h2>
      <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
        An asking price is not a verified purchase price. Assessed value and comps save only with a URL, source name,
        date, and who entered them.
      </p>
      <form
        className="mt-4 grid gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <label className="text-sm font-medium">
          Assessed value (total)
          <input data-testid="parcel-assessed" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={assessed} onChange={(e) => setAssessed(e.target.value)} />
        </label>
        <label className="text-sm font-medium">
          Source URL
          <input data-testid="parcel-source-url" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} />
        </label>
        <label className="text-sm font-medium">
          Source name
          <input data-testid="parcel-source-name" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={sourceName} onChange={(e) => setSourceName(e.target.value)} />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-sm font-medium">
            Retrieved date
            <input data-testid="parcel-retrieved-date" type="date" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={retrievedDate} onChange={(e) => setRetrievedDate(e.target.value)} />
          </label>
          <label className="text-sm font-medium">
            Entered by
            <input data-testid="parcel-entered-by" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={enteredBy} onChange={(e) => setEnteredBy(e.target.value)} />
          </label>
        </div>
        {error ? <p className="text-sm text-red-700">{error}</p> : null}
        <button data-testid="parcel-save" type="submit" className="w-fit rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white dark:bg-zinc-100 dark:text-zinc-900" disabled={!sourceUrl || !sourceName || !retrievedDate || !enteredBy || !assessed}>
          {save.isPending ? "Saving…" : "Save parcel fact"}
        </button>
      </form>
    </section>
  );
}

export function CompSurveyPanel({ analysisId, onSaved }: { analysisId: string; onSaved: () => void }) {
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [rent2br, setRent2br] = useState("");
  const [occupancy, setOccupancy] = useState("");
  const [concessions, setConcessions] = useState("");
  const [surveyDate, setSurveyDate] = useState("2026-08-16");
  const [sourceUrl, setSourceUrl] = useState("");
  const [sourceName, setSourceName] = useState("");
  const [retrievedDate, setRetrievedDate] = useState("2026-08-16");
  const [enteredBy, setEnteredBy] = useState("");
  const [error, setError] = useState<string | null>(null);
  const ready = Boolean(name && address && rent2br && sourceUrl && sourceName && retrievedDate && enteredBy);
  const save = useMutation({
    mutationFn: () =>
      api.postCompSurvey(analysisId, {
        name,
        address,
        rent_2br: rent2br,
        occupancy: occupancy || undefined,
        concessions: concessions || undefined,
        survey_date: surveyDate,
        source_url: sourceUrl,
        source_name: sourceName,
        retrieved_date: retrievedDate,
        entered_by: enteredBy,
      }),
    onSuccess: () => {
      setError(null);
      onSaved();
    },
    onError: (err: Error) => setError(err.message),
  });
  return (
    <section className="rounded-xl border border-surface-border bg-surface-card p-5 dark:border-zinc-700 dark:bg-zinc-900" data-testid="comp-survey-panel">
      <h2 className="text-lg font-semibold tracking-tight">Rent comps (called, not scraped.)</h2>
      <p className="mt-1 text-sm text-zinc-600 dark:text-zinc-400">
        Enter properties you called. Save stays off until name, address, a rent, URL, source name, date, and who
        entered them are filled.
      </p>
      <form
        className="mt-4 grid gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate();
        }}
      >
        <label className="text-sm font-medium">
          Property name
          <input data-testid="survey-name" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="text-sm font-medium">
          Address
          <input data-testid="survey-address" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={address} onChange={(e) => setAddress(e.target.value)} />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-sm font-medium">
            2BR rent
            <input data-testid="survey-rent-2br" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={rent2br} onChange={(e) => setRent2br(e.target.value)} />
          </label>
          <label className="text-sm font-medium">
            Occupancy (0–1 or %)
            <input data-testid="survey-occupancy" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={occupancy} onChange={(e) => setOccupancy(e.target.value)} />
          </label>
        </div>
        <label className="text-sm font-medium">
          Concessions
          <input data-testid="survey-concessions" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={concessions} onChange={(e) => setConcessions(e.target.value)} />
        </label>
        <label className="text-sm font-medium">
          Survey date
          <input data-testid="survey-date" type="date" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={surveyDate} onChange={(e) => setSurveyDate(e.target.value)} />
        </label>
        <label className="text-sm font-medium">
          Source URL
          <input data-testid="survey-source-url" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} />
        </label>
        <label className="text-sm font-medium">
          Source name
          <input data-testid="survey-source-name" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={sourceName} onChange={(e) => setSourceName(e.target.value)} />
        </label>
        <div className="grid grid-cols-2 gap-3">
          <label className="text-sm font-medium">
            Retrieved date
            <input data-testid="survey-retrieved-date" type="date" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={retrievedDate} onChange={(e) => setRetrievedDate(e.target.value)} />
          </label>
          <label className="text-sm font-medium">
            Entered by
            <input data-testid="survey-entered-by" className="mt-1 w-full rounded-md border border-zinc-300 px-3 py-2 font-normal dark:border-zinc-600 dark:bg-zinc-800" value={enteredBy} onChange={(e) => setEnteredBy(e.target.value)} />
          </label>
        </div>
        {error ? <p className="text-sm text-red-700">{error}</p> : null}
        <button data-testid="survey-save" type="submit" disabled={!ready} className="w-fit rounded-md bg-zinc-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-40 dark:bg-zinc-100 dark:text-zinc-900">
          {save.isPending ? "Saving…" : "Save rent comp"}
        </button>
      </form>
    </section>
  );
}
