"""
platform-adapter-mcp — Code4rena Adapter
=============================
Audit contest platform. Auth via session/JWT.
Cameron is KYC'd here.

API discovered: https://api-v1.code4rena.com/audits
"""

import logging
from typing import Optional

from .base import BaseAdapter, PlatformType, Program, ScopeAsset, Brief

logger = logging.getLogger(__name__)

API_URL = "https://api-v1.code4rena.com"


class Code4renaAdapter(BaseAdapter):

    def __init__(self, config: dict):
        super().__init__(config)
        self.platform_name = "code4rena"
        self.platform_type = PlatformType.WEB3

    def authenticate(self) -> bool:
        cookie = self.config.get("session_cookie", "")
        jwt = self.config.get("jwt_token", "")

        if not cookie and not jwt:
            logger.warning("Code4rena: missing session_cookie or jwt_token")
            return False

        self._auth_headers = {
            "Accept": "application/json",
            "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36",
            "Origin": "https://code4rena.com",
            "Referer": "https://code4rena.com/audits",
        }
        if jwt:
            self._auth_headers["Authorization"] = f"Bearer {jwt}"
        if cookie:
            self._auth_headers["Cookie"] = cookie

        # Test with audits endpoint
        data = self._make_request(
            "GET", f"{API_URL}/audits",
            headers=self._auth_headers,
        )
        if data and "data" in data and "audits" in data["data"]:
            count = len(data["data"]["audits"])
            logger.info(f"Code4rena: authenticated, {count} audits found")
            return True
        logger.warning("Code4rena: auth test returned unexpected data")
        return False

    def list_programs(
        self,
        limit: int = 25,
        offset: int = 0,
        status: str = "open",
        search: Optional[str] = None,
    ) -> list[Program]:
        data = self._make_request(
            "GET", f"{API_URL}/audits",
            headers=self._auth_headers,
        )

        if not data or "data" not in data:
            return []

        audits = data["data"].get("audits", [])
        programs = []

        for audit in audits[offset:offset + limit]:
            # Map audit status
            audit_status = audit.get("status", "").lower()
            if status and status != "all":
                open_statuses = ("active", "live", "open", "registration_open", "livejudging", "judging")
                if status == "open" and audit_status not in open_statuses:
                    continue

            title = audit.get("title", audit.get("name", ""))
            slug = audit.get("slug", audit.get("handle", ""))

            if search and search.lower() not in title.lower():
                continue

            # Parse dates
            start = audit.get("startDate", audit.get("startsAt"))
            end = audit.get("endDate", audit.get("endsAt"))
            launch = audit.get("launchDate")

            # Prize pool — formattedAmount is like "$12,000 in USDC"
            formatted = audit.get("formattedAmount", "")
            prize = None
            if formatted:
                import re
                m = re.search(r"[\d,]+", formatted.replace(",", ""))
                if m:
                    prize = float(m.group().replace(",", ""))

            programs.append(Program(
                platform="code4rena",
                platform_id=str(audit.get("uid", audit.get("contestId", slug))),
                name=title,
                url=f"https://code4rena.com/audits/{slug}" if slug else "https://code4rena.com/audits",
                status=audit_status,
                program_type=audit.get("auditType", "contest"),
                payout_max=prize,
                currency="USD",
                launch_date=audit.get("startTime", launch),
                last_updated=audit.get("endTime", end),
                tags=["web3", "smart-contract", audit.get("auditType", "contest")],
                description=audit.get("details", "")[:200],
                raw=audit,
            ))

        return programs

    def get_program(self, program_id: str) -> Optional[Program]:
        data = self._make_request(
            "GET", f"{API_URL}/audits/{program_id}",
            headers=self._auth_headers,
        )

        if not data:
            return None

        audit = data.get("data", data)
        if "audit" in audit:
            audit = audit["audit"]

        slug = audit.get("slug", program_id)
        formatted = audit.get("formattedAmount", "")
        prize = None
        if formatted:
            import re
            m = re.search(r"[\d,]+", formatted.replace(",", ""))
            if m:
                prize = float(m.group().replace(",", ""))

        return Program(
            platform="code4rena",
            platform_id=str(audit.get("uid", audit.get("contestId", program_id))),
            name=audit.get("title", audit.get("name", "")),
            url=f"https://code4rena.com/audits/{slug}",
            status=audit.get("status", "").lower(),
            program_type=audit.get("auditType", "contest"),
            payout_max=prize,
            currency="USD",
            description=audit.get("details", "")[:500],
            tags=["web3", "smart-contract"],
            raw=audit,
        )

    def get_scope(self, program_id: str) -> Optional[Brief]:
        # Try to get audit detail which includes repos/scope
        program = self.get_program(program_id)
        if not program:
            return None

        raw = program.raw
        in_scope = []

        # Look for repos/code repos
        repos = raw.get("repos", raw.get("repositories", raw.get("codeRepos", [])))
        if isinstance(repos, list):
            for repo in repos:
                if isinstance(repo, str):
                    in_scope.append(ScopeAsset(
                        platform="code4rena",
                        program_id=program_id,
                        asset_type="SOURCE_CODE",
                        asset_identifier=repo,
                        eligible_for_bounty=True,
                    ))
                elif isinstance(repo, dict):
                    in_scope.append(ScopeAsset(
                        platform="code4rena",
                        program_id=program_id,
                        asset_type="SOURCE_CODE",
                        asset_identifier=repo.get("url", repo.get("name", repo.get("path", ""))),
                        eligible_for_bounty=True,
                    ))

        # Out of scope
        out_of_scope = []
        oos = raw.get("outOfScope", raw.get("exclusions", []))
        if isinstance(oos, list):
            for item in oos:
                out_of_scope.append(ScopeAsset(
                    platform="code4rena",
                    program_id=program_id,
                    asset_type="EXCLUSION",
                    asset_identifier=str(item),
                    eligible_for_bounty=False,
                ))

        return Brief(
            platform="code4rena",
            program_id=program_id,
            in_scope=in_scope,
            out_of_scope=out_of_scope,
        )
