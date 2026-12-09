# System Architecture — Kestrel Ops Control Plane

Kestrel Ops Unified Suite connects existing heterogeneous automation repositories through a clean **Adapter + Coordinator + Sanitization Bridge** pattern without rewriting or breaking standalone tools.

See visual blueprints:
- [High-Level Architecture](diagrams/01_high_level_architecture.md)
- [Low-Level Class Diagram](diagrams/02_low_level_architecture.md)
- [Workflow & Safety Logic](diagrams/03_agent_workflow.md)
- [Error Classification Flow](diagrams/04_tool_execution_flow.md)
- [Data & Redaction Pipeline](diagrams/05_data_flow.md)
- [Web & SSE Sequence](diagrams/06_api_and_recovery_sequence.md)

---

## Key Architectural Guarantees

1. **Namespace & Runtime Isolation**:
   Because `yt_watch_engine`, `ig_ops_suite`, and `tiktok_shared` share overlapping filenames (`config.py`, `telemetry.py`, `rate_limiter.py`), adapters load `core.*` cleanly for Instagram, `tiktok_shared.*` package imports for TikTok, and explicitly scoped or HTTP-delegated calls (`http://127.0.0.1:5055`) for YouTube.
2. **Non-Blocking SSE Telemetry**:
   `SuiteCoordinator.publish_event()` writes structured JSON events onto a bounded (`maxsize=1000`) `queue.Queue` consumed by `GET /api/events` (`text/event-stream`), preventing slow browser threads from blocking UI rendering.
3. **Credential & PII Redaction by Default**:
   Every registry response (`GET /api/accounts`) passes through `sanitize_account_record()` in `unified_suite/proxy_bridge.py`, removing `password`, `email_password`, `otp`, cookies, and tokens while masking contacts (`al***r@example.com`, `***0101`).
4. **DataImpulse-Only Proxy Validation**:
   `validate_dataimpulse_proxy()` verifies `dataimpulse.com` hostnames cleanly before constructing sticky `sessid` URLs and running HTTP `api.ipify.org` probes with timeout handling and HTTP `407` quota guidance.
5. **Strict Security & Platform Boundaries**:
   Bound strictly to `127.0.0.1:5080` by default. Manual browser workflows stay passive and visibly headed, immediately respecting `CAPTCHA_REQUIRED` and `PLATFORM_ATTEMPT_LIMIT` hard stops without bypass logic.
