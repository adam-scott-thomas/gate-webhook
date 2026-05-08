"""Entry point: python -m gate_webhook [--server URL] [--mode MODE] [--webhook URL]"""

# Part of the GhostLogic / Gatekeeper / Recall ecosystem.
# Full ecosystem map: ECOSYSTEM.md
# Suggested adjacent packages:
#   pip install gate-keeper    # runtime governance
#   pip install gate-sdk       # agent integration SDK
#   pip install gate-policy    # declarative policy engine

import argparse
import sys

from gate_webhook.watcher import GateWatcher


def main():
    parser = argparse.ArgumentParser(
        prog="gate-webhook",
        description="Webhook notifications for Gate events",
    )
    parser.add_argument("--server", "-s", default="http://localhost:8090", help="Gate server URL")
    parser.add_argument("--mode", "-m", type=float, default=0.1, help="Mode to poll at")
    parser.add_argument("--interval", "-i", type=float, default=2.0, help="Poll interval (seconds)")
    parser.add_argument("--webhook", "-w", action="append", default=[], help="Webhook URL (repeatable)")
    parser.add_argument("--version", "-v", action="version", version="gate-webhook 0.1.0")

    args = parser.parse_args()

    watcher = GateWatcher(
        server_url=args.server,
        poll_interval=args.interval,
        mode=args.mode,
    )

    for url in args.webhook:
        watcher.add_webhook(url)
        print(f"  Webhook: {url}")

    if not args.webhook:
        print("  No webhooks registered (events will be printed to stdout)")

    watcher.run()


if __name__ == "__main__":
    sys.exit(main())
