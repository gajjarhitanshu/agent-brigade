"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { login } from "@/lib/api";
import { t } from "@/i18n";

function LoginForm() {
  const router = useRouter();
  const next = useSearchParams().get("next");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (!password) return setError(t.needPassword);
    setBusy(true);
    try {
      await login(password);
      // only follow same-site relative paths, never an attacker-supplied absolute URL
      router.replace(next && next.startsWith("/") && !next.startsWith("//") ? next : "/");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <main className="mx-auto w-full max-w-sm p-6">
      <h1 className="mb-1 text-2xl font-semibold">{t.appName}</h1>
      <p className="mb-6 text-sm text-zinc-500">{t.loginIntro}</p>
      <form onSubmit={submit} className="space-y-4">
        <label className="block">
          <span className="mb-1 block text-sm font-medium">{t.password}</span>
          <input type="password" autoComplete="current-password" autoFocus value={password} onChange={(e) => setPassword(e.target.value)}
            className="w-full rounded border border-zinc-300 bg-transparent p-2 dark:border-zinc-700" />
        </label>
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        <button disabled={busy}
          className="rounded bg-zinc-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50 dark:bg-zinc-100 dark:text-zinc-900">
          {busy ? t.signingIn : t.signIn}
        </button>
      </form>
    </main>
  );
}

// useSearchParams() reads runtime URL data, so it needs a Suspense boundary (Next.js requirement).
export default function LoginPage() {
  return <Suspense fallback={null}><LoginForm /></Suspense>;
}
