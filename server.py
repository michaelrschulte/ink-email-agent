"""
Ink email agent — FastAPI webhook server.

Receives Inkbox `message.received` webhooks, extracts any attached PDF,
runs the Ink annotation pipeline, and replies with the annotated PDF
on the same email thread.

Run with:
    uvicorn server:app --host 0.0.0.0 --port 8000

Expose publicly for Inkbox with:
    ngrok http 8000
"""

from __future__ import annotations

import base64
import json
import logging
import os
from contextlib import asynccontextmanager

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from inkbox import Inkbox, verify_webhook

from pipeline.ink import annotate_pdf

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ink.server")

INKBOX_API_KEY = os.environ.get("INKBOX_API_KEY", "")
INKBOX_IDENTITY = os.environ.get("INKBOX_IDENTITY", "ink-agent")
INKBOX_WEBHOOK_SECRET = os.environ.get("INKBOX_WEBHOOK_SECRET", "")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")


# ---------------------------------------------------------------------------
# App lifecycle
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    if not INKBOX_API_KEY:
        log.warning("INKBOX_API_KEY is not set — send replies will fail.")
    if not ANTHROPIC_API_KEY:
        log.warning("ANTHROPIC_API_KEY is not set — annotation will fail.")
    yield


app = FastAPI(title="Ink Email Agent", lifespan=lifespan)


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------

@app.get("/health")
async def health():
    return {"status": "ok", "identity": INKBOX_IDENTITY}


# ---------------------------------------------------------------------------
# Webhook handler
# ---------------------------------------------------------------------------

@app.post("/hooks/mail")
async def mail_hook(request: Request):
    raw_body = await request.body()

    # Verify webhook signature when a signing secret is configured
    if INKBOX_WEBHOOK_SECRET:
        if not verify_webhook(
            payload=raw_body,
            headers=request.headers,
            secret=INKBOX_WEBHOOK_SECRET,
        ):
            raise HTTPException(status_code=403, detail="Invalid webhook signature")

    payload = json.loads(raw_body)

    event_type = payload.get("event_type") or payload.get("type", "")

    if event_type != "message.received":
        return {"status": "ignored", "reason": f"event_type={event_type!r}"}

    # The webhook payload is a lightweight notification under payload["data"]["message"].
    # It does NOT include attachment content — we must fetch the full message via the SDK.
    webhook_msg = payload.get("data", {}).get("message", {}) if isinstance(payload.get("data"), dict) else payload.get("message", {})
    sender = webhook_msg.get("from_address", "")
    subject = webhook_msg.get("subject", "")
    message_id = webhook_msg.get("id", "")
    has_attachments = webhook_msg.get("has_attachments", False)
    direction = webhook_msg.get("direction", "")

    # Ignore our own outgoing replies (webhook fires for sent messages too)
    if direction == "outbound" or not sender:
        return {"status": "ignored", "reason": "outbound or no sender"}

    log.info("Received email from=%s subject=%r has_attachments=%s", sender, subject, has_attachments)

    if not has_attachments:
        log.info("No attachments — sending helpful reply to %s", sender)
        await _send_reply(
            to=sender,
            in_reply_to=message_id,
            original_subject=subject,
            body=(
                "Hi! I'm Ink — I annotate PDFs with AI-powered highlights and margin notes.\n\n"
                "Please reply with a PDF attached and I'll send it back fully annotated."
            ),
            attachment=None,
        )
        return {"status": "no_attachments"}

    # Fetch full message to get attachment metadata, then download the PDF
    pdf_bytes, filename = await run_in_threadpool(
        _fetch_pdf_attachment, message_id
    )

    if pdf_bytes is None:
        log.info("No PDF among attachments — sending helpful reply to %s", sender)
        await _send_reply(
            to=sender,
            in_reply_to=message_id,
            original_subject=subject,
            body=(
                "Hi! I'm Ink — I annotate PDFs with AI-powered highlights and margin notes.\n\n"
                "I see you attached a file, but it doesn't appear to be a PDF. "
                "Please reply with a .pdf file and I'll send it back fully annotated."
            ),
            attachment=None,
        )
        return {"status": "no_pdf"}

    log.info("Annotating %s (%d bytes) for %s", filename, len(pdf_bytes), sender)

    try:
        # Run the CPU-bound annotation pipeline in a thread pool so the event
        # loop stays unblocked. This can take 30–90 seconds for a full document.
        annotated_bytes = await run_in_threadpool(
            annotate_pdf, pdf_bytes, filename, ANTHROPIC_API_KEY
        )
    except Exception as exc:
        log.exception("Pipeline failed for %s: %s", filename, exc)
        await _send_reply(
            to=sender,
            in_reply_to=message_id,
            original_subject=subject,
            body=(
                "Sorry, something went wrong while annotating your PDF. "
                "Please try again or check that the file is a valid PDF (max 25 pages)."
            ),
            attachment=None,
        )
        return {"status": "error", "detail": str(exc)}

    output_filename = filename.replace(".pdf", "_inked.pdf")
    log.info("Annotation done — sending reply to %s (%d bytes)", sender, len(annotated_bytes))

    await _send_reply(
        to=sender,
        in_reply_to=message_id,
        original_subject=subject,
        body=(
            "Your PDF is back — annotated with highlights, margin notes, and an executive summary "
            "on the first page.\n\nHappy reading!\n— Ink"
        ),
        attachment={
            "filename": output_filename,
            "content_type": "application/pdf",
            "content_base64": base64.b64encode(annotated_bytes).decode(),
        },
    )

    return {"status": "ok", "output_filename": output_filename}


