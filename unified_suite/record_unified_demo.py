#!/usr/bin/env python3
"""Records a professional MP4 setup and live working walkthrough video.

Covers:
  1. Title card & architecture overview
  2. Animated Setup & DataImpulse Proxy configuration walkthrough (Win/Mac)
  3. Live Unified Control Plane walkthrough (http://127.0.0.1:5080):
     - Overview, live DataImpulse proxy probe, SSE feed & redacted Registry
     - YouTube Suite tab
     - Instagram Suite tab & live Safety Gate verification
     - TikTok Diagnostics tab & 15-category Error Classifier
  4. Live browser execution across YouTube, Instagram, and TikTok
  5. Closing quick-start reference card

Usage:
    .venv/bin/python unified_suite/record_unified_demo.py
"""

from __future__ import annotations

import asyncio
import html
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import urllib.parse
import urllib.request

from playwright.async_api import async_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
DEMO_DIR = Path(__file__).resolve().parent / "demo"
SHOWCASE_DIR = ROOT_DIR / "showcase"
TEMP_DIR = DEMO_DIR / "_tmp_clips"
FINAL_MP4 = DEMO_DIR / "KESTREL_OPS_DEMO.mp4"
SHOWCASE_MP4 = SHOWCASE_DIR / "KESTREL_OPS_SETUP_AND_WALKTHROUGH.mp4"
DOWNLOADS_MP4 = Path.home() / "Downloads" / "KESTREL_OPS_SETUP_AND_WALKTHROUGH.mp4"
DASHBOARD_URL = os.getenv("UNIFIED_DEMO_URL", "http://127.0.0.1:5080")


def _load_env_defaults() -> dict[str, str]:
    vals: dict[str, str] = {}
    for env_file in (
        ROOT_DIR / ".env",
        ROOT_DIR / "ig_ops_suite" / ".env",
        ROOT_DIR / "yt_watch_engine" / ".env",
    ):
        if env_file.is_file():
            for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                s = line.strip()
                if s and not s.startswith("#") and "=" in s:
                    k, v = s.split("=", 1)
                    vals.setdefault(k.strip(), v.strip().strip("'\""))
    for k, v in os.environ.items():
        if v:
            vals[k] = v
    return vals


def _load_proxy_cfg() -> dict | None:
    """Reads DataImpulse proxy config for visible browser demo clips without logging secrets."""
    env_map = _load_env_defaults()
    raw = (
        env_map.get("INSTAGRAM_PROXY")
        or env_map.get("DEFAULT_PROXY")
        or env_map.get("PROXY_GATEWAY")
        or ""
    ).strip()
    if not raw:
        srv = env_map.get("PROXY_SERVER", "").strip()
        usr = env_map.get("PROXY_USER", "").strip()
        pwd = env_map.get("PROXY_PASS", "").strip()
        if srv and usr and usr != "your_dataimpulse_username" and "://" in srv:
            scheme, rest = srv.split("://", 1)
            raw = f"{scheme}://{usr}:{pwd}@{rest}" if pwd else f"{scheme}://{usr}@{rest}"
    if not raw or "://" not in raw:
        return None
    p = urllib.parse.urlparse(raw)
    if not p.hostname:
        return None
    user = p.username or ""
    if user and "__cr." not in user:
        country = env_map.get("PROXY_COUNTRY", "us").strip().lower() or "us"
        user = f"{user}__cr.{country}"
    cfg = {"server": f"{p.scheme}://{p.hostname}:{p.port or 823}"}
    if user:
        cfg["username"] = user
    if p.password:
        cfg["password"] = p.password
    return cfg


def _verify_server_up() -> None:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"{DASHBOARD_URL}/health", timeout=15) as r:
        data = json.loads(r.read().decode("utf-8"))
        if r.status != 200 or "platforms" not in data:
            raise RuntimeError(f"Unexpected /health payload: {data}")


