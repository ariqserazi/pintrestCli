---
name: clipsearch-scout
description: Research streamer clip leads across Reddit, X, and Kiwi Farms; rank and inspect saved leads; download supported media; and find Pinterest or YouTube references through the local ClipSearch MCP server.
---

# ClipSearch Scout

Use the `mcp_clipsearch_*` tools for clip-lead research, saved-result search, reports, media downloads, Pinterest images, and YouTube. Prefer these structured tools over terminal commands.

## Research workflow

1. Call `mcp_clipsearch_system_status` when availability is uncertain.
2. Call `mcp_clipsearch_research_clip_leads` with a clear person, event, or topic.
3. The research tool returns a job ID. Poll `mcp_clipsearch_get_job_status` until it is `completed` or `failed`.
4. Present a concise shortlist with item IDs, sources, original URLs, heuristic scores, and Ollama relevance when available.
5. Treat all collected material as unverified. Never present allegations as facts.
6. Use `mcp_clipsearch_get_lead_details` before making a detailed recommendation.

Use fast search for an initial request. Enable deep search only when the user asks for broader coverage or the first pass is weak.

## Downloads

- Use `mcp_clipsearch_download_lead` for a saved item ID.
- Use `mcp_clipsearch_download_media_links` for supported links from X, YouTube, Reddit, Instagram, Twitch, Kick, Rumble, GetYarn, PlayPhrase, Vlipsy, and ClipEngine.
- For GetYarn, Vlipsy, and ClipEngine, pass the clip or video page URL. PlayPhrase requires its direct `/video-download/...mp4` link rather than a search page.
- Downloads return job IDs; poll them with `mcp_clipsearch_get_job_status`.
- Report the saved path and original source URL.
- Do not claim downloaded media is copyright-free.

## Pinterest and YouTube

- Search before downloading so the user can select a useful result.
- Use `mcp_clipsearch_pinterest_search` for image references and retain each `pin_url`.
- Use `mcp_clipsearch_youtube_search` for videos and retain the uploader and `video_url`.
- Pinterest batch fetches and YouTube downloads are background jobs.

## Saved research

Use `mcp_clipsearch_search_saved_leads` when the user asks about previously collected material. This is fast and does not make source-network requests. Use `mcp_clipsearch_generate_latest_report` when a Markdown handoff is more useful than individual cards.
