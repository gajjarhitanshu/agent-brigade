"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { AuthGate, LogoutButton } from "@/components/AuthGate";
import { getPacks, placeOrder, type Pack } from "@/lib/api";
import { t } from "@/i18n";

export default function Home() {
  return <AuthGate><NewOrder /></AuthGate>;
}

function NewOrder() {
  const router = useRouter();
  const [packs, setPacks] = useState<Pack[] | null>(null);
  const [packId, setPackId] = useState("");
  const [question, setQuestion] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    getPacks()
      .then((p) => { setPacks(p); setPackId(p[0]?.id ?? ""); })
      .catch(() => setPacks([]));
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (question.trim().length < 3) return setError(t.needQuestion);
    if (files.length === 0) return setError(t.needDocuments);
    setBusy(true);
    try {
      router.push(`/runs/${await placeOrder(packId, question.trim(), files)}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto w-full max-w-2xl p-6">
      <div className="flex items-baseline justify-between"><h1 className="mb-1 text-2xl font-semibold">{t.appName}</h1><LogoutButton /></div>
      <p className="mb-6 text-sm text-zinc-500">{t.newOrder}</p>
      <form onSubmit={submit} className="space-y-5">
        <label className="block">
          <span className="mb-1 block text-sm font-medium">{t.pack}</span>
          {packs === null ? <p className="text-sm text-zinc-500">{t.loadingPacks}</p>
            : packs.length === 0 ? <p className="text-sm text-red-600">{t.noPacks}</p>
            : (
              <select value={packId} onChange={(e) => setPackId(e.target.value)}
                className="w-full rounded border border-zinc-300 bg-transparent p-2 dark:border-zinc-700">
                {packs.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            )}
        </label>
        <label className="block">
          <span className="mb-1 block text-sm font-medium">{t.question}</span>
          <textarea value={question} onChange={(e) => setQuestion(e.target.value)} rows={3}
            placeholder={t.questionPlaceholder}
            className="w-full rounded border border-zinc-300 bg-transparent p-2 dark:border-zinc-700" />
        </label>
        <label className="block">
          <span className="mb-1 block text-sm font-medium">{t.documents}</span>
          <input type="file" multiple accept=".pdf,.docx,.txt,.md"
            onChange={(e) => setFiles(Array.from(e.target.files ?? []))} className="block w-full text-sm" />
          {files.length > 0 && <p className="mt-1 text-xs text-zinc-500">{files.map((f) => f.name).join(", ")}</p>}
        </label>
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        <button disabled={busy || !packId}
          className="rounded bg-zinc-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50 dark:bg-zinc-100 dark:text-zinc-900">
          {busy ? t.placing : t.placeOrder}
        </button>
      </form>
    </main>
  );
}
