# ClipSearch / Drama Clip Scout

ClipSearch is a local research and media workflow for Hermes Agent. It can collect possible streamer clip leads from Reddit, X, and Kiwi Farms; rank and search saved leads; download supported media; research Pinterest images; and search or download YouTube videos.

The project has three interfaces:

- `clipsearch`: terminal commands, diagnostics, and a local API launcher.
- `clipsearch-mcp`: the preferred structured tool server for Hermes Agent.
- Drama Clip Scout: a FastAPI dashboard and API at `http://127.0.0.1:8787/ui`.

All source material is treated as an unverified research lead. Review the original source before making a claim, and verify usage rights before republishing downloaded media.

## Choose your installation

| Your situation | Choose | What it installs or starts |
| --- | --- | --- |
| You want ClipSearch working with Hermes and local Ollama on one computer | **Installation A — Native (recommended)** | Hermes, Ollama, `qwen3-64k`, ClipSearch, the Hermes skill, and the MCP connection |
| You already manage Hermes/Ollama and specifically want the ClipSearch web app in Docker | **Installation B — Docker app only** | Only the `drama-clip-scout` web/API container; it does not install or configure Hermes or Ollama |
| You are developing the project and want to configure every component yourself | **Installation C — Manual native setup** | The same native components as Installation A, but through individual commands |

**Most users should choose Installation A.** Installation A and Installation B are separate ways to run ClipSearch. Do not run the Docker setup after the native installer unless you intentionally want a second ClipSearch app instance.

> **Quick answer:** On macOS, run `./install-hermes-mac.sh`. On Windows, run `install-hermes-windows.bat`. The `setup` and `start` scripts are only for the optional Docker app.

## Installation A — Native Hermes + Ollama (recommended)

Docker is not required for this installation.

Ollama must be running at `http://127.0.0.1:11434`. The recommended operational model is `qwen3-64k`; the project uses it only for a bounded second-pass analysis of top-ranked leads.

The native installer is the complete setup: it installs or reuses Hermes, Ollama, and Python; creates `.venv`; installs ClipSearch; creates the `qwen3-64k` Ollama model; copies the Hermes skill; registers the MCP server; and runs health checks. Existing `.env`, saved research, downloads, and unrelated Hermes settings are preserved.

### Installation A on macOS

Open Terminal in the cloned project and run:

```bash
chmod +x install-hermes-mac.sh
./install-hermes-mac.sh
```

The macOS installer uses Homebrew only when Ollama or a compatible Python is missing. If Homebrew is unavailable, it prints the official manual prerequisite instead of installing a package manager without permission.

### Installation A on Windows

Open Command Prompt in the cloned project and run:

```bat
install-hermes-windows.bat
```

The Windows installer reuses Hermes's managed Python when possible and uses `winget` when Ollama or Python 3.11 is otherwise missing. Both installers use the official Hermes Agent installer when Hermes is missing. The Ollama download is several gigabytes, so the first installation can take a while; later runs reuse the local model.

### Verify Installation A

These commands check the native installation without changing it:

```bash
./install-hermes-mac.sh --check
```

```bat
install-hermes-windows.bat --check
```

Restart Hermes Desktop or open a new session after installation. The installed skill is named `clipsearch-scout`.

## Installation B — Docker web app only (optional)

Choose this only when you specifically want the FastAPI dashboard and API in Docker. It requires Docker Desktop or Docker Engine. It **does not install Hermes, install Ollama, register the ClipSearch MCP server, or install the Hermes skill**. If a Docker container named `hermes` already exists, the setup script only connects it to the shared `drama-net` network.

On macOS or Linux:

```bash
./setup.sh
./start.sh
```

On Windows Command Prompt:

```bat
setup.bat
start.bat
```

The Docker app opens at `http://127.0.0.1:8787/ui` and reaches an Ollama instance running on the host through `host.docker.internal`. Use Installation A instead if your goal is the simplest complete Hermes integration.

## Script reference

### Installation A scripts — native Hermes + Ollama

| macOS | Windows | What it does |
| --- | --- | --- |
| `install-hermes-mac.sh` | `install-hermes-windows.bat` | Installs or reuses Hermes, Ollama, and Python; creates `.venv`; installs the `clipsearch-scout` skill; creates the `qwen3-64k` Ollama model; registers the `clipsearch` MCP server; and verifies the integration. The macOS script only supports macOS. |
| `install-hermes-mac.sh --check` | `install-hermes-windows.bat --check` | Checks the existing native installation without changing it. |

