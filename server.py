"""
platform-adapter-mcp — Model Context Protocol Server
=====================================================
Reference implementation of the adapter pattern over MCP. Wraps seven
public REST/GraphQL APIs (HackerOne, Intigriti, Bugcrowd, Code4rena,
Immunefi, YesWeHack, HackenProof) behind a single, uniform tool surface
that any MCP client (Claude Desktop, Claude Code, etc.) can call.

Run:
  pip install -r requirements.txt
  python server.py

Or configure in your MCP client (Claude Desktop, Claude Code, etc.):
  {
    "mcpServers": {
      "platforms": {
        "command": "python",
        "args": ["/path/to/platform-adapter-mcp/server.py"],
        "env": {"PLATFORM_CONFIG": "/path/to/platform-adapter-mcp/config.yaml"}
      }
    }
  }
"""

import os
import sys
import json
import logging
import yaml
from pathlib import Path
from typing import Optional

from mcp.server.fastmcp import FastMCP

# Adapter imports
sys.path.insert(0, str(Path(__file__).parent))
from adapters.hackerone import HackerOneAdapter
from adapters.intigriti import IntigritiAdapter
from adapters.code4rena import Code4renaAdapter
from adapters.immunefi import ImmunefiAdapter
from adapters.bugcrowd import BugcrowdAdapter
from adapters.yeswehack import YesWeHackAdapter
from adapters.stubs import SherlockAdapter, HackenProofAdapter
from adapters.base import BaseAdapter

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(message)s")
logger = logging.getLogger("platform-adapter-mcp")

# ─── Config loading ─────────────────────────────────────────────

CONFIG_PATH = os.environ.get("PLATFORM_CONFIG", str(Path(__file__).parent / "config.yaml"))

def load_config() -> dict:
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f)


# ─── Adapter registry ───────────────────────────────────────────

ADAPTER_CLASSES = {
    "hackerone": HackerOneAdapter,
    "intigriti": IntigritiAdapter,
    "code4rena": Code4renaAdapter,
    "immunefi": ImmunefiAdapter,
    "bugcrowd": BugcrowdAdapter,
    "yeswehack": YesWeHackAdapter,
    "sherlock": SherlockAdapter,
    "hackenproof": HackenProofAdapter,
}

_adapters: dict[str, BaseAdapter] = {}


def _get_adapters() -> dict[str, BaseAdapter]:
    """Lazy-load and cache adapters based on config."""
    global _adapters
    if _adapters:
        return _adapters

    cfg = load_config()
    platform_cfg = cfg.get("platforms", {})

    for name, adapter_cls in ADAPTER_CLASSES.items():
        p_cfg = platform_cfg.get(name, {})
        if not p_cfg.get("enabled", False):
            continue

        adapter = adapter_cls(p_cfg)
        if adapter.authenticate():
            _adapters[name] = adapter
            logger.info(f"  ✓ {name} adapter ready")
        else:
            logger.warning(f"  ✗ {name} adapter failed auth")

    return _adapters


# ─── MCP Server ─────────────────────────────────────────────────

mcp = FastMCP("Platform Adapters", dependencies=["pyyaml", "requests"])


@mcp.tool()
def list_platforms() -> str:
    """List all configured and available bug bounty platforms.

    Returns the status of each platform adapter and whether it's authenticated.
    """
    adapters = _get_adapters()

    lines = ["🎯 Bug Bounty Platform Status", "=" * 40, ""]

    cfg = load_config()
    for name, p_cfg in cfg.get("platforms", {}).items():
        enabled = p_cfg.get("enabled", False)
        ready = name in adapters
        status = "✅ Ready" if ready else ("⚠️ Disabled" if not enabled else "❌ Auth failed")
        lines.append(f"  {name:15} {status}")

    lines.append("")
    lines.append(f"Active platforms: {len(adapters)}")
    return "\n".join(lines)


