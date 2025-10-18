# eCourts Cause List Explorer (MVP)

This MVP delivers an end-to-end workflow for browsing and downloading Indian district court cause lists directly from the official eCourts portal. It was built to demonstrate full-stack skills under realistic constraints (captchas, legacy HTML responses, dynamic tokens) while still providing a polished, recruiter-friendly UI.

## Highlights

- **Real-time data** sourced live from `services.ecourts.gov.in` — no canned fixtures.
- **Python/FastAPI backend** wraps the portal’s AJAX endpoints, handling cookies, rotating tokens, captcha refreshes, and HTML parsing.
- **Vanilla JS frontend** with a responsive layout, progressive disclosure, and helpful feedback for multi-step downloads.
- **Sequential “download all courts” flow** that tracks progress across captcha renewals (each request to the upstream portal invalidates the previous captcha, so we guide the user through the required steps).

---

## Architecture

| Layer | Tech | Purpose |
| --- | --- | --- |
| Backend server | FastAPI | Exposes clean JSON APIs for the UI, orchestrates remote interactions, centralises session state. |
| HTTP client | `httpx.AsyncClient` | Maintains cookies/app tokens for the eCourts session; retries and timeouts managed centrally. |
| HTML parsing | BeautifulSoup4 | Converts the portal’s HTML option lists + payloads into structured objects. |
| Frontend | Static template + vanilla ES modules | Lightweight UI (no build step) with fetch-based data flows and DOMPurify sanitisation. |

### eCourts integration strategy

1. Bootstraps by fetching the official cause list page to obtain cookies, initial captcha, and state list.
2. Re-implements the portal’s AJAX calls (`fillDistrict`, `fillcomplex`, `fillCauseList`, `submitCauseList`, etc.) with the required payload flags (`ajax_req`, `app_token`).
3. Parses returned HTML fragments into structured JSON for the UI, extracting PDF links and status data.
4. Stores per-user sessions in memory so consecutive API calls reuse the same upstream session and captcha.

---

## Getting started

```bash
# 1. Create and activate a virtual environment (Python 3.10+ recommended)
python -m venv .venv
. .venv/Scripts/Activate.ps1   # on Windows PowerShell
# source .venv/bin/activate    # on macOS/Linux

# 2. Install dependencies
pip install -e .

# 3. Run the FastAPI app
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000 in your browser.

---

## Usage guide

1. **Pick the geography** – select State/UT, District, and Court Complex. Establishments appear automatically whenever the upstream portal requires them.
2. **Choose the courtroom** – the bench list mirrors what the portal returns, grouped by establishment.
3. **Select a date** – constrained to the 7 days before and 30 days after today (matching the portal’s validation).
4. **Solve captcha** – the image is streamed from the live eCourts session; solving it is intentionally manual.
5. **Download**:
   - *Single court*: click “Download for Selected Court” to fetch PDFs + raw HTML summary.
   - *Complex-wide*: check “Download sequentially…”, then click “Start Complex-wide Download”. Each captcha submission processes one bench and updates the queue. Re-enter the fresh captcha to continue until completed.

The status card shows how many courts were processed, remaining benches, and any upstream error messages.

---

## Notes & limitations

- **Captchas remain manual**. The upstream service issues a new captcha after every cause-list request and rejects automation; the UI therefore guides (but cannot automate) the process.
- **Single-process session store**. Sessions live in memory for this MVP. Restarting the server clears them. For production you’d externalise this into Redis/DB with TTLs.
- **Error handling** gracefully surfaces upstream outages, but no retry flood control is applied. Respect the judiciary’s infrastructure.
- **Testing**. Integration tests would require a controlled upstream sandbox; instead, the code is structured for easy mocking (e.g. swap the `EcourtsSession` transport).
- **Accessibility**. Captcha audio remains available via the upstream widget, but the MVP doesn’t surface playback controls directly.

---

## Next-step ideas

1. Persist session tokens in Redis and add JWT-backed authentication for multi-user deployments.
2. Capture successful downloads in a small dashboard/history for quick re-access.
3. Add PDF-to-text extraction (e.g. `pdfminer.six`) to enable keyword search inside cause lists.
4. Integrate headless browser rendering for automated captcha solving (subject to legal approval).
5. Deploy behind HTTPS with Cloudflare Workers caching read-only metadata (states, districts) to reduce upstream load.

---

## Acknowledgements

Data is sourced from the public eCourts portal operated by the eCommittee of the Supreme Court of India. Use responsibly and according to their terms. This project is for demonstration purposes only and is not affiliated with the judiciary.