### Installation B scripts — Docker app only

| macOS/Linux | Windows | What it does |
| --- | --- | --- |
| `setup.sh` | `setup.bat` | Prepares the Docker network, connects an existing container named `hermes` when present, creates `.env` from `.env.example` if needed, and creates `data/`. It does not start the app. |
| `start.sh` | `start.bat` | Builds and starts the `drama-clip-scout` Docker service, then prints the dashboard and API addresses. Run the matching setup script first. |
| `stop.sh` | `stop.bat` | Stops only `drama-clip-scout`; Hermes and local data are left alone. |
| `update.sh` | `update.bat` | Rebuilds and recreates only the ClipSearch container while preserving Hermes and `./data`. Run `git pull` first when updating from GitHub. |
| `logs.sh` | `logs.bat` | Follows live logs from the ClipSearch container. Press `Ctrl+C` to stop following logs; the container keeps running. |
| `reset-container.sh` | `reset-container.bat` | Stops and removes only the ClipSearch container. It preserves the SQLite database, downloads, and Hermes installation. The printed database-removal command is informational and is not executed. |

### Collection helpers — use after either app is running

| macOS/Linux | Windows | What it does |
| --- | --- | --- |
| `collect_all.sh` | `collect_all.bat` | Tells a running local API to collect from every configured research source. |
| `collect_reddit.sh` | `collect_reddit.bat` | Tells a running local API to collect Reddit leads using the current configuration. |
| `collect_x.sh` | `collect_x.bat` | Tells a running local API to collect X leads using the current configuration. |

Run shell scripts from Terminal with `./script-name.sh`. Run batch files from Command Prompt with `script-name.bat`. The collection scripts require ClipSearch to already be running at `http://127.0.0.1:8787`; sources that require credentials also need those values configured in `.env`.

## Installation C — Manual native setup (advanced)

```bash
cd /absolute/path/to/pintrestCli

python3.11 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e '.[hermes]'

source .venv/bin/activate
clipsearch doctor
```

The remaining examples assume the project virtual environment is activated. The MCP registration deliberately uses its absolute executable path so Hermes never falls back to an incompatible system Python package.

Register the unified MCP server:

```bash
hermes mcp add clipsearch \
  --command "$PWD/.venv/bin/clipsearch-mcp"

hermes mcp test clipsearch
hermes mcp remove pinterest_cli
```

Install the bundled workflow skill, then merge the shown settings into `~/.hermes/config.yaml`:

```bash
mkdir -p ~/.hermes/skills/clipsearch-scout
cp hermes/clipsearch-scout/SKILL.md ~/.hermes/skills/clipsearch-scout/SKILL.md
```

```yaml
skills:
  preload:
    - clipsearch-scout
tools:
  tool_search:
    enabled: auto
```

Hermes discovers the following agent-oriented tools:

- `system_status`
- `research_clip_leads`
- `get_job_status`
- `search_saved_leads`
- `get_lead_details`
- `generate_latest_report`
- `download_lead`
- `download_media_links`
- `pinterest_search`, `pinterest_download`, `pinterest_fetch`
- `youtube_search`, `youtube_download`, `youtube_fetch`

Collection and large downloads return a job ID. Hermes should call `get_job_status` until the job is `completed` or `failed`.

For a faster project-focused Hermes session with only the ClipSearch toolset loaded:

```bash
hermes -t clipsearch --skills clipsearch-scout
```

## Example Hermes requests

```text
Research streamer apology clips from the last month across Reddit and X.
Show me the strongest saved video leads about the event.
Download lead 42 and tell me where it was saved.
Find five Pinterest references for a moody late-night streaming setup.
Search YouTube for the topic and download result two as a 720p MP4.
Download these GetYarn, PlayPhrase, Vlipsy, and ClipEngine clip links and tell me where each file was saved: [paste links].
Generate the latest Reddit + X report.
```

### Supported media links

The `download_media_links` Hermes tool and the web dashboard accept up to 100 mixed links. In addition to X/Twitter, YouTube, Reddit, Instagram, Twitch, Kick, and Rumble, the direct clip downloader supports:

| Site | Accepted link |
| --- | --- |
| GetYarn | A `getyarn.io/yarn-clip/<uuid>` clip page |
| PlayPhrase | A direct `playphrase.me/video-download/...mp4` link |
| Vlipsy | A `vlipsy.com/clips/<title>-<clip-id>` clip page |
| ClipEngine | A `clipengine.xyz/video/<slug>` page or `video.html?id=<uuid>` link |