@mcp.tool()
def list_programs(
    platform: str = "",
    search: str = "",
    limit: int = 25,
    status: str = "open",
) -> str:
    """List bug bounty programs across platforms.

    Args:
        platform: Specific platform name (hackerone, intigriti, code4rena, immunefi, bugcrowd).
                  If empty, searches all active platforms.
        search: Filter programs by name/keyword.
        limit: Max programs to return per platform (default 25).
        status: Filter by status: open, paused, all.
    """
    adapters = _get_adapters()
    if not adapters:
        return "❌ No platforms configured. Edit config.yaml and set enabled + credentials."

    targets = {platform: adapters[platform]} if platform and platform in adapters else adapters
    if platform and platform not in adapters:
        return f"❌ Platform '{platform}' not available. Active: {', '.join(adapters.keys())}"

    all_programs = []
    for name, adapter in targets.items():
        try:
            programs = adapter.list_programs(limit=limit, search=search or None, status=status)
            for p in programs:
                all_programs.append(p)
        except Exception as e:
            logger.error(f"Error listing {name}: {e}")

    if not all_programs:
        match_msg = f' matching "{search}"' if search else ''
        return f"No programs found{match_msg}."

    lines = [f"🎯 Programs ({len(all_programs)} found)", "=" * 40, ""]

    for p in all_programs[:50]:  # Cap display at 50
        payout = ""
        if p.payout_max:
            payout = f" — up to {p.currency} {p.payout_max:,.0f}"
        elif p.payout_min:
            payout = f" — from {p.currency} {p.payout_min:,.0f}"

        lines.append(f"📌 [{p.platform}] {p.name}")
        lines.append(f"   {p.url}")
        lines.append(f"   Status: {p.status} | Type: {p.program_type}{payout}")
        if p.tags:
            lines.append(f"   Tags: {', '.join(p.tags[:5])}")
        lines.append("")

    return "\n".join(lines)


@mcp.tool()
def get_program(platform: str, program_id: str) -> str:
    """Get detailed information about a specific program.

    Args:
        platform: Platform name (hackerone, intigriti, code4rena, immunefi, bugcrowd).
        program_id: The program's ID on that platform.
    """
    adapters = _get_adapters()
    if platform not in adapters:
        return f"❌ Platform '{platform}' not available."

    prog = adapters[platform].get_program(program_id)
    if not prog:
        return f"❌ Program '{program_id}' not found on {platform}."

    lines = [
        f"📌 {prog.name}",
        "=" * 40,
        f"Platform: {prog.platform}",
        f"URL: {prog.url}",
        f"Status: {prog.status}",
        f"Type: {prog.program_type}",
    ]

    if prog.payout_min or prog.payout_max:
        payout_range = ""
        if prog.payout_min and prog.payout_max:
            payout_range = f"{prog.currency} {prog.payout_min:,.0f} — {prog.payout_max:,.0f}"
        elif prog.payout_max:
            payout_range = f"Up to {prog.currency} {prog.payout_max:,.0f}"
        elif prog.payout_min:
            payout_range = f"From {prog.currency} {prog.payout_min:,.0f}"
        lines.append(f"Payout: {payout_range}")

    if prog.launch_date:
        lines.append(f"Launched: {prog.launch_date}")
    if prog.tags:
        lines.append(f"Tags: {', '.join(prog.tags)}")
    if prog.description:
        lines.append(f"\nDescription:\n{prog.description}")

    return "\n".join(lines)