def _slide_html(kicker: str, title: str, subtitle: str, bullets: list[str], footer: str) -> str:
    bullet_html = "".join(f"<li>{html.escape(b)}</li>" for b in bullets)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1280px; height: 720px; overflow: hidden;
    background: radial-gradient(circle at 20% 20%, #162238 0%, #0b111e 55%, #070b14 100%);
    color: #e6edf7;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
    display: flex; flex-direction: column; justify-content: space-between;
    padding: 58px 72px;
  }}
  .top-bar {{
    display: flex; justify-content: space-between; align-items: center;
    border-bottom: 1px solid rgba(148, 163, 184, 0.22);
    padding-bottom: 18px;
  }}
  .brand {{
    font-size: 14px; font-weight: 700; letter-spacing: 0.16em;
    text-transform: uppercase; color: #38bdf8;
  }}
  .pill {{
    font-size: 13px; font-weight: 600; color: #cbd5e1;
    border: 1px solid rgba(56, 189, 248, 0.35);
    background: rgba(56, 189, 248, 0.08);
    padding: 6px 14px; border-radius: 999px;
  }}
  .main {{ margin: auto 0; max-width: 1020px; }}
  .kicker {{
    font-size: 15px; font-weight: 600; letter-spacing: 0.12em;
    text-transform: uppercase; color: #60a5fa; margin-bottom: 14px;
  }}
  h1 {{
    font-size: 46px; line-height: 1.15; font-weight: 700;
    color: #f8fafc; margin-bottom: 18px;
  }}
  .subtitle {{
    font-size: 21px; line-height: 1.45; color: #94a3b8;
    margin-bottom: 28px;
  }}
  ul {{
    list-style: none; display: grid; gap: 12px;
  }}
  li {{
    font-size: 18px; color: #cbd5e1;
    padding: 12px 18px;
    background: rgba(15, 23, 42, 0.72);
    border-left: 3px solid #38bdf8;
    border-radius: 6px;
  }}
  .footer {{
    border-top: 1px solid rgba(148, 163, 184, 0.18);
    padding-top: 16px;
    display: flex; justify-content: space-between;
    font-size: 14px; color: #64748b;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  }}
</style>
</head>
<body>
  <div class="top-bar">
    <div class="brand">Kestrel Ops</div>
    <div class="pill">Windows | macOS | Linux</div>
  </div>
  <div class="main">
    <div class="kicker">{html.escape(kicker)}</div>
    <h1>{html.escape(title)}</h1>
    <div class="subtitle">{html.escape(subtitle)}</div>
    <ul>{bullet_html}</ul>
  </div>
  <div class="footer">
    <span>{html.escape(footer)}</span>
    <span>DataImpulse Residential Proxy Policy</span>
  </div>
</body>
</html>"""


def _setup_walkthrough_html() -> str:
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: 1280px; height: 720px; overflow: hidden;
    background: #080d18; color: #e2e8f0;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    padding: 38px 52px; display: flex; flex-direction: column; gap: 22px;
  }
  .hdr {
    display: flex; justify-content: space-between; align-items: center;
    border-bottom: 1px solid #1e293b; padding-bottom: 14px;
  }
  .hdr h2 { font-size: 24px; font-weight: 700; color: #f8fafc; }
  .hdr span { font-size: 13px; color: #38bdf8; letter-spacing: 0.08em; text-transform: uppercase; font-weight: 600; }
  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 24px; flex: 1; }
  .panel {
    background: #0f172a; border: 1px solid #1e293b; border-radius: 10px;
    padding: 20px 22px; display: flex; flex-direction: column; gap: 12px;
  }
  .panel-title {
    font-size: 13px; font-weight: 700; text-transform: uppercase;
    letter-spacing: 0.1em; color: #60a5fa;
  }
  pre {
    background: #020617; border: 1px solid #1e293b; border-radius: 8px;
    padding: 14px 16px; font-size: 13.5px; line-height: 1.55; color: #cbd5e1;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    white-space: pre-wrap;
  }
  .hl { color: #38bdf8; font-weight: 600; }
  .ok { color: #4ade80; font-weight: 600; }
  .muted { color: #64748b; }
  .step { opacity: 0; transform: translateY(6px); transition: all 0.35s ease; }
  .step.show { opacity: 1; transform: translateY(0); }
</style>
</head>
<body>
  <div class="hdr">
    <h2>Quick Setup: Repository Clone, Proxy Config and Cross-Platform Launch</h2>
    <span>Step-by-Step Deployment Guide</span>
  </div>
  <div class="grid">
    <div class="panel">
      <div class="panel-title">1. Clone and Configure DataImpulse Proxy (.env)</div>
      <pre id="env-box"><span class="muted"># Clone repository</span>
<span class="hl">git clone https://github.com/coder-irwin/kestrel-ops.git</span>
<span class="hl">cd kestrel-ops</span>

<span class="muted"># Copy environment template (auto-created by launchers)</span>
<span class="hl">cp .env.example .env</span>   <span class="muted"># Windows: copy .env.example .env</span>

<span class="muted"># Configure single-source DataImpulse credentials in .env:</span>
UNIFIED_HOST=127.0.0.1
UNIFIED_PORT=5080
<span class="hl">PROXY_SERVER=http://gw.dataimpulse.com:823</span>
<span class="hl">PROXY_USER=your_dataimpulse_username</span>
<span class="hl">PROXY_PASS=********</span>
PROXY_COUNTRY=us
PROXY_STICKY_TTL_MIN=30</pre>
    </div>
    <div class="panel">
      <div class="panel-title">2. One-Click Setup &amp; Launch (Windows / macOS / Linux)</div>
      <pre id="term-box"><div class="step show"><span class="muted"># macOS / Linux:</span> ./setup_and_run.sh  (or Setup_And_Run_Mac.command)
<span class="muted"># Windows:</span>       Setup_And_Run_Windows.bat</div>
<div class="step" id="s1">[1/4] Creating isolated virtual environment (.venv)...</div>
<div class="step" id="s2">[2/4] Installing dependencies from requirements.txt...
      flask, playwright, pandas, openpyxl, requests, python-dotenv</div>
<div class="step" id="s3">[3/4] Installing Playwright Chromium browser runtime...</div>
<div class="step" id="s4">[4/4] Configuration file (.env) verified.</div>
<div class="step" id="s5"><span class="ok">Starting Kestrel Ops Control Plane on http://127.0.0.1:5080</span>
  - YouTube Suite Adapter      [READY]
  - Instagram Safety Gate      [LOW RISK]
  - TikTok Diagnostics Engine  [SCHEMA 2.0.0]
  - DataImpulse Proxy Bridge   [ACTIVE]</div></pre>
    </div>
  </div>
</body>
</html>"""


async def _record_html_clip(clip_dir: Path, html_content: str, duration_ms: int, animate_steps: bool = False) -> Path:
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(clip_dir),
            record_video_size={"width": 1280, "height": 720},
        )
        page = await context.new_page()
        await page.set_content(html_content, wait_until="load")
        if animate_steps:
            for sid in ("s1", "s2", "s3", "s4", "s5"):
                await page.wait_for_timeout(1200)
                await page.evaluate(f"document.getElementById('{sid}')?.classList.add('show')")
            await page.wait_for_timeout(2400)
        else:
            await page.wait_for_timeout(duration_ms)
        video_path = await page.video.path()
        await context.close()
        await browser.close()
        return Path(video_path)


async def _record_ui_tour(clip_dir: Path) -> Path:
    """Guided tour through all 4 tabs inside Unified Control Plane (:5080)."""
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(clip_dir),
            record_video_size={"width": 1280, "height": 720},
        )
        page = await context.new_page()
        await page.goto(DASHBOARD_URL, wait_until="networkidle", timeout=25000)
        await page.wait_for_timeout(1800)

        # Live DataImpulse probe
        await page.click("#btn-probe-proxy")
        await page.wait_for_timeout(3200)

        # Scroll down to Unified Registry and filter platforms
        await page.locator("#unified-accounts-caption").scroll_into_view_if_needed()
        await page.wait_for_timeout(1000)
        for plat in ("youtube", "instagram", "tiktok", "all"):
            await page.select_option("#registry-filter", plat)
            await page.wait_for_timeout(850)

        await page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
        await page.wait_for_timeout(800)

        # Tool 1: YouTube Suite Tab
        await page.click("#tab-youtube")
        await page.wait_for_timeout(2600)

        # Tool 2: Instagram Suite Tab + Live Safety Gate Check + Account Creation Card
        await page.click("#tab-instagram")
        await page.wait_for_timeout(1200)
        await page.click("#btn-ig-safety")
        await page.wait_for_timeout(2400)
        await page.locator("#ig-create-status").scroll_into_view_if_needed()
        await page.wait_for_timeout(900)
        await page.click("#btn-ig-randomize")
        await page.wait_for_timeout(1800)
        await page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
        await page.wait_for_timeout(600)

        # Tool 3: TikTok Diagnostics Tab + Taxonomy inspection
        await page.click("#tab-tiktok")
        await page.wait_for_timeout(1600)
        await page.locator("#tt-tax-caption").scroll_into_view_if_needed()
        await page.wait_for_timeout(2000)

        # Return to Overview showing updated SSE feed
        await page.evaluate("window.scrollTo({top: 0, behavior: 'smooth'})")
        await page.click("#tab-overview")
        await page.wait_for_timeout(1800)

        video_path = await page.video.path()
        await context.close()
        await browser.close()
        return Path(video_path)


