# Source Acquisition Queue

Track per-citation fetch progress for this unit's sources. This is the *queue* (what's still to do, why blocked, which Wayback snapshot was used). What is *currently local* is not written down: `./fw refs list` reports it.

When using the `robust-web-fetch` skill (if available in your agent), the four tiers escalate: curl-cffi → Wayback → Chromium print → camoufox. Record which tier succeeded in Notes, so a future re-fetch can skip dead ends.

## Status

- `queued`: not yet attempted.
- `in-progress`: currently fetching (write today's date into `Last attempt`).
- `saved-md`: stored as `<unit>/refs/<key>/text.md`.
- `saved-pdf`: stored as `<unit>/refs/<key>/<key>.pdf`.
- `blocked`: cannot be retrieved (paywall, geo-block, 404, requires login, interactive CAPTCHA, IP reputation). Record the reason in Notes.
- `superseded`: source was replaced or taken out of use (`withdrawn:` in its `SOURCE.md`). Note the replacement key.

Update `Last attempt` (YYYY-MM-DD) every time the status changes.

## Landing page vs. direct asset URL

Think-tank citations (CSIS, RAND, CNAS, FDD, etc.) usually point to a **landing page** (HTML abstract + download button), not the report PDF. Before queueing a fetch:

1. Decide whether the claim needs the report body or just the landing page. An abstract rarely supports substantive claims.
1. **Parse the landing-page DOM for the underlying asset URL** (typical: `csis-website-prod.s3.amazonaws.com/.../<slug>.pdf`, `s3.us-east-1.amazonaws.com/files.cnas.org/.../<slug>.pdf`, `rand.org/content/dam/rand/pubs/.../<slug>.pdf`). Use *that* URL with `robust-web-fetch`. S3-hosted PDFs typically clear tier 1 (curl-cffi); landing pages often need Wayback or camoufox.
1. Record both URLs: citation URL (landing page) in the bib `url =`; direct asset URL as a `% Direct report PDF: <url>` comment line above the bib entry and in this file's Notes column. A saved landing page is a stub: give its transcript `local_status: stub`.

## Job Queue

| Citation key | Source URL | Target | Status | Last attempt | Notes |
|---|---|---|---|---|---|
| `[citation_key]` | `[url]` | `.md` / `.pdf` | `[status]` | `YYYY-MM-DD` | `[tier used, snapshot ID, blocker, direct asset URL if applicable]` |

## When a job completes

1. Update this file's row: `Status` + `Last attempt`.
1. Save the artifact in `<unit>/refs/<citation_key>/`, as `text.md` or `<citation_key>.pdf`.
1. If blocked, write the reason in Notes here.
