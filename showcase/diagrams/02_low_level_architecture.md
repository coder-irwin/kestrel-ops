# Low-Level Module & Class Architecture

```mermaid
classDiagram
    class SuiteCoordinator {
        +float started_at
        +Queue event_queue
        +InstagramAdapter instagram
        +TikTokAdapter tiktok
        +YouTubeAdapter youtube
        +publish_event(platform, level, title, message, data)
        +get_overview(refresh_network) dict
        +get_unified_accounts(platform) list
        +probe_proxy(custom_proxy, country) dict
    }

    class YouTubeAdapter {
        +bool is_running
        +Event stop_requested
        +Dict stats
        +get_status() dict
        +get_history_summary() dict
        +get_recent_sessions(limit) list
        +start_campaign(payload) dict
        +stop_campaign() dict
    }

    class InstagramAdapter {
        +Dict _mods
        +get_status(use_cache) dict
        +run_safety_check() dict
        +open_browser(platform_key, browser_type, capture_har) dict
        +close_browser() dict
        +clear_profiles() dict
        +get_sanitized_accounts() list
        +test_mailbox(email, password, server, port) dict
    }

    class TikTokAdapter {
        +TikTokSharedConfig shared_cfg
        +DataImpulseProxyManager proxy_mgr
        +SharedRateLimiter rate_limiter
        +SessionManager session_mgr
        +get_status() dict
        +get_taxonomy() dict
        +get_sanitized_records() list
    }

    class ProxyBridge {
        +redact_proxy_url(proxy_url) str
        +mask_contact(value) str
        +sanitize_account_record(rec, platform) dict
        +validate_dataimpulse_proxy(proxy_url, country) dict
    }

    SuiteCoordinator --> YouTubeAdapter
    SuiteCoordinator --> InstagramAdapter
    SuiteCoordinator --> TikTokAdapter
    SuiteCoordinator --> ProxyBridge
    YouTubeAdapter --> ProxyBridge
    InstagramAdapter --> ProxyBridge
    TikTokAdapter --> ProxyBridge
```
