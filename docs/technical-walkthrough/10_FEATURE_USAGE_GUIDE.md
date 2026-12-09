# 10 — Feature Usage Guide (Step-by-Step Operations)

Open `http://127.0.0.1:5080` after starting the server. Navigate between the 4 tabs by clicking or pressing `ArrowLeft`/`ArrowRight`/`Home`/`End`.

---

## Feature 1: Overview, DataImpulse Probe & Live Event Feed (`Overview & Registry` Tab)
1. **Verify Service Pills (Top Bar)**: Confirm green `Online`, `DataImpulse: <Exit IP>`, and `Browser: Idle`.
2. **Test Proxy Connectivity**: Leave the input blank (to probe `.env` defaults) or enter a DataImpulse URL -> click **Probe DataImpulse**. Inspect exit IP and latency inside feedback + the **Live Cross-Platform Event Feed (SSE)**.
3. **Inspect Multi-Platform History**: Use the dropdown (`All Platforms`, `YouTube`, `Instagram`, `TikTok`) and **Reload** to view masked contacts/targets, statuses, and exit IPs.

## Feature 2: Launching Visible Manual Browsers (`Overview` / `Instagram` / `TikTok` Tabs)
1. Select `Playwright Chromium (Bundled)` or `Official Google Chrome`.
2. Click **Open Instagram Signup**, **Open TikTok Signup**, or **Verify Proxy IP**.
3. Wait for the visible browser window to appear. Interact manually inside the window (enter credentials or solve CAPTCHA directly). Click **Close Browser** when finished.

## Feature 3: YouTube Campaign Automation (`YouTube Suite` Tab)
1. Enter `Target YouTube URL`, `Target Views`, `Concurrency` (`1–20`), watch duration (`Min >= 30s`), and `Playback Speed` (`1.0x / 1.5x / 2.0x`).
2. Keep **Force 144p** checked to minimize residential proxy GB consumption.
3. Click **Start YouTube Campaign** -> watch progress update (`Active Progress`, `Live Cross-Platform Event Feed`) -> click **Stop Campaign** anytime for graceful worker shutdown after active sessions finish.

## Feature 4: Instagram Safety Gate & MXroute Mailbox Check (`Instagram Suite` Tab)
1. Click **Re-Assess Safety Gate** to trigger a fresh proxy & crash-history evaluation (`LOW RISK`, `CAUTION`, or `STOP`).
2. To verify email OTP readiness before signup runs, enter `IMAP Host` (`tuesday.mxrouting.net`), `Mailbox Email`, and `Mailbox Password`, then click **Test Mailbox Connection**.

## Feature 5: TikTok Passive Diagnostics & Error Taxonomy (`TikTok Diagnostics` Tab)
1. Optionally tick **Capture redacted HAR diagnostics**, then click **Open TikTok Signup**.
2. Monitor **HTTP Distribution** and **Cooldown / Circuit Breaker** status while inspecting all 15 deterministic failure rules in the **Centralized Error Taxonomy** table.
