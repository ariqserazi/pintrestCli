"""Unified Hermes MCP server for ClipSearch and Drama Clip Scout."""

import asyncio
import shutil
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from mcp.server.fastmcp import FastMCP
except ImportError as exc:  # pragma: no cover - exercised by installation diagnostics
    raise SystemExit(
        "ClipSearch MCP requires its project environment. Run `python -m pip install -e '.[hermes]'` "
        "and configure Hermes to use that environment's Python executable."
    ) from exc

from app.agent_jobs import get_job, start_job
from app.config import get_settings
from app.database import SessionLocal, init_db
from app.kiwifarms_client import collect_kiwifarms
from app.models import Item, Ranking, Run, Source
from app.ollama_client import analyze_ranked_items, ollama_health, serialize_analysis
from app.pinterest_client import (
    PinterestPin,
    download_pinterest_pin,
    pinterest_query_slug,
    search_public_pinterest,
)
from app.reddit_client import collect_reddit
from app.reports import markdown_report
from app.routers.clips import query_ranked_items, serialize_item
from app.routers.downloads import download_item_media, download_links, research_pinterest_images
from app.schemas import KiwiFarmsCollectRequest, RedditCollectRequest, XArchiveSearchRequest
from app.x_client import collect_x_from_archive_search
from app.youtube_client import YouTubeVideo, download_youtube_video, search_youtube_videos, youtube_query_slug

mcp = FastMCP("clipsearch")

SOURCE_VALUES = {"reddit", "x", "kiwifarms"}
TIME_WINDOWS = {"day", "week", "month", "year", "all"}


def _clean_topic(value: str) -> str:
    topic = " ".join(value.split()).strip()
    if not topic:
        raise ValueError("Enter a person, streamer, event, or topic to research")
    if len(topic) > 300:
        raise ValueError("Research topics must be 300 characters or fewer")
    return topic


def _clean_sources(values: list[str] | None) -> list[str]:
    sources = list(dict.fromkeys(value.strip().lower() for value in (values or ["reddit", "x", "kiwifarms"])))
    invalid = [value for value in sources if value not in SOURCE_VALUES]
    if invalid:
        raise ValueError(f"Unsupported sources: {', '.join(invalid)}")
    return sources


def _validate_time_window(value: str) -> str:
    clean = value.strip().lower()
    if clean not in TIME_WINDOWS:
        raise ValueError(f"time_window must be one of: {', '.join(sorted(TIME_WINDOWS))}")
    return clean


def _pin_result(pin: PinterestPin, index: int, local_path: str | None = None) -> dict[str, Any]:
    aspect_ratio = round(pin.width / pin.height, 4) if pin.width and pin.height else None
    return {
        "index": index,
        "pin_id": pin.pin_id,
        "title": pin.title,
        "description": pin.description,
        "pinner": pin.pinner,
        "width": pin.width,
        "height": pin.height,
        "aspect_ratio": aspect_ratio,
        "pin_url": pin.pin_url,
        "image_url": pin.image_url,
        "local_path": local_path,
    }


def _youtube_result(video: YouTubeVideo, index: int, local_path: str | None = None) -> dict[str, Any]:
    return {
        "index": index,
        "video_id": video.video_id,
        "title": video.title,
        "duration_seconds": video.duration,
        "duration": video.duration_str,
        "uploader": video.uploader,
        "view_count": video.view_count,
        "video_url": video.video_url,
        "thumbnail_url": video.thumbnail_url,
        "local_path": local_path,
    }


def _ranked_results(
    db,
    *,
    source: str,
    min_drama_score: float,
    time_window: str,
    keyword: str | None,
    has_video: bool | None,
    account: str | None,
    limit: int,
) -> list[dict[str, Any]]:
    rows = query_ranked_items(
        db=db,
        source=source,
        min_drama_score=min_drama_score,
        time_window=time_window,
        has_video=has_video,
        keyword=keyword,
        account=account,
        limit=limit,
    )
    return [serialize_item(item, ranking) for item, ranking in rows]


@mcp.tool()
async def system_status() -> dict[str, Any]:
    """Check ClipSearch, its database, download tools, source credentials, and local Ollama."""
    init_db()
    settings = get_settings()
    with SessionLocal() as db:
        counts = {
            "sources": db.query(Source).count(),
            "items": db.query(Item).count(),
            "rankings": db.query(Ranking).count(),
            "runs": db.query(Run).count(),
        }
    return {
        "ok": True,
        "service": "clipsearch",
        "project_root": str(PROJECT_ROOT),
        "database": settings.database_url,
        "download_root": str(settings.download_root_path),
        "counts": counts,
        "dependencies": {
            "yt_dlp": shutil.which("yt-dlp") is not None,
            "ffmpeg": shutil.which("ffmpeg") is not None,
        },
        "sources": {
            "reddit_api_configured": settings.reddit_configured,
            "x_api_configured": settings.x_configured,
            "kiwifarms_bridge_configured": settings.kiwifarms_bridge_configured,
            "website_fallbacks_available": True,
        },
        "ollama": await ollama_health(),
    }


