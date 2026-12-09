# 00 — Project Introduction

## Overview

This repository houses the **Kestrel Ops Multi-Platform Automation & Diagnostic Workspace**, anchored by the **Kestrel Ops Unified Operations Control Plane (`unified_suite/`)** running on `http://127.0.0.1:5080`.

Rather than forcing an engineer or operator to juggle separate dashboards and terminal scripts for each social platform, `unified_suite/` provides **one unified web UI, REST API, and Server-Sent Events (SSE) telemetry stream** coordinating three specialized Python Playwright suites:

1. **YouTube Suite (`yt_watch_engine/`)**: Concurrent headless/headed Playwright Chromium view workers with `144p` bandwidth optimization, human-cadence mouse/scroll emulation, proxy rotation support, and CSV/JSON session logging.
2. **Instagram Suite (`ig_ops_suite/` + `instagram_phone_webshare/`)**: Persistent Safety Gate risk scoring, isolated Chrome/Chromium/Edge/Brave/Firefox profile management, DataImpulse sticky proxy validation, MXroute IMAP OTP email verification, and sanitized account history.
3. **TikTok Diagnostic & Verification Core (`tiktok_shared/` + `poc_script_tiktok/` + `tiktok_phone_webshare/`)**: Observation-only diagnostic telemetry for manual signup troubleshooting, passive `/passport/` HTTP/DOM inspection, redacted HAR snapshots, 3-state circuit breakers, rate limiters, and a 15-category Error Taxonomy (`schema_version 2.0.0`).

---

## Core Design Principles

- **Adapter-Driven Unification**: All existing standalone servers (`5050` Instagram Suite, `5055` YouTube Bot) and CLI scripts continue operating independently; `unified_suite` integrates them cleanly without breaking legacy entrypoints.
- **DataImpulse Proxy Standardization**: Unified proxy verification (`POST /api/proxy/probe`) enforces DataImpulse residential gateways (`*.dataimpulse.com`) with sticky session formatting (`__cr.<country>;sessid.<id>`).
- **Zero-Secret Telemetry**: Passwords, email credentials, OTP codes, cookies, and proxy auth strings are scrubbed inside `unified_suite/proxy_bridge.py` before reaching any dashboard API or event feed.
- **Safety-First Compliance Boundaries**: On CAPTCHA gates, anti-bot verification prompts, HTTP `403`/`429` blocks, or `PLATFORM_ATTEMPT_LIMIT` signals, workflows stop or pause visibly for manual human handling rather than attempting bypasses.

---

## Target Audience for This Handover Package

- **Backend / Automation Engineers** inheriting, maintaining, or extending Python + Playwright workflows.
- **DevOps / Platform Engineers** deploying the unified Flask + Playwright stack on macOS, Linux, or Windows hosts.
- **QA & Technical Operators** launching controlled browser sessions, diagnosing DataImpulse proxy latency, and auditing execution logs.
