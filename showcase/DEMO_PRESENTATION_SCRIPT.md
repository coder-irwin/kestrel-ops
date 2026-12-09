# Client Screen-Share Presentation Script

A live walkthrough script covering **30s**, **2m**, **5m**, and **10m** formats plus an **11-step demonstration flow**.

---

## Quick Pitches

### 30-Second Hook
> "Teams building browser automation pipelines usually end up with separate scripts, inconsistent proxy setups, and blind retry loops across platforms. I consolidated three independent suites—YouTube playback automation, Instagram reliability & signup diagnostics, and TikTok passive error telemetry—into one unified Python control plane with live SSE monitoring, a shared DataImpulse proxy bridge, 15-class failure classification, and automatic PII/secret redaction."

### 2-Minute Business & Engineering Pitch
> "Running multi-platform browser workflows across YouTube, Instagram, and TikTok creates three headaches: operational sprawl across separate scripts, wasted proxy bandwidth, and silent failure cascades where a hard rate-limit or HTTP 407 auth error looks identical to a network timeout.
>
> Kestrel Ops Unified Suite fixes this without throwing away modular isolation. One local Flask/asyncio control plane on port 5080 bridges adapters for all three platforms: YouTube bandwidth-optimized playback telemetry (showing 5,780 MB saved across 1,000 sessions in logs), Instagram's persistent Safety Gate and isolated Chrome/Chromium launcher, and TikTok's 15-category passive error taxonomy separating real platform rejections from telemetry noise. Every API endpoint enforces DataImpulse sticky-session validation and redacts passwords, OTPs, and proxy secrets before telemetry reaches the dashboard."

### 5-Minute Product Walkthrough
1. **0:00–0:45**: Overview of problem (script sprawl + unsafe retry loops) while showing the idle **Overview & Registry** tab on `127.0.0.1:5080`.
2. **0:45–1:45**: Run live **Probe DataImpulse** check and watch the live SSE event stream populate with masked proxy IP/latency.
3. **1:45–3:00**: Switch through **YouTube Suite** (`144p` bandwidth savings telemetry & concurrency controls) and **Instagram Suite** (Safety Gate + IMAP tester).
4. **3:00–4:15**: Open **TikTok Diagnostics** to show the 15-category Error Taxonomy (`hard_stop` vs `SAFE_INFRA_RETRY` vs `AUXILIARY_FAILURE`).
5. **4:15–5:00**: Inspect the **Unified Sanitized Registry** confirming zero passwords/OTPs leak into telemetry, and discuss adapting adapters to client SaaS/QA systems.

### 10-Minute Technical Deep Dive
- **0–2m**: Architectural motivation & coexistence design (daemon bridge on `:5055` + adapter imports on `:5080`).
- **2–4m**: Walkthrough of [High-Level Architecture](diagrams/01_high_level_architecture.md) and namespace isolation across overlapping repo module names.
- **4–7m**: Live demo across all 4 tabs, running `unittest` suite (`unified_suite/tests/test_unified_suite.py`) and verifying zero-secret payload sanitization.
- **7–9m**: Code walk of `unified_suite/proxy_bridge.py` and `tiktok_shared/error_classifier.py` (showing how `hard_stop` gates halt automation responsibly on challenges/quotas).
- **9–10m**: Production customization path (Postgres, RBAC auth, Docker Compose, webhook notifications).

---

## Detailed 11-Step Presenter Script

1. **Opening**: *"Hi [Name], this is the Kestrel Ops Unified Operations Control Plane—one dashboard orchestrating three separate browser automation and diagnostic engines across YouTube, Instagram, and TikTok."*
2. **Problem**: *"Originally these lived as isolated scripts and servers—one for YouTube playback workers, one for Instagram Safety Gates, and standalone TikTok diagnostic dashboards. Managing proxies, tracking errors, and avoiding credential leaks across separate UIs slows operations down."*
3. **Solution**: *"I built an adapter-based control plane on port 5080 that unifies UI, real-time SSE events, DataImpulse proxy verification, and PII redaction without breaking any standalone project."*
4. **Architecture**: *"Show [diagram 01](diagrams/01_high_level_architecture.md): UI calls Flask routes on `:5080`, `SuiteCoordinator` delegates through three clean adapters, and `proxy_bridge.py` scrubs every outbound metric and registry row."*
5. **Technology**: *"Python Flask + Server-Sent Events for zero-dependency live updates, `asyncio` + Playwright Chrome/Chromium for isolated browser profiles, and an accessible vanilla HTML/CSS/JS frontend with proper ARIA tab semantics and XSS-safe DOM updates."*
6. **Tool Showcase**: *"Walk through `POST /api/proxy/probe` (DataImpulse-only gate), `POST /api/instagram/safety-check`, `GET /api/tiktok/taxonomy`, and `GET /api/accounts`."*
7. **Live Demo**: *"Click **Probe DataImpulse** and **Reload** on the registry table, switching smoothly with Left/Right arrow keys between YouTube, Instagram, and TikTok tabs."*
8. **Technical Deep Dive**: *"Open `unified_suite/proxy_bridge.py` and `unified_suite/adapters/youtube_adapter.py`—highlight automatic detection of an already-running YouTube daemon (`:5055`) vs in-process fallback."*
9. **Business Value**: *"Teams save engineering hours, catch proxy quota HTTP 407 issues early, save residential GB via 144p optimization, and avoid noisy retries on hard platform limits."*
10. **Customization**: *"Adapters make it straightforward to plug in new Playwright workflows, swap JSON/CSV persistence for PostgreSQL, or protect the UI behind SSO/OAuth."*
11. **Closing**: *"Happy to map your current browser QA or telemetry pipelines and build a tailored unified dashboard + reliability layer around them."*
