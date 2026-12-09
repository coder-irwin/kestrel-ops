# 09 — Application Startup, Shutdown & Recovery

## 1. Starting the Unified Control Plane

### Foreground Startup (Development / Screen-Sharing)
- **Working Directory**: `kestrel-ops`
- **Command**:
  ```bash
  ./unified_suite/start_unified.sh
  ```
- **Expected Output**:
  ```text
  Starting Kestrel Ops Control Plane on http://127.0.0.1:5080 ...
  ====================================================================
    KESTREL OPS CONTROL PLANE (YouTube • Instagram • TikTok)
    Dashboard URL : http://127.0.0.1:5080
    Proxy Policy  : DataImpulse Residential Only
  ====================================================================
   * Serving Flask app 'app'
   * Debug mode: off
  ```

### Background Startup (Linux / macOS Daemon)
```bash
cd kestrel-ops
nohup .venv/bin/python unified_suite/app.py > unified_suite/runtime.log 2>&1 &
echo $! > unified_suite/unified.pid
```

---

## 2. Health Verification Immediately After Startup

```bash
curl -s http://127.0.0.1:5080/health
```
Expect `200 OK` with `"healthy": true` and status keys for `youtube`, `instagram`, and `tiktok`.

---

## 3. Running Optional Standalone Subsystems Alongside `:5080`

- **Instagram Standalone CLI** (`ig_ops_suite/`):
  ```bash
  cd ig_ops_suite
  ./instagram start      # Starts :5050
  ./instagram doctor     # Runs full runtime, Playwright & proxy check
  ./instagram stop
  ```
- **YouTube Standalone Daemon** (`yt_watch_engine/`):
  ```bash
  cd yt_watch_engine
  ../.venv/bin/python app.py   # Starts :5055; Unified Suite detects & bridges to it automatically
  ```

---

## 4. Clean Shutdown & Restart Procedures

1. **Foreground**: Press `Ctrl+C` cleanly in the terminal (or close any open manual Playwright browser via UI **Close Browser** / `POST /api/browser/close` first).
2. **Background PID**:
   ```bash
   kill "$(cat unified_suite/unified.pid)" && rm -f unified_suite/unified.pid
   ```
3. **Recovery From Corrupted Browser Profiles / Stale Safety Gate**:
   Click **Clear Profiles & Reset Telemetry** in the **Instagram Suite** tab (or `POST /api/browser/clear`) to wipe stale cookies/locks and re-evaluate `InstagramSafetyGate` cleanly.
