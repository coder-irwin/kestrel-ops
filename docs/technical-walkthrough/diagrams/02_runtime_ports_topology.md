# Runtime Port & Process Topology

```mermaid
flowchart TB
    subgraph Host["Local Host or Dedicated Server"]
        U["Unified Control Plane\nunified_suite/app.py\n127.0.0.1:5080"]
        Y["Standalone YouTube Bot (Optional)\nyt_watch_engine/app.py\n127.0.0.1:5055"]
        I["Standalone Instagram Backend (Optional)\nig_ops_suite/server.py\n127.0.0.1:5050"]
        PW["Playwright Chrome / Chromium\nIsolated Profile Directories"]
    end

    EXT_DI["DataImpulse Gateway\ngw.dataimpulse.com:823"]
    EXT_IP["api.ipify.org\n(Egress IP Verification)"]
    EXT_IMAP["MXroute IMAP\ntuesday.mxrouting.net:993"]

    U -->|"HTTP probe / delegate if active"| Y
    U -->|"Direct core imports"| I
    U -->|"Launches isolated contexts"| PW
    U -->|"POST /api/proxy/probe"| EXT_DI --> EXT_IP
    U -->|"POST /api/instagram/test-mailbox"| EXT_IMAP
    PW -->|"Routed traffic"| EXT_DI
```
