"""
platform-adapter-mcp — YesWeHack Adapter
=============================
European bug bounty platform. Scraping-based (no researcher API).
Auth via session cookie.
"""

import logging
from typing import Optional

from .base import BaseAdapter, PlatformType, Program, ScopeAsset, Brief

logger = logging.getLogger(__name__)

API_URL = "https://api.yeswehack.com"


class YesWeHackAdapter(BaseAdapter):

    def __init__(self, config: dict):
        super().__init__(config)
        self.platform_name = "yeswehack"
        self.platform_type = PlatformType.TRADITIONAL

    def authenticate(self) -> bool:
        cookie = self.config.get("session_cookie", "")
        if not cookie:
            logger.warning("YesWeHack: missing session_cookie")
            return False

        self._auth_headers = {
            "Cookie": cookie,
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
            "Origin": "https://yeswehack.com",
            "Referer": "https://yeswehack.com/programs",
        }

        data = self._make_request(
            "GET", f"{API_URL}/programs",
            headers=self._auth_headers,
            params={"page": 1},
        )
        if data and "items" in data:
            count = data.get("pagination", {}).get("nb_results", len(data["items"]))
            logger.info(f"YesWeHack: authenticated, {count} programs found")
            return True
        return False

    def list_programs(
        self,
        limit: int = 25,
        offset: int = 0,
        status: str = "open",
        search: Optional[str] = None,
    ) -> list[Program]:
        page = (offset // 42) + 1  # API returns 42 per page

        data = self._make_request(
            "GET", f"{API_URL}/programs",
            headers=self._auth_headers,
            params={"page": page},
        )

        if not data or "items" not in data:
            return []

        programs = []
        items = data["items"]

        for item in items:
            # Filter: only active, bounty programs (not VDP unless searching)
            if status == "open":
                if item.get("archived") or item.get("disabled"):
                    continue
                if item.get("status") != "V":
                    continue

            title = item.get("title", "")
            if search and search.lower() not in title.lower():
                continue

            slug = item.get("slug", "")
            bu = item.get("business_unit", {})

            programs.append(Program(
                platform="yeswehack",
                platform_id=str(item.get("id", slug)),
                name=title,
                url=f"https://yeswehack.com/programs/{slug}",
                status="open" if item.get("status") == "V" else "closed",
                program_type="bug_bounty" if item.get("bounty") else "vdp",
                payout_min=float(item.get("bounty_reward_min", 0) or 0),
                payout_max=float(item.get("bounty_reward_max", 0) or 0),
                currency=bu.get("currency", "EUR"),
                scope_count=item.get("scopes_count", 0),
                tags=[item.get("activity_area", ""), item.get("country", "")],
                description=bu.get("description", "")[:200],
                raw=item,
            ))

            if len(programs) >= limit:
                break

        return programs[offset % 42:offset % 42 + limit]

    def get_program(self, program_id: str) -> Optional[Program]:
        data = self._make_request(
            "GET", f"{API_URL}/programs/{program_id}",
            headers=self._auth_headers,
        )
        if not data:
            return None

        bu = data.get("business_unit", {})
        return Program(
            platform="yeswehack",
            platform_id=str(data.get("id", program_id)),
            name=data.get("title", ""),
            url=f"https://yeswehack.com/programs/{data.get('slug', program_id)}",
            status="open" if data.get("status") == "V" else "closed",
            program_type="bug_bounty" if data.get("bounty") else "vdp",
            payout_min=float(data.get("bounty_reward_min", 0) or 0),
            payout_max=float(data.get("bounty_reward_max", 0) or 0),
            currency=bu.get("currency", "EUR"),
            scope_count=data.get("scopes_count", 0),
            description=data.get("rules", "")[:500],
            tags=[data.get("activity_area", "")],
            raw=data,
        )

    def get_scope(self, program_id: str) -> Optional[Brief]:
        data = self._make_request(
            "GET", f"{API_URL}/programs/{program_id}",
            headers=self._auth_headers,
        )
        if not data:
            return None

        in_scope = []
        for s in data.get("scopes", []):
            if isinstance(s, dict):
                in_scope.append(ScopeAsset(
                    platform="yeswehack",
                    program_id=program_id,
                    asset_type=s.get("type", "URL").upper(),
                    asset_identifier=s.get("scope", s.get("target", "")),
                    instruction=s.get("description", ""),
                    eligible_for_bounty=True,
                    max_severity=s.get("max_severity", ""),
                    raw=s,
                ))
            elif isinstance(s, str):
                in_scope.append(ScopeAsset(
                    platform="yeswehack",
                    program_id=program_id,
                    asset_type="URL",
                    asset_identifier=s,
                    eligible_for_bounty=True,
                ))

        out_of_scope = []
        for s in data.get("out_of_scope", []):
            if isinstance(s, dict):
                out_of_scope.append(ScopeAsset(
                    platform="yeswehack",
                    program_id=program_id,
                    asset_type=s.get("type", "URL").upper(),
                    asset_identifier=s.get("scope", s.get("target", "")),
                    eligible_for_bounty=False,
                    raw=s,
                ))

        return Brief(
            platform="yeswehack",
            program_id=program_id,
            in_scope=in_scope,
            out_of_scope=out_of_scope,
            rules=[data.get("rules", "")],
        )
