# Kestrel Ops Unified Suite Showcase (`showcase/`)

Complete technical, architectural, demonstration, and commercial documentation for the **Kestrel Ops Unified Operations Control Plane (`unified_suite/`)**, unifying **YouTube**, **Instagram**, and **TikTok** automation, proxy diagnostics, safety gates, and telemetry under **one interface** (`http://127.0.0.1:5080`).

---

## Navigation Index

### Product & Problem Framing
- [PRODUCT_OVERVIEW.md](PRODUCT_OVERVIEW.md) — Non-technical executive overview, technical architecture summary, and verified repository inventory across all integrated projects.
- [BUSINESS_PROBLEM.md](BUSINESS_PROBLEM.md) — Operational challenges across fragmented automation tooling and how a single DataImpulse-backed control plane addresses them.

### Architecture & Diagrams
- [ARCHITECTURE.md](ARCHITECTURE.md) — Complete system design, DataImpulse-only networking, secret redaction guarantees, failure isolation, and scaling notes.
- [HLD.md](HLD.md) — High-Level Architecture with 5-part analysis for every major plane.
- [LLD.md](LLD.md) — Low-Level Architecture, module boundaries, import isolation, and route contracts.
- **Mermaid Diagrams (`diagrams/`)**:
  - [01_high_level_architecture.md](diagrams/01_high_level_architecture.md)
  - [02_low_level_architecture.md](diagrams/02_low_level_architecture.md)
  - [03_agent_workflow.md](diagrams/03_agent_workflow.md)
  - [04_tool_execution_flow.md](diagrams/04_tool_execution_flow.md)
  - [05_data_flow.md](diagrams/05_data_flow.md)
  - [06_api_and_recovery_sequence.md](diagrams/06_api_and_recovery_sequence.md)

### Tooling, Execution & Live Demo
- [TOOL_DOCUMENTATION.md](TOOL_DOCUMENTATION.md) — Complete breakdown of all REST endpoints, SSE streams, adapters, proxy/redaction tools, safety gates, and shared diagnostic engines with real JSON responses.
- [WORKFLOW_EXPLANATION.md](WORKFLOW_EXPLANATION.md) — Triggers, conditions, hard-stop gates, and recovery paths across YouTube, Instagram, and TikTok.
- [LIVE_DEMO.md](LIVE_DEMO.md) — End-to-end live demonstration walkthrough with captured HTTP responses and log outputs.

### Presentation, Sales & Operations
- [DEMO_PRESENTATION_SCRIPT.md](DEMO_PRESENTATION_SCRIPT.md) — 30s / 2m / 5m / 10m pitches and 11-step screen-share presenter script.
- [FREELANCING_STRATEGY.md](FREELANCING_STRATEGY.md) — Target buyer profiles, capability positioning, service packages, and ethical operational boundaries.
- [CLIENT_PITCH.md](CLIENT_PITCH.md) — GitHub, Portfolio, Upwork, Fiverr, LinkedIn, outreach DMs, and client proposal templates.
- [CUSTOMIZATION_GUIDE.md](CUSTOMIZATION_GUIDE.md) — Extending adapters, wiring PostgreSQL/Redis, authentication, and multi-tenant isolation.
- [DEPLOYMENT_GUIDE.md](DEPLOYMENT_GUIDE.md) — Clean startup, port layout (`5080` unified + `5050`/`5055` coexistence), and troubleshooting.
- [TESTING_REPORT.md](TESTING_REPORT.md) — Observed test results (`unified_suite`, `tiktok_shared`, HTTP probes, redaction verification) and audited gaps.

---

## Launch in One Command

```bash
cd kestrel-ops
./unified_suite/start_unified.sh
# Open http://127.0.0.1:5080
```
