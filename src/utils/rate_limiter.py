"""
Intelligent Rate Limiting System for Government Data Scraping

Provides adaptive rate limiting to respect government website policies
and prevent IP blocking while maintaining efficient data collection.
"""
import time
import random
from datetime import datetime, timedelta
from typing import Dict, Any, Optional
from dataclasses import dataclass
from enum import Enum
import asyncio
from src.utils.logging import get_logger

log = get_logger("rate_limiter")

class RateLimitTier(Enum):
    """Rate limiting tiers based on website sensitivity."""
    LOW = "low"      # Basic rate limiting
    MEDIUM = "medium"  # Moderate rate limiting
    HIGH = "high"    # Strict rate limiting for government sites

@dataclass
class RateLimitConfig:
    """Configuration for rate limiting."""
    requests_per_minute: int
    burst_limit: int
    cooldown_seconds: int
    jitter_range: tuple = (0.1, 1.0)  # Random delay variation

class AdaptiveRateLimiter:
    """
    Adaptive rate limiter that adjusts based on response patterns
    and implements intelligent backoff strategies.
    """

    def __init__(self):
        self.configs = {
            RateLimitTier.LOW: RateLimitConfig(
                requests_per_minute=30,
                burst_limit=5,
                cooldown_seconds=2
            ),
            RateLimitTier.MEDIUM: RateLimitConfig(
                requests_per_minute=15,
                burst_limit=3,
                cooldown_seconds=5
            ),
            RateLimitTier.HIGH: RateLimitConfig(
                requests_per_minute=6,
                burst_limit=2,
                cooldown_seconds=10
            )
        }

        # Tracking state
        self.request_history: Dict[str, list] = {}
        self.backoff_until: Optional[datetime] = None
        self.consecutive_failures = 0

        log.info("⏱️ Adaptive rate limiter initialized")

    def wait_if_needed(self, tier: RateLimitTier, domain: str) -> None:
        """
        Wait if necessary to respect rate limits.

        Args:
            tier: Rate limiting tier for this request
            domain: Domain being accessed (for per-domain tracking)
        """
        config = self.configs[tier]

        # Check if we're in backoff mode
        if self.backoff_until and datetime.now() < self.backoff_until:
            remaining = (self.backoff_until - datetime.now()).total_seconds()
            log.warning(f"⏳ Backoff active for {domain}, waiting {remaining:.1f}s")
            time.sleep(remaining)
            return

        # Get request history for this domain
        history = self.request_history.get(domain, [])

        # Clean old requests (older than 1 minute)
        cutoff = datetime.now() - timedelta(minutes=1)
        recent_requests = [req_time for req_time in history if req_time > cutoff]

        # Check rate limits
        if len(recent_requests) >= config.requests_per_minute:
            # Rate limit exceeded, wait until next minute window
            oldest_recent = min(recent_requests)
            wait_time = 60 - (datetime.now() - oldest_recent).total_seconds()
            wait_time = max(wait_time, config.cooldown_seconds)

            log.info(f"⏳ Rate limit reached for {domain}, waiting {wait_time:.1f}s")
            time.sleep(wait_time)

        elif len(recent_requests) >= config.burst_limit:
            # Burst limit exceeded, add cooldown
            wait_time = config.cooldown_seconds + random.uniform(*config.jitter_range)
            log.debug(f"💨 Burst limit reached for {domain}, waiting {wait_time:.1f}s")
            time.sleep(wait_time)

        # Record this request
        now = datetime.now()
        self.request_history[domain] = recent_requests + [now]

    def handle_failure(self, domain: str, status_code: Optional[int] = None) -> None:
        """
        Handle request failures and implement backoff strategies.

        Args:
            domain: Domain that failed
            status_code: HTTP status code if available
        """
        self.consecutive_failures += 1

        # Determine backoff duration based on failure pattern
        if status_code in [429, 503]:  # Rate limited or service unavailable
            backoff_minutes = min(2 ** self.consecutive_failures, 60)  # Exponential backoff, max 1 hour
            self.backoff_until = datetime.now() + timedelta(minutes=backoff_minutes)
            log.warning(f"🚫 Rate limited by {domain} ({status_code}), backing off for {backoff_minutes} minutes")

        elif status_code in [403, 401]:  # Forbidden or unauthorized
            backoff_minutes = 30  # Longer backoff for auth issues
            self.backoff_until = datetime.now() + timedelta(minutes=backoff_minutes)
            log.error(f"🚫 Access denied by {domain} ({status_code}), backing off for {backoff_minutes} minutes")

        else:
            # General failure, shorter backoff
            backoff_seconds = min(30 * self.consecutive_failures, 300)  # Max 5 minutes
            self.backoff_until = datetime.now() + timedelta(seconds=backoff_seconds)
            log.warning(f"❌ Request failed for {domain} ({status_code}), backing off for {backoff_seconds}s")

    def handle_success(self, domain: str) -> None:
        """
        Handle successful requests and reset failure counters.

        Args:
            domain: Domain that succeeded
        """
        if self.consecutive_failures > 0:
            log.info(f"✅ Request succeeded for {domain}, resetting failure counter")
            self.consecutive_failures = 0

        # Clear backoff if we have consecutive successes
        if self.backoff_until:
            self.backoff_until = None

    def get_status(self) -> Dict[str, Any]:
        """
        Get current rate limiter status.

        Returns:
            Dict: Status information
        """
        return {
            'backoff_active': self.backoff_until is not None,
            'backoff_until': self.backoff_until.isoformat() if self.backoff_until else None,
            'consecutive_failures': self.consecutive_failures,
            'domains_tracked': len(self.request_history),
            'total_requests_tracked': sum(len(history) for history in self.request_history.values())
        }

# Global rate limiter instance
_rate_limiter_instance = None

def get_rate_limiter() -> AdaptiveRateLimiter:
    """Get the global rate limiter instance."""
    global _rate_limiter_instance
    if _rate_limiter_instance is None:
        _rate_limiter_instance = AdaptiveRateLimiter()
    return _rate_limiter_instance

# Convenience functions for common use cases
def wait_for_government_request(domain: str) -> None:
    """Wait before making a government website request."""
    limiter = get_rate_limiter()
    limiter.wait_if_needed(RateLimitTier.HIGH, domain)

def wait_for_api_request(domain: str) -> None:
    """Wait before making an API request."""
    limiter = get_rate_limiter()
    limiter.wait_if_needed(RateLimitTier.MEDIUM, domain)

def wait_for_general_request(domain: str) -> None:
    """Wait before making a general web request."""
    limiter = get_rate_limiter()
    limiter.wait_if_needed(RateLimitTier.LOW, domain)

def handle_request_failure(domain: str, status_code: Optional[int] = None) -> None:
    """Handle a failed request."""
    limiter = get_rate_limiter()
    limiter.handle_failure(domain, status_code)

def handle_request_success(domain: str) -> None:
    """Handle a successful request."""
    limiter = get_rate_limiter()
    limiter.handle_success(domain)
