"""
platform-adapter-mcp — Intigriti Adapter
============================
REST API for Intigriti.
Auth: Bearer token.
Docs: https://api.intigriti.com/swagger
"""

import logging
from typing import Optional

from .base import BaseAdapter, PlatformType, Program, ScopeAsset, Brief

logger = logging.getLogger(__name__)

BASE_URL = "https://api.intigriti.com/external/researcher/v1"


class IntigritiAdapter(BaseAdapter):

    def __init__(self, config: dict):
        super().__init__(config)
        self.platform_name = "intigriti"
        self.platform_type = PlatformType.TRADITIONAL
        self._auth_headers = {}

    def authenticate(self) -> bool:
        token = self.config.get("api_token", "")
        if not token:
            logger.warning("Intigriti: missing api_token")
            return False

        self._auth_headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }

        # Test with programs list
        data = self._make_request(
            "GET", f"{BASE_URL}/programs", headers=self._auth_headers
        )
        if data is not None:
            logger.info("Intigriti: authenticated successfully")
            return True
        return False

    def list_programs(
        self,
        limit: int = 25,
        offset: int = 0,
        status: str = "open",
        search: Optional[str] = None,
    ) -> list[Program]:
        params = {"pageSize": limit, "pageNumber": (offset // limit) + 1}
        if search:
            params["searchString"] = search

        data = self._make_request(
            "GET", f"{BASE_URL}/programs",
            headers=self._auth_headers, params=params,
        )

        if not isinstance(data, list):
            return []

        programs = []
        for item in data:
            if search and search.lower() not in item.get("name", "").lower():
                continue

            programs.append(Program(
                platform="intigriti",
                platform_id=item.get("programId", ""),
                name=item.get("name", ""),
                url=f"https://app.intigriti.com/programs/{item.get('domain', {}).get('value', '')}",
                status=item.get("status", {}).get("value", ""),
                program_type="bug_bounty",
                payout_min=item.get("minBounty", {}).get("value"),
                payout_max=item.get("maxBounty", {}).get("value"),
                currency=item.get("maxBounty", {}).get("currency", "EUR"),
                tags=[item.get("type", {}).get("value", "")],
                raw=item,
            ))

        return programs

    def get_program(self, program_id: str) -> Optional[Program]:
        data = self._make_request(
            "GET",
            f"{BASE_URL}/programs/{program_id}",
            headers=self._auth_headers,
        )
        if not data:
            return None

        return Program(
            platform="intigriti",
            platform_id=data.get("programId", program_id),
            name=data.get("name", ""),
            url=f"https://app.intigriti.com/programs/{program_id}",
            status=data.get("status", {}).get("value", ""),
            program_type="bug_bounty",
            payout_min=data.get("minBounty", {}).get("value"),
            payout_max=data.get("maxBounty", {}).get("value"),
            currency=data.get("maxBounty", {}).get("currency", "EUR"),
            description=data.get("description", "")[:500],
            raw=data,
        )

    def get_scope(self, program_id: str) -> Optional[Brief]:
        data = self._make_request(
            "GET",
            f"{BASE_URL}/programs/{program_id}/domains",
            headers=self._auth_headers,
        )

        if not isinstance(data, list):
            return None

        in_scope = []
        out_of_scope = []

        for item in data:
            asset = ScopeAsset(
                platform="intigriti",
                program_id=program_id,
                asset_type=item.get("type", {}).get("value", "URL"),
                asset_identifier=item.get("endpoint", ""),
                instruction=item.get("description", ""),
                eligible_for_bounty=item.get("status", {}).get("value") == "in_scope",
                raw=item,
            )

            if asset.eligible_for_bounty:
                in_scope.append(asset)
            else:
                out_of_scope.append(asset)

        return Brief(
            platform="intigriti",
            program_id=program_id,
            in_scope=in_scope,
            out_of_scope=out_of_scope,
        )