async def _record_page_clip(
    clip_dir: Path,
    url: str,
    wait_selector: str,
    hold_ms: int,
    proxy_cfg: dict | None = None,
    js_hook: str | None = None,
) -> tuple[Path, float]:
    """Records a live browser session clip and returns (webm_path, trim_start_sec)."""
    async with async_playwright() as pw:
        launch_kwargs = {"headless": False}
        if proxy_cfg:
            launch_kwargs["proxy"] = proxy_cfg
        browser = await pw.chromium.launch(**launch_kwargs)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 720},
            record_video_dir=str(clip_dir),
            record_video_size={"width": 1280, "height": 720},
            locale="en-US",
            timezone_id="America/New_York",
        )
        t0 = time.time()
        page = await context.new_page()
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        except Exception:
            pass
        try:
            await page.wait_for_selector(wait_selector, timeout=18000)
        except Exception:
            pass
        await page.wait_for_timeout(1400)
        if js_hook:
            try:
                await page.evaluate(js_hook)
            except Exception:
                pass
            await page.wait_for_timeout(1400)
        ready_sec = max(0.0, (time.time() - t0) - 0.5)
        await page.wait_for_timeout(hold_ms)
        video_path = await page.video.path()
        await context.close()
        await browser.close()
        return Path(video_path), ready_sec


