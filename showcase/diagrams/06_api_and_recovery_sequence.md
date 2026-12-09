# Unified Web Dashboard Request & SSE Sequence

```mermaid
sequenceDiagram
    actor Operator as Operator Browser
    participant UI as index.html + app.js
    participant API as unified_suite/app.py (:5080)
    participant Coord as SuiteCoordinator
    participant Sub as YT (:5055) / IG Core / TikTok Core

    Operator->>API: GET /
    API-->>Operator: 200 OK (4-Tab Accessible Dark Dashboard)

    par Initial Load & Live Stream
        UI->>API: GET /api/overview
        API->>Coord: get_overview()
        Coord->>Sub: Read YT stats, IG Safety Gate, TikTok snapshot
        Coord-->>API: Redacted JSON payload
        API-->>UI: 200 OK

        UI->>API: GET /api/events (EventSource SSE)
        API-->>UI: stream connected heartbeat
    end

    Operator->>UI: Click "Open TikTok Signup" (or "Start YT Campaign")
    UI->>API: POST /api/browser/open (or /api/youtube/campaign/start)
    API->>Coord: Dispatch to InstagramAdapter / YouTubeAdapter
    Coord->>Sub: Launch Playwright Chrome/Chromium via DataImpulse
    Sub-->>Coord: Status result + SSE event
    Coord-->>API: JSON response (credentials omitted)
    API-->>UI: 200 OK + live SSE line in Event Feed
```
