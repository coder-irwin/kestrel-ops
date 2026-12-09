#!/usr/bin/env python3
"""YouTube Player Controller and Bandwidth Optimization Engine.

Handles:
- Cookie consent and dialog dismissal across international residential IP geolocations
- HTML5 player initialization and playback state verification
- Dynamic quality reduction to 'tiny' (144p) to reduce residential proxy bandwidth by ~88%
- Playback telemetry and heartbeat verification
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional
from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

logger = logging.getLogger("player_controller")


class YouTubePlayerController:
    """Controls the YouTube HTML5 player via DOM and internal Player APIs."""

    def __init__(self, page: Page):
        self.page = page

    async def handle_consent_and_modals(self) -> bool:
        """Dismisses Google/YouTube cookie consent modals common in European and international residential IPs."""
        consent_selectors = [
            # European / International consent dialog buttons
            "button[aria-label*='Accept all']",
            "button[aria-label*='Accept the use of cookies']",
            "button:has-text('Accept all')",
            "button:has-text('I agree')",
            "button:has-text('Agree')",
            "form[action*='consent'] button",
            "yt-button-renderer:has-text('Accept all') button",
            # YouTube sign-in promo dismissals
            "ytd-button-renderer:has-text('No thanks') button",
            "yt-button-renderer:has-text('Dismiss') button",
            "button[aria-label='Dismiss']",
            "tp-yt-paper-button:has-text('Dismiss')",
        ]

        for selector in consent_selectors:
            try:
                elem = self.page.locator(selector).first
                if await elem.is_visible(timeout=1500):
                    await elem.click(timeout=2000)
                    logger.info("Dismissed modal via selector: %s", selector)
                    await self.page.wait_for_timeout(800)
                    return True
            except Exception:
                continue
        return False

    async def check_bot_verification_gate(self) -> bool:
        """Checks if YouTube presented an anti-bot verification challenge."""
        try:
            return await self.page.evaluate("""() => {
                const text = document.body ? document.body.innerText : '';
                return text.includes("confirm you're not a bot") || 
                       text.includes("confirm you’re not a bot") ||
                       text.includes("Sign in to confirm you're not a bot") ||
                       text.includes("Sign in to confirm you’re not a bot") ||
                       text.includes("This helps protect our community");
            }""")
        except Exception:
            return False

    async def check_and_recover_from_error(self) -> bool:
        """Detects and resolves YouTube playback errors ('An error has occurred', 'Tap to retry', etc.)."""
        try:
            has_error = await self.page.evaluate("""() => {
                const err = document.querySelector('.ytp-error, .ytp-error-content, ytd-player-error-message-renderer');
                if (err && (err.offsetParent !== null || err.clientHeight > 0)) {
                    return true;
                }
                const bodyText = document.body ? document.body.innerText : '';
                return bodyText.includes('Playback error') || bodyText.includes('An error has occurred') || bodyText.includes('Tap to retry') || bodyText.includes('Troubleshoot YouTube video errors');
            }""")

            if has_error:
                logger.warning("Detected YouTube playback error screen. Attempting recovery...")
                # 1. Try clicking 'Tap to retry' or player error button
                retry_selectors = [
                    ".ytp-error-content button",
                    "button:has-text('retry')",
                    "button:has-text('Retry')",
                    ".ytp-play-button",
                    ".ytp-error",
                ]
                for sel in retry_selectors:
                    try:
                        elem = self.page.locator(sel).first
                        if await elem.is_visible(timeout=1000):
                            await elem.click(timeout=1500)
                            await self.page.wait_for_timeout(2000)
                            break
                    except Exception:
                        continue

                # 2. Check if error is cleared and video is playing
                is_recovering = await self.page.evaluate("""() => {
                    const v = document.querySelector('video');
                    return v && !v.paused && v.currentTime > 0;
                }""")
                if is_recovering:
                    logger.info("Successfully recovered from video error via retry click.")
                    return True

                # 3. Reload page to cleanly bypass and clear the error
                logger.info("Refreshing page to bypass YouTube playback error...")
                await self.page.reload(wait_until="commit", timeout=30000)
                await self.page.wait_for_timeout(2500)
                await self.handle_consent_and_modals()
                await self.ensure_playback_started()
                return True
        except Exception as e:
            logger.debug("Playback error recovery check: %s", e)
        return False

    async def ensure_playback_started(self) -> bool:
        """Ensures the video is actively playing and not paused, resolving any error screens."""
        try:
            # Check and clear error screen if present
            await self.check_and_recover_from_error()

            # First attempt: Check HTML5 video element directly
            is_playing = await self.page.evaluate("""() => {
                const v = document.querySelector('video');
                if (!v) return false;
                if (v.paused) {
                    v.play().catch(() => {});
                }
                return !v.paused;
            }""")
            
            if is_playing:
                return True

            # If still not playing, try clicking the big play button or player overlay
            play_btn = self.page.locator(".ytp-play-button, button.ytp-large-play-button").first
            if await play_btn.is_visible(timeout=2000):
                await play_btn.click(timeout=2000)
                await self.page.wait_for_timeout(1000)

            # Check if an error appeared after clicking play
            await self.check_and_recover_from_error()

            # Check again
            return await self.page.evaluate("""() => {
                const v = document.querySelector('video');
                return v ? !v.paused : false;
            }""")
        except Exception as e:
            logger.debug("Playback start check: %s", e)
            return False

    async def optimize_bandwidth_144p(self) -> bool:
        """Forces video playback quality to 144p (tiny) via internal player API.
        
        Saves ~88% of residential proxy bandwidth by streaming audio + lowest DASH chunk size.
        """
        try:
            success = await self.page.evaluate("""() => {
                const player = document.getElementById('movie_player') || document.querySelector('.html5-video-player');
                if (player) {
                    // Try internal YouTube player API methods
                    if (typeof player.setPlaybackQualityRange === 'function') {
                        player.setPlaybackQualityRange('tiny', 'tiny');
                    }
                    if (typeof player.setPlaybackQuality === 'function') {
                        player.setPlaybackQuality('tiny');
                    }
                    return true;
                }
                return false;
            }""")
            if success:
                logger.info("Optimized video stream to 144p (tiny) to conserve proxy bandwidth.")
                return True
        except Exception as e:
            logger.debug("144p optimization evaluation: %s", e)
        return False

    async def set_playback_rate(self, rate: float = 2.0) -> bool:
        """Sets the video playback rate (e.g. 2.0 for 2x speed) via HTML5 video element and YouTube Player API."""
        try:
            success = await self.page.evaluate("""(r) => {
                const v = document.querySelector('video');
                if (v) {
                    v.playbackRate = r;
                    v.defaultPlaybackRate = r;
                }
                const player = document.getElementById('movie_player') || document.querySelector('.html5-video-player');
                if (player && typeof player.setPlaybackRate === 'function') {
                    player.setPlaybackRate(r);
                }
                return v ? (v.playbackRate === r || Math.abs(v.playbackRate - r) < 0.1) : false;
            }""", rate)
            if success:
                logger.info("Configured video playback speed to %sx.", rate)
                return True
        except Exception as e:
            logger.debug("Playback rate setting error: %s", e)
        return False

    async def mute_player(self) -> None:
        """Mutes video audio to avoid unwanted sound output during automation."""
        try:
            await self.page.evaluate("""() => {
                const v = document.querySelector('video');
                if (v) v.muted = true;
                const player = document.getElementById('movie_player');
                if (player && typeof player.mute === 'function') {
                    player.mute();
                }
            }""")
        except Exception:
            pass

    async def get_playback_stats(self) -> Dict[str, Any]:
        """Reads real-time HTML5 video telemetry from the DOM."""
        try:
            return await self.page.evaluate("""() => {
                const v = document.querySelector('video');
                const player = document.getElementById('movie_player');
                if (!v) {
                    return { found: false };
                }
                return {
                    found: true,
                    currentTime: Math.round(v.currentTime * 10) / 10,
                    duration: Math.round(v.duration * 10) / 10,
                    paused: v.paused,
                    ended: v.ended,
                    muted: v.muted,
                    playbackRate: v.playbackRate || 1.0,
                    quality: (player && typeof player.getPlaybackQuality === 'function') ? player.getPlaybackQuality() : 'unknown',
                    buffered: v.buffered.length > 0 ? Math.round(v.buffered.end(v.buffered.length - 1) * 10) / 10 : 0
                };
            }""")
        except Exception as e:
            return {"found": False, "error": str(e)}