@mcp.tool()
def get_scope(platform: str, program_id: str) -> str:
    """Get the scope (in-scope and out-of-scope assets) for a program.

    Args:
        platform: Platform name.
        program_id: Program ID on that platform.
    """
    adapters = _get_adapters()
    if platform not in adapters:
        return f"❌ Platform '{platform}' not available."

    brief = adapters[platform].get_scope(program_id)
    if not brief:
        return f"❌ Scope not found for program '{program_id}' on {platform}."

    lines = [
        f"🎯 Scope for {program_id} [{platform}]",
        "=" * 40,
        "",
        "✅ IN SCOPE:",
    ]

    if brief.in_scope:
        for asset in brief.in_scope:
            bounty = "💰" if asset.eligible_for_bounty else "📋"
            severity = f" (max: {asset.max_severity})" if asset.max_severity else ""
            lines.append(f"  {bounty} [{asset.asset_type}] {asset.asset_identifier}{severity}")
            if asset.instruction:
                lines.append(f"     Note: {asset.instruction}")
    else:
        lines.append("  (none specified)")

    if brief.out_of_scope:
        lines.extend(["", "❌ OUT OF SCOPE:"])
        for asset in brief.out_of_scope:
            lines.append(f"  🚫 [{asset.asset_type}] {asset.asset_identifier}")

    if brief.rules:
        lines.extend(["", "📋 RULES:"])
        for rule in brief.rules:
            lines.append(f"  • {rule}")

    if brief.rewards:
        lines.extend(["", "💰 REWARDS:"])
        for severity, amount in brief.rewards.items():
            lines.append(f"  {severity}: {amount}")

    return "\n".join(lines)


@mcp.tool()
def search_programs(keyword: str, platform: str = "", min_payout: float = 0) -> str:
    """Search for programs across all platforms by keyword, with optional payout filter.

    Args:
        keyword: Search term (e.g. "bank", "DeFi", "shopify").
        platform: Restrict to one platform (optional).
        min_payout: Minimum max payout to include (optional).
    """
    adapters = _get_adapters()
    if not adapters:
        return "❌ No platforms configured."

    targets = {platform: adapters[platform]} if platform and platform in adapters else adapters

    results = []
    for name, adapter in targets.items():
        try:
            programs = adapter.list_programs(limit=50, search=keyword)
            for p in programs:
                if min_payout and (not p.payout_max or p.payout_max < min_payout):
                    continue
                results.append(p)
        except Exception as e:
            logger.error(f"Search error on {name}: {e}")

    # Sort by max payout descending
    results.sort(key=lambda p: p.payout_max or 0, reverse=True)

    if not results:
        return f"No programs found matching '{keyword}'."

    lines = [f"🔍 Search results for '{keyword}' ({len(results)} found)", "=" * 40, ""]

    for p in results[:30]:
        payout = f" — {p.currency} {p.payout_max:,.0f}" if p.payout_max else ""
        lines.append(f"📌 [{p.platform}] {p.name}{payout}")
        lines.append(f"   {p.url}")
        lines.append("")

    return "\n".join(lines)


@mcp.tool()
def cross_platform_scope(domain: str) -> str:
    """Find which platforms have a specific domain/asset in scope.

    Useful for checking if a target you want to hunt is covered by
    multiple platforms (more chances to report).

    Args:
        domain: Domain or asset identifier to search for (e.g. "shopify.com").
    """
    adapters = _get_adapters()
    if not adapters:
        return "❌ No platforms configured."

    matches = []
    for name, adapter in adapters.items():
        try:
            programs = adapter.list_programs(limit=100)
            for prog in programs:
                try:
                    brief = adapter.get_scope(prog.platform_id)
                    if not brief:
                        continue
                    for asset in brief.in_scope:
                        if domain.lower() in asset.asset_identifier.lower():
                            matches.append({
                                "platform": name,
                                "program": prog.name,
                                "url": prog.url,
                                "asset": asset.asset_identifier,
                                "asset_type": asset.asset_type,
                            })
                except Exception:
                    pass
        except Exception as e:
            logger.error(f"Error scanning {name}: {e}")

    if not matches:
        return f"No programs found with '{domain}' in scope."

    lines = [f"🎯 Platforms with '{domain}' in scope ({len(matches)} matches)", "=" * 40, ""]
    for m in matches:
        lines.append(f"📌 [{m['platform']}] {m['program']}")
        lines.append(f"   Asset: [{m['asset_type']}] {m['asset']}")
        lines.append(f"   {m['url']}")
        lines.append("")

    return "\n".join(lines)


# ─── Entry point ────────────────────────────────────────────────

if __name__ == "__main__":
    mcp.run()
