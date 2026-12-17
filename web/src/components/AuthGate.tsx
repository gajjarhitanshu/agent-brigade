"use client";

import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ApiError, getMe, logout } from "@/lib/api";
import { t } from "@/i18n";

/** Renders its children only once the API confirms a session; otherwise sends you to /login. */
export function AuthGate({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const [ok, setOk] = useState(false);

  useEffect(() => {
    getMe().then(() => setOk(true)).catch((e) => {
      if (e instanceof ApiError && e.status === 401) router.replace(`/login?next=${encodeURIComponent(path)}`);
      else setOk(true); // API unreachable: show the page, which reports its own errors
    });
  }, [router, path]);

  if (!ok) return <p className="p-6 text-sm text-zinc-500">{t.checkingSession}</p>;
  return <>{children}</>;
}

export function LogoutButton() {
  const router = useRouter();
  return (
    <button onClick={async () => { try { await logout(); } finally { router.replace("/login"); } }}
      className="text-sm text-zinc-500 underline">{t.logOut}</button>
  );
}