# ---------------------------------------------------------------------------
# Inkbox attachment fetcher
# ---------------------------------------------------------------------------

def _fetch_pdf_attachment(message_id: str) -> tuple[bytes | None, str]:
    """Fetch the full message, find the first PDF attachment, download it.

    Returns (pdf_bytes, filename) or (None, "") if no PDF found.
    """
    with Inkbox(api_key=INKBOX_API_KEY) as inkbox:
        identity = inkbox.get_identity(INKBOX_IDENTITY)
        full_msg = identity.get_message(message_id)

        metadata_list = full_msg.attachment_metadata or []
        log.info("Message %s has %d attachment(s): %s", message_id, len(metadata_list), metadata_list)

        # Find first PDF by filename or content_type
        pdf_meta = None
        for meta in metadata_list:
            fname = meta.get("filename", "")
            ctype = meta.get("content_type", "")
            if fname.lower().endswith(".pdf") or ctype == "application/pdf":
                pdf_meta = meta
                break

        if pdf_meta is None:
            return None, ""

        filename = pdf_meta.get("filename", "document.pdf")

        # Get presigned download URL for the attachment
        att_info = inkbox._messages.get_attachment(
            identity.email_address, message_id, filename
        )
        download_url = att_info.get("url", "")
        log.info("Downloading attachment %s from presigned URL", filename)

        # Download the actual PDF bytes
        with httpx.Client(follow_redirects=True) as http:
            resp = http.get(download_url)
            resp.raise_for_status()
            return resp.content, filename


# ---------------------------------------------------------------------------
# Inkbox reply helper
# ---------------------------------------------------------------------------

async def _send_reply(
    to: str,
    in_reply_to: str,
    original_subject: str,
    body: str,
    attachment: dict | None,
) -> None:
    """Send a reply email via the Inkbox SDK (runs in thread pool)."""
    await run_in_threadpool(_send_reply_sync, to, in_reply_to, original_subject, body, attachment)


def _send_reply_sync(
    to: str,
    in_reply_to: str,
    original_subject: str,
    body: str,
    attachment: dict | None,
) -> None:
    subject = original_subject if original_subject.startswith("Re:") else f"Re: {original_subject}"
    attachments = [attachment] if attachment else []

    with Inkbox(api_key=INKBOX_API_KEY) as inkbox:
        identity = inkbox.get_identity(INKBOX_IDENTITY)
        identity.send_email(
            to=[to],
            subject=subject,
            body_text=body,
            in_reply_to_message_id=in_reply_to if in_reply_to else None,
            attachments=attachments,
        )
    log.info("Reply sent to %s", to)
