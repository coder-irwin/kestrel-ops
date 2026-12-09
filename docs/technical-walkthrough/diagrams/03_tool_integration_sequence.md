# Tool & Integration Sequence Diagram

```mermaid
sequenceDiagram
    actor Dev as Developer / Operator
    participant Flask as unified_suite/app.py (:5080)
    participant Coord as SuiteCoordinator
    participant Bridge as proxy_bridge.py
    participant Adapter as YT / IG / TT Adapter
    participant Ext as DataImpulse / Playwright / IMAP

    Dev->>Flask: POST /api/proxy/probe
    Flask->>Coord: probe_proxy(custom_proxy, country)
    Coord->>Bridge: validate_dataimpulse_proxy()
    Bridge->>Ext: GET http://api.ipify.org via sticky sessid
    Ext-->>Bridge: Exit IP + latency (or HTTP 407)
    Bridge-->>Coord: Redacted result (creds masked)
    Coord-->>Dev: 200 OK JSON + SSE event

    Dev->>Flask: POST /api/browser/open
    Flask->>Adapter: instagram.open_browser(platform, browser)
    Adapter->>Ext: Launch Playwright Chrome/Chromium
    Ext-->>Adapter: Visible isolated window active
    Adapter-->>Dev: 200 OK JSON + SSE event
```
