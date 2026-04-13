# Ink Email Agent

Email a PDF to an AI agent. Get it back annotated with color-coded highlights, handwritten-style margin notes, symbols, and an executive summary — as if a brilliant study partner already read it and marked it up.

Built for [Hack-a-Sprint 2026](https://github.com/rogerSuperBuilderAlpha/cursor-boston) using [Inkbox.ai](https://inkbox.ai) for email infrastructure.

---

## How it works

```
You ──email + PDF──▶ pdf@inkboxmail.com
                          │
                    Inkbox webhook
                          │
                          ▼
                   FastAPI server (server.py)
                          │
                    fetch full message
                    download attachment
                          │
                          ▼
                  Ink annotation pipeline
                  (proprietary — see below)
                          │
                          ▼
                   annotated PDF bytes
                          │
                    Inkbox SDK reply
                          │
You ◀──email + annotated PDF──
```

1. Inkbox receives the email and fires a `message.received` webhook to your server
2. `server.py` fetches the full message and downloads the PDF attachment via the Inkbox SDK
3. The PDF is passed to `annotate_pdf()` in `pipeline/ink.py`
4. The annotated PDF is sent back as an email reply

---

## The annotation pipeline (proprietary)

`pipeline/ink.py` contains a stub. The real implementation lives in a private repository and works as follows:

- **Extract** — pdfplumber extracts word bounding boxes per page; pypdfium2 rasterizes each page to an image
- **Analyze (3-pass Claude)** — Pass A: global document scan identifies key passages and assigns categories + symbols. Pass B: per-page annotation resolves exact text spans, generates highlights and margin notes. Pass C: synthesizes an executive summary
- **Match** — raw text spans from the AI are matched to actual word bounding boxes using fuzzy normalization
- **Render** — ReportLab draws highlights, double underlines, handwritten-style margin notes, and symbols onto the original page images. An executive summary cover page is prepended

To use this repo with your own pipeline, implement `annotate_pdf(pdf_bytes, filename, api_key) -> bytes` in `pipeline/ink.py`.

---

## Setup

### 1. Install dependencies

Requires Python ≥ 3.11.

```bash
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
# Fill in ANTHROPIC_API_KEY and INKBOX_API_KEY
```

### 3. Create your Inkbox identity and mailbox

```bash
# Start the server first
python -m uvicorn server:app --host 0.0.0.0 --port 8000

# In another terminal, expose it publicly
./ngrok http 8000

# One-time setup: creates ink-agent identity + mailbox, registers webhook
python setup_inkbox.py --webhook-url https://YOUR-NGROK-URL.ngrok-free.app/hooks/mail
```

The script prints your agent's email address (e.g. `pdf@inkboxmail.com`).

### 4. Verify

```bash
curl https://YOUR-NGROK-URL.ngrok-free.app/health
# {"status":"ok","identity":"ink-agent"}
```

### 5. Send a PDF

Email any PDF to your agent's address. You'll get the annotated version back in ~60 seconds.

---

## Project structure

```
server.py          FastAPI webhook server — receives Inkbox events, orchestrates the flow
setup_inkbox.py    One-time setup script — creates Inkbox identity, mailbox, webhook
pipeline/
  ink.py           Stub for the annotation pipeline (replace with your implementation)
.env.example       Required environment variables
requirements.txt   Python dependencies
```

---

## Stack

- [Inkbox.ai](https://inkbox.ai) — email identity and webhook infrastructure for AI agents
- [FastAPI](https://fastapi.tiangolo.com) — async webhook server
- [Anthropic Claude](https://anthropic.com) — powers the annotation pipeline
- [ngrok](https://ngrok.com) — local tunnel for development/demo
