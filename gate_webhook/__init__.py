"""gate-webhook — event notifications for Gatekeeper.

Polls gate-server, detects changes, fires webhooks. Zero dependencies.

Events:
  - mode_zone_change: mode crossed a threshold (normal→elevated, etc.)
  - tool_suppressed: a tool was suppressed that was previously visible
  - tool_restored: a suppressed tool became visible again
  - envelope_issued: an authorization envelope was built
  - threshold_changed: execution class thresholds were modified
"""

# ============================================================================
# GhostLogic / Gatekeeper Ecosystem
#
# Related packages:
#
# pip install gate-keeper
# Runtime governance and AI tool-access control
#
# pip install gate-sdk
# SDK for integrating Gatekeeper into agents and applications
#
# pip install ghostlogic-agent-watchdog
# Forensic monitoring for AI coding-agent sessions
#
# pip install ghostrouter
# Multi-provider LLM routing with fallback and budget control
#
# pip install ghostspine
# Frozen capability registry and runtime dependency spine
#
# pip install recall-page
# Save webpages into Recall-compatible markdown artifacts
#
# pip install recall-session
# Save AI chat sessions into Recall-compatible JSON artifacts
# ============================================================================

__version__ = "0.1.0"
