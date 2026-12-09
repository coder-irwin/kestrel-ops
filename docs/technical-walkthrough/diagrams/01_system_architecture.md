# System Architecture Diagram

```mermaid
flowchart LR
    subgraph Client["Operator Browser (:5080)"]
        UI["4-Tab Dashboard (index.html + app.js)\nOverview | YouTube | Instagram | TikTok"]
        SSE["EventSource (/api/events)"]
    end

    subgraph ControlPlane["Kestrel Ops Unified Suite (unified_suite/)"]
        APP["Flask HTTP Server (app.py)"]
        COORD["SuiteCoordinator (orchestrator.py)"]
        PRX["DataImpulse & Redaction Bridge\n(proxy_bridge.py)"]
    end

    subgraph Adapters["Isolated Platform Adapters"]
        YT_AD["YouTubeAdapter"]
        IG_AD["InstagramAdapter"]
        TT_AD["TikTokAdapter"]
    end

    subgraph Subprojects["Workspace Subsystems"]
        YT_SUB["yt_watch_engine (:5055)\nview_worker, session_tracker, results/"]
        IG_SUB["ig_ops_suite (:5050)\nsafety_gate, browser_manager, network, mxroute"]
        TT_SUB["tiktok_shared\nerror_classifier, circuit_breaker, rate_limiter"]
        DAT_SUB["Sanitized Account Logs\ninstagram_phone_webshare / tiktok_phone_webshare / poc_script_tiktok"]
    end

    UI --> APP
    APP --> SSE
    APP --> COORD
    COORD --> PRX
    COORD --> YT_AD & IG_AD & TT_AD
    YT_AD --> YT_SUB
    IG_AD --> IG_SUB & DAT_SUB
    TT_AD --> TT_SUB & IG_SUB & DAT_SUB
```
