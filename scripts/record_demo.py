#!/usr/bin/env python3
"""Record a replay of a STORED run as a GIF (and an MP4), by driving headless Chrome.

The restaurant is a pure function of the run's event log, so replaying a stored run shows exactly what happened
live (just sped up by the catch-up queue). Nothing is staged.

Needs the app running (make dev), Google Chrome and ffmpeg. The owner password comes from the environment:

    OWNER_PASSWORD=... uv run --with websockets python scripts/record_demo.py \\
        --run <run-id> --gif docs/demo.gif --mp4 launch/demo.mp4
"""
import argparse
import asyncio
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


class Tab:
    def __init__(self, ws):
        self.ws, self.n = ws, 0

    async def send(self, method, **params):
        self.n += 1
        await self.ws.send(json.dumps({"id": self.n, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == self.n:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    async def js(self, expr):
        r = await self.send("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return r.get("result", {}).get("value")

    async def wait_for(self, expr, timeout=60, what=""):
        end = time.time() + timeout
        while time.time() < end:
            if await self.js(expr):
                return
            await asyncio.sleep(0.25)
        raise TimeoutError(f"timed out waiting for {what or expr}")


async def main(a):
    password = os.environ.get("OWNER_PASSWORD")
    if not password:
        sys.exit("set OWNER_PASSWORD in the environment")
    work = Path(tempfile.mkdtemp(prefix="demo-"))
    profile, frames = work / "profile", work / "frames"
    frames.mkdir()
    chrome = subprocess.Popen([a.chrome, "--headless=new", f"--remote-debugging-port={a.port}", f"--user-data-dir={profile}",
                               "--hide-scrollbars", "--no-first-run", "--no-default-browser-check", "--mute-audio",
                               f"--window-size={a.width},{a.height}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            try:
                tabs = json.load(urllib.request.urlopen(f"http://127.0.0.1:{a.port}/json"))
                page = next(t for t in tabs if t["type"] == "page")
                break
            except Exception:  # noqa: BLE001 - chrome still starting
                time.sleep(0.25)
        else:
            sys.exit("Chrome did not start")
        async with websockets.connect(page["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
            t = Tab(ws)
            await t.send("Page.enable")
            await t.send("Emulation.setDeviceMetricsOverride", width=a.width, height=a.height, deviceScaleFactor=1, mobile=False)
            await t.send("Emulation.setEmulatedMedia", features=[{"name": "prefers-color-scheme", "value": "dark"}])

            # hide the Next.js dev-mode badge so it never appears in a recording
            await t.send("Page.addScriptToEvaluateOnNewDocument",
                         source="new MutationObserver(() => document.querySelectorAll('nextjs-portal').forEach(e => e.remove()))"
                                ".observe(document, {childList: true, subtree: true});")
            await t.send("Page.navigate", url=f"{a.base}/login")
            await t.wait_for("!!document.querySelector('input[type=password]')", what="login form")
            for attempt in range(6):          # the form may not be hydrated yet: settle, type, submit, and retry if nothing happened
                await asyncio.sleep(1.0 + attempt)
                await t.js("(() => { const i = document.querySelector('input[type=password]'); i.focus(); i.select(); })()")
                await t.send("Input.insertText", text=password)
                await t.js("document.querySelector('form').requestSubmit()")
                try:
                    await t.wait_for("location.pathname === '/'", timeout=6, what="login to finish")
                    break
                except TimeoutError:
                    continue
            else:
                raise TimeoutError("login never completed (wrong OWNER_PASSWORD, or the app is not running?)")

            await t.send("Page.navigate", url=f"{a.base}/runs/{a.run}")
            await t.wait_for("!!document.querySelector('[data-testid=scene]')", what="the scene")
            await t.wait_for("document.querySelectorAll('[data-testid=timeline] > li').length > 3", what="events to arrive")
            # start only once the first event has actually been drawn, so the GIF does not open on a blank canvas
            await t.wait_for("+document.querySelector('[data-testid=scene]').dataset.applied >= 1", what="the first animation")

            done_js = ("(() => { const d = document.querySelector('[data-testid=scene]').dataset;"
                       " const n = document.querySelectorAll('[data-testid=timeline] > li').length;"
                       " return d.playing === 'false' && d.backlog === '0' && +d.applied >= n; })()")
            stamps, i, t0, finished_at = [], 0, time.time(), None
            while time.time() - t0 < a.max_seconds:
                shot = await t.send("Page.captureScreenshot", format="jpeg", quality=82)
                now = time.time()
                (frames / f"f{i:05d}.jpg").write_bytes(base64.b64decode(shot["data"]))
                stamps.append(now)
                i += 1
                if finished_at is None and await t.js(done_js):
                    finished_at = now
                if finished_at and now - finished_at >= a.hold:
                    break
            print(f"captured {i} frames over {stamps[-1] - stamps[0]:.1f}s")

        # variable-rate frames -> exact durations -> constant-rate GIF/MP4
        lines = []
        for k in range(i):
            lines.append(f"file 'frames/f{k:05d}.jpg'")
            lines.append(f"duration {(stamps[k + 1] - stamps[k]) if k + 1 < i else 1.5:.3f}")
        lines.append(f"file 'frames/f{i - 1:05d}.jpg'")
        (work / "list.txt").write_text("\n".join(lines) + "\n")
        crop = f"crop={a.width}:{a.height - a.crop_top}:0:{a.crop_top}"
        if a.gif:
            vf = (f"{crop},fps={a.fps},scale={a.gif_width}:-1:flags=lanczos,split[s0][s1];"
                  "[s0]palettegen=max_colors=160:stats_mode=diff[p];[s1][p]paletteuse=dither=bayer:bayer_scale=3:diff_mode=rectangle")
            Path(a.gif).parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(work / "list.txt"),
                            "-vf", vf, "-loop", "0", a.gif], check=True)
            print(f"wrote {a.gif} ({Path(a.gif).stat().st_size / 1e6:.1f} MB)")
        if a.mp4:
            Path(a.mp4).parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(work / "list.txt"),
                            "-vf", f"{crop},fps=30,scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                            "-crf", "23", "-movflags", "+faststart", a.mp4], check=True)
            print(f"wrote {a.mp4} ({Path(a.mp4).stat().st_size / 1e6:.1f} MB)")
        if a.keep_frames:
            shutil.copytree(frames, a.keep_frames, dirs_exist_ok=True)
    finally:
        chrome.terminate()
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True, help="id of a SERVED run to replay")
    p.add_argument("--base", default="http://localhost:3000")
    p.add_argument("--gif", default="docs/demo.gif")
    p.add_argument("--mp4")
    p.add_argument("--chrome", default=CHROME if os.path.exists(CHROME) else shutil.which("google-chrome") or "chromium")
    p.add_argument("--port", type=int, default=9333)
    p.add_argument("--width", type=int, default=1280)
    p.add_argument("--height", type=int, default=800)
    p.add_argument("--crop-top", type=int, default=0, help="pixels to cut from the top")
    p.add_argument("--gif-width", type=int, default=960)
    p.add_argument("--fps", type=int, default=10)
    p.add_argument("--hold", type=float, default=2.5, help="seconds to keep recording after the replay finishes")
    p.add_argument("--max-seconds", type=float, default=90)
    p.add_argument("--keep-frames")
    asyncio.run(main(p.parse_args()))
