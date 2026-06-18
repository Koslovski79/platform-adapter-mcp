"""
platform-adapter-mcp — HackerOne Adapter
============================
REST API v1 + GraphQL for HackerOne.
Auth: API token (username + token in Basic Auth).
Docs: https://api.hackerone.com
"""

import base64
import logging
from typing import Optional

from .base import BaseAdapter, PlatformType, Program, ScopeAsset, Brief

logger = logging.getLogger(__name__)

BASE_URL = "https://api.hackerone.com/v1"


class HackerOneAdapter(BaseAdapter):

    def __init__(self, config: dict):
        super().__init__(config)
        self.platform_name = "hackerone"
        self.platform_type = PlatformType.TRADITIONAL
        self._auth_headers = {}

    def authenticate(self) -> bool:
        username = self.config.get("username", "")
        token = self.config.get("api_token", "")
        if not username or not token:
            logger.warning("HackerOne: missing username or api_token")
            return False

        encoded = base64.b64encode(f"{username}:{token}".encode()).decode()
        self._auth_headers = {
            "Authorization": f"Basic {encoded}",
            "Accept": "application/json",
        }

        # Test auth — try /me first, fall back to /hackers/programs
        data = self._make_request("GET", f"{BASE_URL}/me", headers=self._auth_headers)
        if data and "data" in data:
            username = data.get("data", {}).get("attributes", {}).get("username", "?")
            logger.info(f"HackerOne: authenticated as {username}")
            return True

        # /me may not be available for all token types — try programs endpoint
        data = self._make_request(
            "GET", f"{BASE_URL}/hackers/programs",
            headers=self._auth_headers, params={"page[size]": 1}
        )
        if data and "data" in data:
            logger.info("HackerOne: authenticated (programs endpoint)")
            return True
        return False

    def list_programs(
        self,
        limit: int = 25,
        offset: int = 0,
        status: str = "open",
        search: Optional[str] = None,
    ) -> list[Program]:
        params = {
            "page[size]": limit,
            "page[number]": (offset // limit) + 1,
        }

        # Filter by handle/name if search provided
        if search:
            params["filter[name]"] = search

        data = self._make_request(
            "GET",
            f"{BASE_URL}/hackers/programs",
            headers=self._auth_headers,
            params=params,
        )

        if not data or "data" not in data:
            return []

        # HackerOne uses "public_mode" / "paused" / "disabled" for state
        # Map common status filters to HackerOne values
        status_map = {"open": "public_mode", "paused": "paused", "all": None}
        filter_state = status_map.get(status)

        programs = []
        for item in data["data"]:
            attrs = item.get("attributes", {})
            state = attrs.get("state", "")
            if filter_state and state != filter_state:
                continue

            programs.append(Program(
                platform="hackerone",
                platform_id=item.get("id", ""),
                name=attrs.get("name", attrs.get("handle", "")),
                url=f"https://hackerone.com/{attrs.get('handle', '')}",
                status=state,
                program_type=attrs.get("submission_state", "bug_bounty"),
                payout_min=self._parse_currency(attrs.get("minimum_bounty")),
                payout_max=self._parse_currency(attrs.get("maximum_bounty")),
                currency="USD",
                launch_date=attrs.get("started_accepting_at"),
                last_updated=attrs.get("updated_at"),
                description=attrs.get("description", "")[:200],
                raw=item,
            ))

        return programs

    def get_program(self, program_id: str) -> Optional[Program]:
        data = self._make_request(
            "GET",
            f"{BASE_URL}/hackers/programs/{program_id}",
            headers=self._auth_headers,
        )
        if not data or "data" not in data:
            return None

        item = data["data"]
        attrs = item.get("attributes", {})
        return Program(
            platform="hackerone",
            platform_id=item.get("id", ""),
            name=attrs.get("name", attrs.get("handle", "")),
            url=f"https://hackerone.com/{attrs.get('handle', '')}",
            status=attrs.get("state", ""),
            program_type=attrs.get("submission_state", ""),
            payout_min=self._parse_currency(attrs.get("minimum_bounty")),
            payout_max=self._parse_currency(attrs.get("maximum_bounty")),
            currency="USD",
            launch_date=attrs.get("started_accepting_at"),
            last_updated=attrs.get("updated_at"),
            description=attrs.get("description", "")[:500],
            raw=item,
        )

    def get_scope(self, program_id: str) -> Optional[Brief]:
        data = self._make_request(
            "GET",
            f"{BASE_URL}/hackers/programs/{program_id}/structured_scopes",
            headers=self._auth_headers,
        )

        if not data or "data" not in data:
            return None

        in_scope = []
        out_of_scope = []

        for item in data["data"]:
            attrs = item.get("attributes", {})
            asset = ScopeAsset(
                platform="hackerone",
                program_id=program_id,
                asset_type=attrs.get("asset_type", "URL"),
                asset_identifier=attrs.get("asset_identifier", ""),
                instruction=attrs.get("instruction", ""),
                eligible_for_bounty=attrs.get("eligible_for_submission", True),
                max_severity=attrs.get("max_severity", ""),
                raw=item,
            )

            if attrs.get("eligible_for_submission", True):
                in_scope.append(asset)
            else:
                out_of_scope.append(asset)

        return Brief(
            platform="hackerone",
            program_id=program_id,
            in_scope=in_scope,
            out_of_scope=out_of_scope,
        )

    @staticmethod
    def _parse_currency(val) -> Optional[float]:
        if val is None:
            return None
        if isinstance(val, (int, float)):
            return float(val)
        if isinstance(val, dict):
            return float(val.get("amount", 0))
        try:
            return float(str(val).replace(",", "").replace("$", ""))
        except (ValueError, TypeError):
            return None
