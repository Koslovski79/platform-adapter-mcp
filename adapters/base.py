"""
platform-adapter-mcp — Base Platform Adapter
================================
Abstract base class that all platform adapters implement.
Provides a unified interface across HackerOne, Bugcrowd, Intigriti, etc.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from enum import Enum


class PlatformType(Enum):
    TRADITIONAL = "traditional"
    WEB3 = "web3"
    HYBRID = "hybrid"
    CONTEST = "contest"
    DIRECT_VRP = "direct_vrp"


@dataclass
class Program:
    """Unified program representation across all platforms."""
    platform: str               # e.g. "hackerone"
    platform_id: str            # Platform-specific ID
    name: str                   # Program name
    url: str                    # Program URL
    status: str                 # open, paused, private, etc.
    program_type: str           # bug_bounty, vdp, contest, etc.
    payout_min: Optional[float] = None
    payout_max: Optional[float] = None
    currency: str = "USD"
    scope_count: int = 0
    launch_date: Optional[str] = None
    last_updated: Optional[str] = None
    tags: list = field(default_factory=list)
    description: str = ""
    raw: dict = field(default_factory=dict)  # Original API response


@dataclass
class ScopeAsset:
    """An in-scope target asset (domain, endpoint, app, etc.)."""
    platform: str
    program_id: str
    asset_type: str          # URL, IP, APP_STORE, GOOGLE_PLAY, SOURCE_CODE, etc.
    asset_identifier: str    # The actual domain/IP/URL/app name
    instruction: str = ""    # Special instructions for testing
    eligible_for_bounty: bool = True
    max_severity: str = ""   # If capped
    raw: dict = field(default_factory=dict)


@dataclass
class Brief:
    """A program's brief/rules — what's in scope, out of scope, etc."""
    platform: str
    program_id: str
    in_scope: list = field(default_factory=list)      # List of ScopeAsset
    out_of_scope: list = field(default_factory=list)   # List of ScopeAsset
    rules: list = field(default_factory=list)          # List of rule strings
    rewards: dict = field(default_factory=dict)        # severity → payout range
    requires_jailbroken: bool = False
    requires_safe_harbor: bool = False
    raw: dict = field(default_factory=dict)


class BaseAdapter(ABC):
    """
    Abstract base for all platform adapters.
    Each platform (HackerOne, Bugcrowd, etc.) implements this interface.
    """

    def __init__(self, config: dict):
        self.config = config
        self.platform_name: str = ""
        self.platform_type: PlatformType = PlatformType.TRADITIONAL
        self._session = None

    @abstractmethod
    def authenticate(self) -> bool:
        """Set up auth. Return True if credentials are valid."""
        pass

    @abstractmethod
    def list_programs(
        self,
        limit: int = 25,
        offset: int = 0,
        status: str = "open",
        search: Optional[str] = None,
    ) -> list[Program]:
        """List programs on this platform."""
        pass

    @abstractmethod
    def get_program(self, program_id: str) -> Optional[Program]:
        """Get details for a specific program."""
        pass

    @abstractmethod
    def get_scope(self, program_id: str) -> Optional[Brief]:
        """Get the scope/brief for a program."""
        pass

    def is_configured(self) -> bool:
        """Check if credentials are configured."""
        return bool(self.config)

    def _make_request(
        self,
        method: str,
        url: str,
        headers: Optional[dict] = None,
        params: Optional[dict] = None,
        json_data: Optional[dict] = None,
        timeout: int = 30,
    ) -> Optional[dict]:
        """Helper for making HTTP requests. Override for custom behavior."""
        import requests

        if self._session is None:
            self._session = requests.Session()

        try:
            resp = self._session.request(
                method=method,
                url=url,
                headers=headers or {},
                params=params,
                json=json_data,
                timeout=timeout,
            )
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            import logging
            logging.getLogger(__name__).error(f"Request failed [{self.platform_name}]: {e}")
            return None
