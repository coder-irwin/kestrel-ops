# Multi-Platform Execution & Safety Decision Workflow

```mermaid
flowchart TD
    REQ(["Operator Action in Unified UI (:5080)"]) --> KIND{"Selected Workflow"}

    KIND -->|"DataImpulse Probe"| PX["validate_dataimpulse_proxy()"]
    PX --> HOSTCHK{"Host contains dataimpulse.com?"}
    HOSTCHK -->|"No"| REJ["Return 502 Unsupported Provider"]
    HOSTCHK -->|"Yes"| EGRESS["HTTP Probe api.ipify.org via Sticky SessID"]
    EGRESS --> MASK["Redact Credentials & Publish SSE"]

    KIND -->|"YouTube Campaign"| YTCHK{"Standalone Daemon\n:5055 Active?"}
    YTCHK -->|"Yes"| FWD["Forward /api/campaign/start to :5055"]
    YTCHK -->|"No"| INPROC["Run asyncio + Semaphore(concurrency) In-Process\n144p Player + CSV/JSON SessionTracker"]

    KIND -->|"Manual Browser Launch"| BR["InstagramAdapter.open_browser()"]
    BR --> SG{"Safety Gate Tier\n!= STOP & Proxy OK?"}
    SG -->|"Yes"| PLAY["Launch Isolated Playwright Chrome/Chromium\n+ Optional HAR Redaction"]
    SG -->|"No"| BLOCK["Block Launch cleanly & Surface Diagnostics"]

    KIND -->|"TikTok Diagnostics"| TT["Read tiktok_shared Telemetry,\nCircuit Breaker State & Error Taxonomy (15 classes)"]
    TT --> STOPCHECK{"PLATFORM_ATTEMPT_LIMIT or\nHTTP 403/429 / CAPTCHA?"}
    STOPCHECK -->|"Yes"| HARD["Hard Stop & Cooldown / Manual Handoff"]
    STOPCHECK -->|"No"| OBS["Stream Sanitized Snapshot"]
```
