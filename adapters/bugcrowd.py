"""
platform-adapter-mcp — Bugcrowd Adapter (REST API v2)
==========================================
Bugcrowd moved from GraphQL to REST microservices.
Old /graphql endpoint is dead (404).
New API: /engagements.json (list), /engagements/{handle}/* (detail/scope).
Auth: _bugcrowd_session cookie + CSRF token + X-Requested-With header.
"""

import logging
from typing import Optional

from .base import BaseAdapter, PlatformType, Program, ScopeAsset, Brief

logger = logging.getLogger(__name__)

BASE_URL = "https://bugcrowd.com"


class BugcrowdAdapter(BaseAdapter):

    def __init__(self, config: dict):
        super().__init__(config)
        self.platform_name = "bugcrowd"
        self.platform_type = PlatformType.TRADITIONAL
        self._csrf_token = ""

    def authenticate(self) -> bool:
        cookie = self.config.get("session_cookie", "")
        if not cookie:
            logger.warning("Bugcrowd: missing session_cookie")
            return False

        # Extract CSRF token from cookies in the session_cookie string if present
        csrf = self.config.get("csrf_token", "")
        self._csrf_token = csrf

        # Build auth headers: Cookie + CSRF + X-Requested-With (required by BC)
        self._auth_headers = {
            "Cookie": cookie,
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        if csrf:
            self._auth_headers["X-CSRF-Token"] = csrf
        self._auth_headers["X-Requested-With"] = "XMLHttpRequest"

        # Test auth by trying the /me or profile endpoint
        data = self._make_request(
            "GET",
            f"{BASE_URL}/auth/api/v1/users/me",
            headers=self._auth_headers,
        )
        if data and "id" in data:
            email = data.get("email", "?")
            logger.info(f"Bugcrowd: authenticated as {data.get('firstName', '?')} {data.get('lastName', '?')} ({email})")
            return True

        # Fallback: check /engagements.json
        data = self._make_request(
            "GET",
            f"{BASE_URL}/engagements.json?category=bug_bounty&page=1&per_page=1",
            headers=self._auth_headers,
        )
        if data and "engagements" in data:
            logger.info("Bugcrowd: authenticated (engagements endpoint)")
            return True

        return False

    def list_programs(
        self,
        limit: int = 25,
        offset: int = 0,
        status: str = "open",
        search: Optional[str] = None,
    ) -> list[Program]:
        page = (offset // limit) + 1
        params = f"category=bug_bounty&page={page}&per_page={min(limit, 100)}&sort_by=promoted&sort_direction=desc"
        if search:
            params += f"&search={search}"

        data = self._make_request(
            "GET",
            f"{BASE_URL}/engagements.json?{params}",
            headers=self._auth_headers,
        )

        if not data or "engagements" not in data:
            return []

        programs = []
        for item in data["engagements"]:
            access_status = item.get("accessStatus", "open")

            # Bugcrowd uses "open", "invite", "disabled" etc.
            if status and status != "all" and access_status != status:
                continue

            reward = item.get("rewardSummary", {})
            payout_min_str = reward.get("minReward", "")
            payout_max_str = reward.get("maxReward", "")
            payout_min = self._parse_payout(payout_min_str)
            payout_max = self._parse_payout(payout_max_str)

            # Extract handle from briefUrl
            handle = ""
            brief_url = item.get("briefUrl", "")
            if brief_url:
                handle = brief_url.split("/")[-1]

            name = item.get("name", "")
            prog_type_label = item.get("productEngagementType", {}).get("label", "bug_bounty")

            programs.append(Program(
                platform="bugcrowd",
                platform_id=handle,  # Use handle as program_id
                name=name,
                url=f"{BASE_URL}/{handle}" if handle else "",
                status=access_status,
                program_type=prog_type_label.lower().replace(" ", "_"),
                payout_min=payout_min,
                payout_max=payout_max,
                currency="USD",
                launch_date=item.get("startedAt"),
                description=item.get("tagline", "")[:200],
                raw=item,
            ))

        return programs

    def get_program(self, program_id: str) -> Optional[Program]:
        handle = program_id

        # Try the engagement detail page
        data = self._make_request(
            "GET",
            f"{BASE_URL}/engagements/{handle}",
            headers={"Accept": "text/html", **self._auth_headers},
        )

        # Fall back to engagements.json with search
        data = self._make_request(
            "GET",
            f"{BASE_URL}/engagements.json?category=bug_bounty&per_page=100",
            headers=self._auth_headers,
        )

        if not data or "engagements" not in data:
            return None

        for item in data["engagements"]:
            brief_url = item.get("briefUrl", "")
            if handle in brief_url:
                reward = item.get("rewardSummary", {})
                payout_min = self._parse_payout(reward.get("minReward", ""))
                payout_max = self._parse_payout(reward.get("maxReward", ""))

                return Program(
                    platform="bugcrowd",
                    platform_id=handle,
                    name=item.get("name", ""),
                    url=f"{BASE_URL}/{handle}",
                    status=item.get("accessStatus", "open"),
                    program_type=item.get("productEngagementType", {}).get("label", "bug_bounty"),
                    payout_min=payout_min,
                    payout_max=payout_max,
                    currency="USD",
                    description=item.get("tagline", "")[:500],
                    raw=item,
                )
        return None

    def get_scope(self, program_id: str) -> Optional[Brief]:
        """Get scope for a program.
        
        The SPA loads target_groups data — the scope information is embedded
        in the program's engagement brief page. We fetch the page HTML and
        extract the React props/embedded data, or fall back to known endpoints.
        """
        handle = program_id

        # Try to fetch the scope/target groups data
        data = self._make_request(
            "GET",
            f"{BASE_URL}/engagements/{handle}/target_groups",
            headers=self._auth_headers,
        )

        if not data or not isinstance(data, list):
            # Fall back to engagement detail — scope is on the brief page
            # Try fetching the SPA page and looking for embedded JSON
            data = self._make_request(
                "GET",
                f"{BASE_URL}/engagements/{handle}/target_groups",
                headers={**self._auth_headers, "Accept": "*/*"},
            )

        if not data:
            return Brief(
                platform="bugcrowd",
                program_id=handle,
                in_scope=[],
                out_of_scope=[],
                rules=[],
                rewards={},
            )

        # Parse target groups into scope assets
        in_scope = []
        out_of_scope = []

        if isinstance(data, list):
            for group in data:
                targets = group.get("targets", group.get("targets", []))
                eligible = group.get("eligibleForBounty", True)
                group_name = group.get("name", "")

                for target in targets or []:
                    target_type = target.get("type", group.get("type", "URL"))
                    target_value = target.get("target", target.get("value", ""))

                    asset = ScopeAsset(
                        platform="bugcrowd",
                        program_id=handle,
                        asset_type=target_type.upper(),
                        asset_identifier=target_value,
                        eligible_for_bounty=eligible,
                        raw=target,
                    )

                    if eligible:
                        in_scope.append(asset)
                    else:
                        out_of_scope.append(asset)

        return Brief(
            platform="bugcrowd",
            program_id=handle,
            in_scope=in_scope,
            out_of_scope=out_of_scope,
            rules=[],
            rewards={},
        )

    @staticmethod
    def _parse_payout(val: str) -> Optional[float]:
        if not val:
            return None
        try:
            return float(val.replace("$", "").replace(",", "").strip())
        except (ValueError, TypeError):
            return None
