#!/usr/bin/env python3
"""Proves a real order runs without any non-local network traffic.

Run with the API and worker started BEHIND A DEAD PROXY, e.g.
    HTTPS_PROXY=http://127.0.0.1:9 HTTP_PROXY=http://127.0.0.1:9 NO_PROXY=localhost,127.0.0.1,::1 ...
While an order runs end to end (upload, plan, work, review, approval, serve, export) this samples every network
connection of the API and worker processes (via lsof) and fails if any remote endpoint is not loopback.

    python3 scripts/verify_local_only.py --pack demo_research --question "..." FILE [FILE...]
Auth: set OWNER_PASSWORD in the environment if the API requires a login.
"""
import argparse, json, os, re, subprocess, sys, threading, time
import httpx

API = os.environ.get("API", "http://localhost:8000")
LOOPBACK = re.compile(r"^(127\.0\.0\.1|\[::1\]|localhost|\*)(:\d+)?$")


def pids(pattern: str) -> list[int]:
    out = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True).stdout.split()
    return [int(p) for p in out if int(p) != os.getpid()]


def sample(stop: threading.Event, targets: dict[str, list[int]], seen: dict[str, set[str]], counter: list[int]):
    while not stop.is_set():
        for name, ps in targets.items():
            if not ps:
                continue
            out = subprocess.run(["lsof", "-nP", "-i", "-a", "-p", ",".join(map(str, ps)), "-F", "n"],
                                 capture_output=True, text=True).stdout
            for line in out.splitlines():
                if line.startswith("n") and "->" in line:
                    seen[name].add(line[1:].split("->")[1])
        counter[0] += 1
        time.sleep(0.4)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default="demo_research")
    ap.add_argument("--question", required=True)
    ap.add_argument("files", nargs="+")
    a = ap.parse_args()

    targets = {"api": pids("fastapi|uvicorn"), "worker": pids("arq app.worker")}
    print("watching processes:", {k: v for k, v in targets.items()})
    if not all(targets.values()):
        print("FAIL: API and worker must both be running"); return 2

    seen: dict[str, set[str]] = {k: set() for k in targets}
    stop, counter = threading.Event(), [0]
    t = threading.Thread(target=sample, args=(stop, targets, seen, counter), daemon=True); t.start()

    c = httpx.Client(base_url=API, timeout=60, headers={"X-Requested-With": "verify"})
    if os.environ.get("OWNER_PASSWORD"):
        c.post("/auth/login", json={"password": os.environ["OWNER_PASSWORD"]}).raise_for_status()
    ids = []
    for f in a.files:
        r = c.post("/documents", files={"file": (os.path.basename(f), open(f, "rb"))}); r.raise_for_status(); ids.append(r.json()["id"])
    rid = c.post("/runs", json={"pack_id": a.pack, "question": a.question, "document_ids": ids}).json()["id"]
    print("run", rid)
    result = None
    with c.stream("GET", f"/runs/{rid}/events", timeout=1800) as s:
        approved = False
        for line in s.iter_lines():
            if not line.startswith("data:"):
                continue
            e = json.loads(line[5:])
            print(f"  #{e['seq']:<3} {e['type']}")
            if e["type"] == "approval.requested" and not approved:
                approved = True; c.post(f"/runs/{rid}/approve").raise_for_status()
            if e["type"] in ("order.served", "run.failed"):
                result = e; break
    if result and result["type"] == "order.served":
        for ext in ("md", "pdf"):
            r = c.get(f"/runs/{rid}/export.{ext}")
            if r.status_code == 200:
                print(f"  export.{ext}: {len(r.content)} bytes")
    stop.set(); t.join(2)

    remote = sorted({addr for s_ in seen.values() for addr in s_})
    bad = [x for x in remote if not LOOPBACK.match(x)]
    print(f"\nsampled {counter[0]} times; remote endpoints seen by API/worker: {remote}")
    served = bool(result and result["type"] == "order.served")
    print("order served:", served)
    ok = served and not bad
    print("PASS: served with only loopback connections" if ok else f"FAIL: non-local endpoints {bad}" if bad else "FAIL: order did not complete")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