Clip pages are converted to their site-hosted MP4 URLs and streamed with a 512 MB safety limit. Redirects are restricted to each service's known media hosts. A site can still temporarily reject automated requests or change its URL format; those cases return a per-link error without stopping the rest of the batch. Only download media you are allowed to use.

## CLI

Check the complete local integration:

```bash
clipsearch doctor
clipsearch doctor --json --pretty
```

Run the web application locally without Docker:

```bash
clipsearch serve
```

Pinterest and YouTube commands remain available:

```bash
clipsearch pinterest search "abandoned Japanese shopping mall" --limit 5 --json --pretty
clipsearch pinterest download --query "abandoned Japanese shopping mall" --index 1 --json --pretty

clipsearch youtube search "Python tutorial in 100 seconds" --limit 3 --json --pretty
clipsearch youtube download --query "Python tutorial in 100 seconds" --index 1 --format mp4 --quality 720 --json --pretty
```

Pinterest requires direct access to `www.pinterest.com` and `i.pinimg.com`. If those hosts are blocked or time out, the MCP search tool returns a structured result with `ok: false`, `retryable: true`, and a fallback recommendation instead of disconnecting or returning an empty error. YouTube search remains independent of Pinterest availability.

## Open the web application

After **Installation A or C (native)**, start the app with:

```bash
clipsearch serve
open http://127.0.0.1:8787/ui
```

After **Installation B (Docker app only)**, the app is started by the Docker scripts:

```bash
./setup.sh
./start.sh
```

Both modes store the database and downloads under `./data`. The Docker network named `drama-net` is created by `setup.sh`. API credentials are optional because public website fallbacks are available; add credentials to the ignored `.env` only when needed.

## Ollama analysis

The deterministic ranking algorithm always runs first. Ollama then analyzes at most the configured number of top candidates and returns a concise relevance score, summary, usefulness explanation, uncertainty statement, and recommendation. Results are cached in SQLite by item content, topic, model, and prompt version. Relevance scores use a 0–100 scale; fractional model output such as `0.85` is normalized to `85` before storage.

Configuration variables:

```dotenv
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen3-64k
OLLAMA_ANALYSIS_ENABLED=true
OLLAMA_TIMEOUT_SECONDS=120
OLLAMA_MAX_CANDIDATES=10
```

When running the application inside Docker, use `http://host.docker.internal:11434` instead.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

Verification covers the CLI, source parsers and storage, dashboard behavior, URL normalization, download fallbacks, MCP discovery, background jobs, and Ollama response handling.

## Verified local status

Last verified on August 9, 2026 with Hermes Agent 0.20.0, Ollama 0.32.3, and `qwen3-64k`:

| Check | Result |
| --- | --- |
| Unit and integration suite | 95 tests passed |
| `clipsearch doctor` | Database, yt-dlp, ffmpeg, MCP SDK, Ollama, and download root healthy |
| Hermes MCP connection | Connected in about 0.6 seconds; all 14 tools discovered |
| Real Hermes tool call | `OK model=qwen3-64k items=0` in about 9 seconds using the focused toolset |
| Real Ollama structured analysis | Completed in about 3 seconds; fractional score normalized to `85.0` |
| FastAPI | `/health`, `/ui`, and `/openapi.json` returned HTTP 200 |
| YouTube MCP search | Returned live video metadata successfully |
| Pinterest MCP search | Local network blocked Pinterest hosts; structured retryable error returned correctly |

The live smoke tests do not download media or modify saved research. Source collection can still require network availability, and Reddit/X credentials remain optional because their public fallbacks are supported.

## Main modules

| Path | Purpose |
| --- | --- |
| `app/mcp_server.py` | Unified Hermes MCP tools |
| `app/agent_jobs.py` | Persistent background job state |
| `app/ollama_client.py` | Cached structured Ollama analysis |
| `app/reddit_client.py` | Reddit API and public website collection |
| `app/x_client.py` | X API, public page, archive, and web discovery |
| `app/kiwifarms_client.py` | Public bridge and guest-search collection |
| `app/routers/downloads.py` | Managed media downloads and screenshots |
| `app/ranking.py` | Deterministic first-pass ranking |
| `app/main.py` | FastAPI application |
| `hermes/clipsearch-scout/SKILL.md` | Hermes workflow guidance |
