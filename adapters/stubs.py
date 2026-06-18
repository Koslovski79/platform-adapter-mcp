"""
platform-adapter-mcp — Stub Adapters
========================
Placeholder adapters for platforms we haven't fully implemented yet.
Each one extends BaseAdapter and returns "not yet implemented" errors.
"""

import logging
from typing import Optional

from .base import BaseAdapter, PlatformType, Program, Brief

logger = logging.getLogger(__name__)


class SherlockAdapter(BaseAdapter):
    def __init__(self, config: dict):
        super().__init__(config)
        self.platform_name = "sherlock"
        self.platform_type = PlatformType.WEB3

    def authenticate(self) -> bool:
        logger.info("Sherlock: stub adapter — not yet implemented")
        return False

    def list_programs(self, limit=25, offset=0, status="open", search=None):
        return []

    def get_program(self, program_id) -> Optional[Program]:
        return None

    def get_scope(self, program_id) -> Optional[Brief]:
        return None


class HackenProofAdapter(BaseAdapter):
    def __init__(self, config: dict):
        super().__init__(config)
        self.platform_name = "hackenproof"
        self.platform_type = PlatformType.HYBRID

    def authenticate(self) -> bool:
        logger.info("HackenProof: stub adapter — not yet implemented")
        return False

    def list_programs(self, limit=25, offset=0, status="open", search=None):
        return []

    def get_program(self, program_id) -> Optional[Program]:
        return None

    def get_scope(self, program_id) -> Optional[Brief]:
        return None
