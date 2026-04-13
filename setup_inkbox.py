"""
One-time Inkbox setup script.

Creates the 'ink-agent' identity, provisions a mailbox, and registers
the webhook URL so Inkbox fires POST /hooks/mail on every incoming email.

Usage:
    python setup_inkbox.py --webhook-url https://xxxx.ngrok-free.app/hooks/mail

    # Show current mailbox and webhook status without making changes:
    python setup_inkbox.py --status

    # Remove the webhook (to reset):
    python setup_inkbox.py --remove-webhook
"""

from __future__ import annotations

import argparse
import os
import sys

from dotenv import load_dotenv
from inkbox import Inkbox
from inkbox.exceptions import InkboxAPIError

load_dotenv()

INKBOX_API_KEY = os.environ.get("INKBOX_API_KEY", "")
INKBOX_IDENTITY = os.environ.get("INKBOX_IDENTITY", "ink-agent")
MAILBOX_DISPLAY_NAME = "Ink PDF Annotator"


def main() -> None:
    parser = argparse.ArgumentParser(description="Set up Inkbox identity and webhook for Ink.")
    parser.add_argument("--webhook-url", help="Public HTTPS URL for the webhook (e.g. ngrok URL)")
    parser.add_argument("--status", action="store_true", help="Print current identity/mailbox info")
    parser.add_argument("--remove-webhook", action="store_true", help="Remove webhook from mailbox")
    args = parser.parse_args()

    if not INKBOX_API_KEY:
        print("ERROR: INKBOX_API_KEY is not set. Add it to .env or export it.", file=sys.stderr)
        sys.exit(1)

    with Inkbox(api_key=INKBOX_API_KEY) as inkbox:
        # Create or retrieve the agent identity
        print(f"Looking up identity '{INKBOX_IDENTITY}'...")
        try:
            identity = inkbox.get_identity(INKBOX_IDENTITY)
            print(f"  Found existing identity: {identity.agent_handle}")
        except Exception:
            print(f"  Creating new identity '{INKBOX_IDENTITY}'...")
            try:
                identity = inkbox.create_identity(INKBOX_IDENTITY, create_mailbox=True)
                print(f"  Created: {identity.agent_handle}")
            except InkboxAPIError as e:
                if e.status_code == 409:
                    # Already exists from a previous partial run — just fetch it
                    print(f"  Identity already exists, fetching...")
                    identity = inkbox.get_identity(INKBOX_IDENTITY)
                    print(f"  Found: {identity.agent_handle}")
                else:
                    raise

        # Ensure a mailbox exists — _AgentIdentityData (from get_identity) has .mailbox inline;
        # AgentIdentitySummary (from create_identity) has .email_address when create_mailbox=True.
        if hasattr(identity, "mailbox") and identity.mailbox:
            mailbox = identity.mailbox
            print(f"  Mailbox: {mailbox.email_address}")
        elif hasattr(identity, "email_address") and identity.email_address:
            # Created with create_mailbox=True — fetch full identity to get mailbox object
            identity = inkbox.get_identity(INKBOX_IDENTITY)
            mailbox = identity.mailbox
            print(f"  Mailbox: {mailbox.email_address}")
        else:
            print(f"  Provisioning new mailbox...")
            mailbox = identity.create_mailbox(display_name=MAILBOX_DISPLAY_NAME)
            print(f"  Mailbox created: {mailbox.email_address}")

        if args.status:
            print(f"\nCurrent webhook URL: {getattr(mailbox, 'webhook_url', None) or '(none)'}")
            print(f"\nSend PDFs to: {mailbox.email_address}")
            return

        if args.remove_webhook:
            inkbox.mailboxes.update(mailbox.email_address, webhook_url=None)
            print("  Webhook removed.")
            return

        if not args.webhook_url:
            parser.print_help()
            print("\nERROR: --webhook-url is required unless using --status or --remove-webhook")
            sys.exit(1)

        # Register the webhook
        print(f"  Setting webhook: {args.webhook_url}")
        inkbox.mailboxes.update(mailbox.email_address, webhook_url=args.webhook_url)
        print(f"  Webhook set.")

        # Optionally create/rotate a signing key for webhook verification
        try:
            key = inkbox.create_signing_key()
            print(f"\nWebhook signing key (save this — shown once!):")
            print(f"  INKBOX_WEBHOOK_SECRET={key.signing_key}")
            print(f"  Add this to your .env file.")
        except Exception as e:
            print(f"  (Could not create signing key: {e} — webhook will run unsigned)")

        print(f"\nSetup complete!")
        print(f"  Send a PDF to: {mailbox.email_address}")
        print(f"  Webhook fires:  POST {args.webhook_url}")


if __name__ == "__main__":
    main()