def _transcode_segment(src_webm: Path, dst_mp4: Path, ffmpeg_bin: str, trim_start_sec: float = 0.0) -> None:
    cmd = [ffmpeg_bin, "-y"]
    if trim_start_sec > 0.2:
        cmd.extend(["-ss", f"{trim_start_sec:.2f}"])
    cmd.extend([
        "-i", str(src_webm),
        "-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,fps=30",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "22",
        "-pix_fmt", "yuv420p",
        "-an",
        str(dst_mp4),
    ])
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


async def main() -> None:
    _verify_server_up()
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    SHOWCASE_DIR.mkdir(parents=True, exist_ok=True)
    if TEMP_DIR.exists():
        shutil.rmtree(TEMP_DIR)
    TEMP_DIR.mkdir(parents=True, exist_ok=True)

    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        import imageio_ffmpeg
        ffmpeg_bin = imageio_ffmpeg.get_ffmpeg_exe()

    proxy_cfg = _load_proxy_cfg()
    segments: list[tuple[Path, float]] = []

    def _subdir(name: str) -> Path:
        d = TEMP_DIR / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    print("[1/7] Recording intro card...")
    intro_html = _slide_html(
        kicker="Project Walkthrough and Setup Guide",
        title="Kestrel Ops",
        subtitle="Single-interface local control plane combining YouTube telemetry, Instagram Safety Gate, and TikTok diagnostics behind DataImpulse residential proxies.",
        bullets=[
            "One-click setup for Windows, macOS, and Linux (.venv + Playwright + .env)",
            "Unified Control Plane on http://127.0.0.1:5080 with REST + live SSE telemetry",
            "Strict credential redaction and zero secrets stored in source control",
        ],
        footer="github.com/coder-irwin/kestrel-ops",
    )
    segments.append((await _record_html_clip(_subdir("intro"), intro_html, 3000), 0.0))

    print("[2/7] Recording cross-platform setup and proxy configuration...")
    segments.append((await _record_html_clip(_subdir("setup"), _setup_walkthrough_html(), 0, animate_steps=True), 0.0))

    print("[3/7] Recording Control Plane dashboard walkthrough (:5080)...")
    ui_card = _slide_html(
        kicker="Part 1 — Unified Control Plane (:5080)",
        title="Live Overview, Proxy Probe, and Three Tool Consoles",
        subtitle="Verify DataImpulse residential egress, filter multi-platform telemetry, and inspect each subsystem live.",
        bullets=[
            "Overview Tab: Live DataImpulse egress IP probe and SSE telemetry feed",
            "YouTube Tab: Campaign configuration, 144p bandwidth saver, and :5055 bridge",
            "Instagram & TikTok Tabs: Safety Gate scoring and 15-category diagnostic taxonomy",
        ],
        footer="http://127.0.0.1:5080",
    )
    segments.append((await _record_html_clip(_subdir("ui_card"), ui_card, 2200), 0.0))
    segments.append((await _record_ui_tour(_subdir("ui_tour")), 0.0))

    print("[4/7] Recording Live YouTube 144p playback worker clip...")
    yt_card = _slide_html(
        kicker="Part 2 — YouTube Watch Engine (:5055)",
        title="Automated 144p Watch Session Verification",
        subtitle="Executes isolated Playwright sessions with randomized viewports and bandwidth-saving 144p quality enforcement.",
        bullets=[
            "Configurable target URL, concurrency (1-20), watch window, and playback speed",
            "Tracks completed views, failure counts, and bandwidth saved per session",
        ],
        footer="Module: yt_watch_engine/",
    )
    segments.append((await _record_html_clip(_subdir("yt_card"), yt_card, 1800), 0.0))
    yt_mute_play = (
        "const b = document.querySelector('.ytp-large-play-button, button[aria-label*=\"Play\"]');"
        "if (b) b.click();"
        "const v = document.querySelector('video');"
        "if (v) { v.muted = true; v.playbackRate = 2.0; v.play().catch(()=>{}); }"
    )
    webm_yt, trim_yt = await _record_page_clip(
        _subdir("yt_clip"),
        "https://www.youtube.com/watch?v=DwRt5d-3AWc",
        wait_selector="video.html5-main-video",
        hold_ms=5500,
        proxy_cfg=None,
        js_hook=yt_mute_play,
    )
    segments.append((webm_yt, trim_yt))

    print("[5/7] Recording Live Instagram signup clip via DataImpulse...")
    ig_card = _slide_html(
        kicker="Part 3 — Instagram Suite (:5050)",
        title="Safety Gate and DataImpulse Browser Routing",
        subtitle="Monitors proxy connectivity, crash stability, and enforces LOW RISK / CAUTION / STOP operational bounds.",
        bullets=[
            "Clean Chromium/Chrome profiles pinned to US sticky residential exit nodes",
            "Integrated MXroute IMAP mailbox connectivity test and desktop quota alerts",
        ],
        footer="Module: ig_ops_suite/",
    )
    segments.append((await _record_html_clip(_subdir("ig_card"), ig_card, 1800), 0.0))
    webm_ig, trim_ig = await _record_page_clip(
        _subdir("ig_clip"),
        "https://www.instagram.com/accounts/emailsignup/",
        wait_selector="input[name='emailOrPhone'], input[name='email']",
        hold_ms=4800,
        proxy_cfg=proxy_cfg,
    )
    segments.append((webm_ig, trim_ig))

    print("[6/7] Recording Live TikTok diagnostics clip via DataImpulse...")
    tt_card = _slide_html(
        kicker="Part 4 — TikTok Diagnostic Core (Schema 2.0.0)",
        title="5-Layer Telemetry Observer and 13-State Verification Engine",
        subtitle="Routes through pinned residential sessions with synchronized US timezone/locale and structured error classification.",
        bullets=[
            "Captures passive /passport/ telemetry, sanitized HAR summaries, and rate-limit cooldowns",
            "Halts cleanly on server-side attempt limits with manual handoff guidance",
        ],
        footer="Module: tiktok_shared/ & tiktok_phone_webshare/",
    )
    segments.append((await _record_html_clip(_subdir("tt_card"), tt_card, 1800), 0.0))
    webm_tt, trim_tt = await _record_page_clip(
        _subdir("tt_clip"),
        "https://www.tiktok.com/signup",
        wait_selector="text=Sign up for TikTok",
        hold_ms=4800,
        proxy_cfg=proxy_cfg,
    )
    segments.append((webm_tt, trim_tt))

    outro_html = _slide_html(
        kicker="Deployment Ready",
        title="Clone, Configure .env, and Launch in One Command",
        subtitle="Full documentation, proxy guides, architecture diagrams, and automated test suites are included in the repository.",
        bullets=[
            "Windows: Setup_And_Run_Windows.bat  |  macOS / Linux: ./setup_and_run.sh",
            "Proxy Documentation: docs/PROXY_SETUP_GUIDE.md",
            "Verification: 47 automated tests across unified_suite, Instagram, and TikTok modules",
        ],
        footer="github.com/coder-irwin/kestrel-ops",
    )
    segments.append((await _record_html_clip(_subdir("outro"), outro_html, 2800), 0.0))

    print("[7/7] Encoding and assembling final H.264 MP4 video...")
    mp4_parts = []
    for idx, (src, trim_s) in enumerate(segments, start=1):
        part = TEMP_DIR / f"part_{idx}.mp4"
        _transcode_segment(src, part, ffmpeg_bin, trim_start_sec=trim_s)
        mp4_parts.append(part)

    concat_list = TEMP_DIR / "concat.txt"
    concat_list.write_text("\n".join(f"file '{p}'" for p in mp4_parts), encoding="utf-8")

    subprocess.run(
        [
            ffmpeg_bin,
            "-y",
            "-f", "concat",
            "-safe", "0",
            "-i", str(concat_list),
            "-c:v", "libx264",
            "-preset", "fast",
            "-crf", "22",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(SHOWCASE_MP4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    shutil.copy2(SHOWCASE_MP4, FINAL_MP4)
    if DOWNLOADS_MP4.parent.exists():
        shutil.copy2(SHOWCASE_MP4, DOWNLOADS_MP4)
    shutil.rmtree(TEMP_DIR, ignore_errors=True)
    size_mb = round(SHOWCASE_MP4.stat().st_size / (1024 * 1024), 2)
    print(f"DONE -> {SHOWCASE_MP4} ({size_mb} MB)")
    print(f"COPY -> {FINAL_MP4}")
    print(f"COPY -> {DOWNLOADS_MP4}")


if __name__ == "__main__":
    asyncio.run(main())