@mcp.tool()
async def research_clip_leads(
    topic: str,
    sources: list[str] | None = None,
    time_window: str = "month",
    min_drama_score: float = 40,
    limit_per_source: int = 25,
    deep_search: bool = False,
    analyze_with_ollama: bool = True,
) -> dict[str, Any]:
    """Start cross-source research, ranking, and optional Ollama analysis for a person or topic."""
    clean_topic = _clean_topic(topic)
    clean_sources = _clean_sources(sources)
    clean_window = _validate_time_window(time_window)
    score = max(0.0, min(float(min_drama_score), 100.0))
    per_source = max(1, min(int(limit_per_source), 100))
    request = {
        "topic": clean_topic,
        "sources": clean_sources,
        "time_window": clean_window,
        "min_drama_score": score,
        "limit_per_source": per_source,
        "deep_search": bool(deep_search),
        "analyze_with_ollama": bool(analyze_with_ollama),
    }

    async def runner() -> dict[str, Any]:
        async def collect_one(source: str) -> tuple[str, dict[str, Any]]:
            with SessionLocal() as db:
                try:
                    if source == "reddit":
                        result = await collect_reddit(
                            db,
                            RedditCollectRequest(
                                query=clean_topic,
                                source_mode="auto",
                                limit=per_source,
                                top_comments_limit=5 if deep_search else 0,
                            ),
                        )
                    elif source == "x":
                        result = await collect_x_from_archive_search(
                            db,
                            XArchiveSearchRequest(
                                topic=clean_topic,
                                search_provider="web",
                                limit=per_source,
                            ),
                        )
                    else:
                        result = await collect_kiwifarms(
                            db,
                            KiwiFarmsCollectRequest(
                                query=clean_topic,
                                limit=per_source,
                                max_pages=min(10, max(2, per_source // 10)) if deep_search else 2,
                            ),
                        )
                    return source, result
                except Exception as exc:
                    db.rollback()
                    return source, {"status": "failed", "items_collected": 0, "error": str(exc)}

        collected_pairs = await asyncio.gather(*(collect_one(source) for source in clean_sources))
        collection = dict(collected_pairs)

        query_source = (
            clean_sources[0]
            if len(clean_sources) == 1
            else "reddit_x"
            if set(clean_sources) == {"reddit", "x"}
            else "all"
        )
        with SessionLocal() as db:
            candidate_rows = query_ranked_items(
                db=db,
                source=query_source,
                min_drama_score=score,
                time_window=clean_window,
                keyword=clean_topic,
                limit=max(20, per_source * len(clean_sources)),
            )
            candidate_rows = [
                (item, ranking)
                for item, ranking in candidate_rows
                if item.source and item.source.name in clean_sources
            ][:20]

            ollama_note = None
            analyses = {}
            if analyze_with_ollama and candidate_rows:
                try:
                    analyses = await analyze_ranked_items(db, clean_topic, candidate_rows)
                except Exception as exc:
                    db.rollback()
                    ollama_note = f"Ollama analysis was unavailable; heuristic results are still valid: {exc}"

            results = []
            for item, ranking in candidate_rows:
                entry = serialize_item(item, ranking)
                current_analysis = analyses.get(item.id)
                entry["ollama_analysis"] = serialize_analysis(current_analysis) if current_analysis else None
                results.append(entry)
            results.sort(
                key=lambda entry: (
                    bool((entry.get("ollama_analysis") or {}).get("recommended")),
                    float((entry.get("ollama_analysis") or {}).get("relevance_score") or 0),
                    float(entry.get("drama_score") or 0),
                ),
                reverse=True,
            )
        return {
            "status": "completed",
            "topic": clean_topic,
            "sources": clean_sources,
            "collection": collection,
            "result_count": len(results),
            "ollama_analyses": len(analyses),
            "ollama_note": ollama_note,
            "results": results,
        }

    return start_job("research_clip_leads", request, runner)


@mcp.tool()
def get_job_status(job_id: str) -> dict[str, Any]:
    """Get the status and eventual result of a collection, analysis, or download job."""
    result = get_job(job_id.strip())
    if not result:
        return {"ok": False, "error": "Job not found", "job_id": job_id}
    return {"ok": True, **result}


@mcp.tool()
def search_saved_leads(
    keywords: list[str] | None = None,
    source: str = "all",
    time_window: str = "month",
    min_drama_score: float = 0,
    has_video: bool | None = None,
    account: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Search already collected clip leads without making network requests."""
    clean_source = source.strip().lower()
    if clean_source not in {"reddit", "x", "reddit_x", "kiwifarms", "all"}:
        raise ValueError("source must be reddit, x, reddit_x, kiwifarms, or all")
    clean_window = _validate_time_window(time_window)
    keyword = " ".join(value.strip() for value in (keywords or []) if value.strip()) or None
    with SessionLocal() as db:
        results = _ranked_results(
            db,
            source=clean_source,
            min_drama_score=max(0.0, min(float(min_drama_score), 100.0)),
            time_window=clean_window,
            keyword=keyword,
            has_video=has_video,
            account=account,
            limit=max(1, min(int(limit), 100)),
        )
    return {"ok": True, "count": len(results), "results": results}


@mcp.tool()
def get_lead_details(item_id: int) -> dict[str, Any]:
    """Get one saved lead with comments, media, source metadata, ranking, and cached Ollama analysis."""
    with SessionLocal() as db:
        item = db.get(Item, int(item_id))
        if not item:
            return {"ok": False, "error": "Clip lead not found", "item_id": item_id}
        ranking = (
            db.query(Ranking)
            .filter(Ranking.item_id == item.id)
            .order_by(Ranking.id.desc())
            .first()
        )
        result = serialize_item(item, ranking, include_raw=True)
    return {"ok": True, "result": result}


@mcp.tool()
def generate_latest_report(source: str = "all", limit: int = 25) -> dict[str, Any]:
    """Generate a Markdown report from the latest ranked leads."""
    clean_source = source.strip().lower()
    if clean_source not in {"reddit", "x", "reddit_x", "kiwifarms", "all"}:
        raise ValueError("source must be reddit, x, reddit_x, kiwifarms, or all")
    with SessionLocal() as db:
        report = markdown_report(db, limit=max(1, min(int(limit), 100)), source=clean_source)
    return {"ok": True, "source": clean_source, "markdown": report}


@mcp.tool()
async def download_lead(item_id: int) -> dict[str, Any]:
    """Start a background download for one saved clip lead."""
    with SessionLocal() as db:
        if not db.get(Item, int(item_id)):
            return {"ok": False, "error": "Clip lead not found", "item_id": item_id}

    async def runner() -> dict[str, Any]:
        with SessionLocal() as db:
            return await download_item_media(db, int(item_id))

    return start_job("download_lead", {"item_id": int(item_id)}, runner)


@mcp.tool()
async def download_media_links(urls: list[str]) -> dict[str, Any]:
    """Start a validated background download for supported X, YouTube, Reddit, Instagram, Twitch, Kick, or Rumble links."""
    clean_urls = list(dict.fromkeys(value.strip() for value in urls if value.strip()))
    if not clean_urls:
        raise ValueError("Provide at least one media URL")
    if len(clean_urls) > 100:
        raise ValueError("At most 100 media URLs can be downloaded in one job")

    async def runner() -> dict[str, Any]:
        return await download_links(clean_urls)

    return start_job("download_media_links", {"urls": clean_urls}, runner)


@mcp.tool()
async def pinterest_search(query: str, limit: int = 8) -> dict[str, Any]:
    """Search public Pinterest for high-resolution visual reference images."""
    clean_query = _clean_topic(query)
    try:
        search_url, pins = await search_public_pinterest(clean_query, max(1, min(int(limit), 50)))
    except Exception as exc:
        detail = str(exc).strip() or type(exc).__name__
        return {
            "ok": False,
            "query": clean_query,
            "error": detail,
            "retryable": True,
            "fallback": "Use another image-search source if Pinterest is blocked on this network.",
        }
    return {
        "ok": True,
        "query": clean_query,
        "search_url": search_url,
        "count": len(pins),
        "results": [_pin_result(pin, index) for index, pin in enumerate(pins, start=1)],
        "rights_note": "Pinterest results may be copyrighted. Verify permission before republishing.",
    }


@mcp.tool()
async def pinterest_download(query: str, index: int = 1) -> dict[str, Any]:
    """Download one Pinterest search result into ClipSearch's managed download directory."""
    clean_query = _clean_topic(query)
    clean_index = int(index)
    if clean_index < 1 or clean_index > 50:
        raise ValueError("index must be between 1 and 50")
    _search_url, pins = await search_public_pinterest(clean_query, max(clean_index, 8))
    if clean_index > len(pins):
        return {"ok": False, "error": f"Index {clean_index} is outside the {len(pins)} results found"}
    pin = pins[clean_index - 1]
    target_dir = get_settings().download_root_path / "pinterest" / pinterest_query_slug(clean_query)
    stem = target_dir / f"{pinterest_query_slug(clean_query)}-{clean_index:02d}-{pin.pin_id}"
    path = await download_pinterest_pin(pin, stem)
    return {"ok": True, "result": _pin_result(pin, clean_index, str(path))}


@mcp.tool()
async def pinterest_fetch(query: str, limit: int = 5) -> dict[str, Any]:
    """Start a background search and batch download of Pinterest images."""
    clean_query = _clean_topic(query)
    clean_limit = max(1, min(int(limit), 50))

    async def runner() -> dict[str, Any]:
        return await research_pinterest_images(clean_query, clean_limit)

    return start_job("pinterest_fetch", {"query": clean_query, "limit": clean_limit}, runner)


@mcp.tool()
async def youtube_search(query: str, limit: int = 5) -> dict[str, Any]:
    """Search YouTube and return video metadata without downloading."""
    clean_query = _clean_topic(query)
    videos = await search_youtube_videos(clean_query, max(1, min(int(limit), 20)))
    return {
        "ok": True,
        "query": clean_query,
        "count": len(videos),
        "results": [_youtube_result(video, index) for index, video in enumerate(videos, start=1)],
    }


@mcp.tool()
async def youtube_download(
    query: str,
    index: int = 1,
    format: str = "mp4",
    quality: int = 720,
) -> dict[str, Any]:
    """Start a background download of one YouTube search result as MP4 or MP3."""
    clean_query = _clean_topic(query)
    clean_index = int(index)
    clean_format = format.strip().lower()
    if clean_index < 1 or clean_index > 20:
        raise ValueError("index must be between 1 and 20")
    if clean_format not in {"mp4", "mp3"}:
        raise ValueError("format must be mp4 or mp3")
    clean_quality = max(144, min(int(quality), 2160))

    async def runner() -> dict[str, Any]:
        videos = await search_youtube_videos(clean_query, max(clean_index, 5))
        if clean_index > len(videos):
            raise ValueError(f"Index {clean_index} is outside the {len(videos)} results found")
        video = videos[clean_index - 1]
        target_dir = get_settings().download_root_path / "youtube" / youtube_query_slug(clean_query)
        filename_stem = f"{youtube_query_slug(clean_query)}-{clean_index:02d}-{video.video_id}"
        path = await download_youtube_video(
            video.video_url,
            target_dir,
            filename_stem,
            clean_format,
            clean_quality,
        )
        return {"status": "success", "result": _youtube_result(video, clean_index, str(path))}

    return start_job(
        "youtube_download",
        {"query": clean_query, "index": clean_index, "format": clean_format, "quality": clean_quality},
        runner,
    )


@mcp.tool()
async def youtube_fetch(
    query: str,
    limit: int = 2,
    format: str = "mp4",
    quality: int = 720,
) -> dict[str, Any]:
    """Start a background batch download of YouTube search results."""
    clean_query = _clean_topic(query)
    clean_limit = max(1, min(int(limit), 20))
    clean_format = format.strip().lower()
    if clean_format not in {"mp4", "mp3"}:
        raise ValueError("format must be mp4 or mp3")
    clean_quality = max(144, min(int(quality), 2160))

    async def runner() -> dict[str, Any]:
        videos = await search_youtube_videos(clean_query, clean_limit)
        target_dir = get_settings().download_root_path / "youtube" / youtube_query_slug(clean_query)
        downloads = []
        for index, video in enumerate(videos, start=1):
            filename_stem = f"{youtube_query_slug(clean_query)}-{index:02d}-{video.video_id}"
            try:
                path = await download_youtube_video(
                    video.video_url,
                    target_dir,
                    filename_stem,
                    clean_format,
                    clean_quality,
                )
                downloads.append({"status": "success", **_youtube_result(video, index, str(path))})
            except Exception as exc:
                downloads.append({"status": "failed", **_youtube_result(video, index), "error": str(exc)})
        succeeded = sum(entry["status"] == "success" for entry in downloads)
        return {
            "status": "success" if succeeded == len(downloads) else "partial" if succeeded else "failed",
            "requested": clean_limit,
            "succeeded": succeeded,
            "failed": len(downloads) - succeeded,
            "downloads": downloads,
        }

    return start_job(
        "youtube_fetch",
        {"query": clean_query, "limit": clean_limit, "format": clean_format, "quality": clean_quality},
        runner,
    )


def main() -> None:
    init_db()
    mcp.run()


if __name__ == "__main__":
    main()
