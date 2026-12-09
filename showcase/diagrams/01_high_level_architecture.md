# High-Level Architecture Diagram — Kestrel Ops Control Plane

```mermaid
flowchart LR
    subgraph UI["Single Web Interface (http://127.0.0.1:5080)"]
        T1["Overview & Unified Registry"]
        T2["YouTube Suite Tab"]
        T3["Instagram Suite Tab"]
        T4["TikTok Diagnostics Tab"]
        SSE["Live EventSource Stream (/api/events)"]
    end

    subgraph Control["Unified Control Plane (unified_suite/)"]
        APP["Flask Server (unified_suite/app.py)"]
        COORD["SuiteCoordinator (orchestrator.py)"]
        PRX["DataImpulse Proxy & Redaction Bridge\n(proxy_bridge.py)"]
    end

    subgraph Adapters["Platform Adapter Layer"]
        AYT["YouTubeAdapter\n(youtube_adapter.py)"]
        AIG["InstagramAdapter\n(instagram_adapter.py)"]
        ATT["TikTokAdapter\n(tiktok_adapter.py)"]
    end

    subgraph Subsystems["Existing Standalone Subsystems"]
        SYT["yt_watch_engine\n(:5055 daemon or in-process + results/)"]
        SIG["ig_ops_suite/core/\n(safety_gate, browser_manager, network, telemetry)"]
        STT["tiktok_shared\n(config, error_classifier, rate_limiter, telemetry)"]
        DATA["Sanitized Account JSON Logs\n(created_accounts, phone & poc records)"]
    end

    UI --> APP
    APP --> COORD
    COORD --> PRX
    COORD --> AYT
    COORD --> AIG
    COORD --> ATT

    AYT --> SYT
    AIG --> SIG
    AIG --> DATA
    ATT --> STT
    ATT --> SIG
    ATT --> DATA
```
