"""
platform-adapter-mcp — Immunefi Adapter
============================
Web3/DeFi bounty platform. Highest payouts in the industry.
Auth via session cookie.
"""

import logging
from typing import Optional

from .base import BaseAdapter, PlatformType, Program, ScopeAsset, Brief

logger = logging.getLogger(__name__)

BASE_URL = "https://immunefi.com"


class ImmunefiAdapter(BaseAdapter):

    def __init__(self, config: dict):
        super().__init__(config)
        self.platform_name = "immunefi"
        self.platform_type = PlatformType.WEB3

    def authenticate(self) -> bool:
        cookie = self.config.get("session_cookie", "")
        if not cookie:
            logger.warning("Immunefi: missing session_cookie")
            return False

        self._auth_headers = {
            "Cookie": cookie,
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0",
        }

        # Test
        data = self._make_request(
            "GET",
            f"{BASE_URL}/api/v1/programs",
            headers=self._auth_headers,
        )
        if data is not None:
            logger.info("Immunefi: authenticated successfully")
            return True
        return False

    def list_programs(
        self,
        limit: int = 25,
        offset: int = 0,
        status: str = "open",
        search: Optional[str] = None,
    ) -> list[Program]:
        params = {"page": (offset // limit) + 1, "itemsPerPage": limit}
        if search:
            params["filter[search]"] = search

        data = self._make_request(
            "GET",
            f"{BASE_URL}/api/v1/programs",
            headers=self._auth_headers,
            params=params,
        )

        if not data:
            return []

        items = data if isinstance(data, list) else data.get("data", data.get("results", []))
        if not isinstance(items, list):
            return []

        programs = []
        for item in items:
            attrs = item.get("attributes", item)
            prog_status = attrs.get("status", "").lower()
            if status and prog_status != status:
                continue

            name = attrs.get("name", attrs.get("title", attrs.get("project", "")))
            slug = attrs.get("slug", attrs.get("id", ""))

            # Parse bounty tiers
            bounty = attrs.get("bounty", attrs.get("rewards", {}))
            if isinstance(bounty, dict):
                min_bounty = bounty.get("min", bounty.get("low", 0))
                max_bounty = bounty.get("max", bounty.get("critical", 0))
            else:
                min_bounty = 0
                max_bounty = 0

            programs.append(Program(
                platform="immunefi",
                platform_id=str(item.get("id", slug)),
                name=name,
                url=f"{BASE_URL}/bounty/{slug}",
                status=prog_status,
                program_type="web3_bounty",
                payout_min=float(min_bounty) if min_bounty else None,
                payout_max=float(max_bounty) if max_bounty else None,
                currency="USD",
                tags=attrs.get("tags", attrs.get("categories", ["web3"])),
                description=attrs.get("description", "")[:200],
                raw=item,
            ))

        return programs

    def get_program(self, program_id: str) -> Optional[Program]:
        data = self._make_request(
            "GET",
            f"{BASE_URL}/api/v1/programs/{program_id}",
            headers=self._auth_headers,
        )
        if not data:
            return None

        attrs = data.get("attributes", data)
        slug = attrs.get("slug", program_id)
        bounty = attrs.get("bounty", attrs.get("rewards", {}))
        if isinstance(bounty, dict):
            min_b = bounty.get("min", 0)
            max_b = bounty.get("max", 0)
        else:
            min_b = max_b = 0

        return Program(
            platform="immunefi",
            platform_id=str(data.get("id", program_id)),
            name=attrs.get("name", attrs.get("title", "")),
            url=f"{BASE_URL}/bounty/{slug}",
            status=attrs.get("status", "").lower(),
            program_type="web3_bounty",
            payout_min=float(min_b) if min_b else None,
            payout_max=float(max_b) if max_b else None,
            currency="USD",
            description=attrs.get("description", "")[:500],
            tags=attrs.get("tags", attrs.get("categories", ["web3"])),
            raw=data,
        )

    def get_scope(self, program_id: str) -> Optional[Brief]:
        # Immunefi scope is typically embedded in the program detail
        program = self.get_program(program_id)
        if not program:
            return None

        raw = program.raw.get("attributes", program.raw)

        in_scope = []
        # Look for smart contracts, repos, etc.
        contracts = raw.get("contracts", raw.get("assets", raw.get("inScope", [])))
        if isinstance(contracts, list):
            for c in contracts:
                if isinstance(c, str):
                    in_scope.append(ScopeAsset(
                        platform="immunefi",
                        program_id=program_id,
                        asset_type="SMART_CONTRACT",
                        asset_identifier=c,
                        eligible_for_bounty=True,
                    ))
                elif isinstance(c, dict):
                    in_scope.append(ScopeAsset(
                        platform="immunefi",
                        program_id=program_id,
                        asset_type=c.get("type", "SMART_CONTRACT"),
                        asset_identifier=c.get("address", c.get("url", c.get("name", ""))),
                        instruction=c.get("chain", ""),
                        eligible_for_bounty=True,
                    ))

        return Brief(
            platform="immunefi",
            program_id=program_id,
            in_scope=in_scope,
            rewards=raw.get("rewards", raw.get("bounty", {})),
        )
