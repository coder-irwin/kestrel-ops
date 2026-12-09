# YouTube Campaign Bridge & Fallback Flow

```mermaid
flowchart TD
    START(["POST /api/youtube/campaign/start"]) --> CHK{"GET http://127.0.0.1:5055/api/status\nresponds 200 OK?"}
    CHK -->|"Yes (Standalone Daemon Running)"| FWD["POST forward payload to :5055\nPublish SSE 'Campaign Delegated'"]
    CHK -->|"No (Standalone Offline)"| VAL["Validate url, target_views, concurrency (1..20),\nwatch bounds (30s+), playback_rate, 144p flag"]
    VAL --> THREAD["Spawn background thread -> asyncio loop\nwith asyncio.Semaphore(concurrency)"]
    THREAD --> WORK["yt_watch_engine.view_worker.run_single_view()"]
    WORK --> CHAL{"Anti-bot challenge\nvisible?"}
    CHAL -->|"Yes"| STOP_W["Stop session cleanly & log incomplete"]
    CHAL -->|"No"| LOG["SessionTracker writes\nview_sessions_log.csv + session_summary.json"]
```
