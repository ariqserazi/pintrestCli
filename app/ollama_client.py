import hashlib
import json
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Item, ItemAnalysis, Ranking

PROMPT_VERSION = "clip-lead-v1"

ANALYSIS_SCHEMA = {
    "type": "object",
    "properties": {
        "analyses": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "item_id": {"type": "integer"},
                    "relevance_score": {
                        "type": "number",
                        "minimum": 0,
                        "maximum": 100,
                        "description": "An integer-like score from 0 to 100, never a 0-to-1 fraction.",
                    },
                    "summary": {"type": "string"},
                    "why_useful": {"type": "string"},
                    "uncertainty": {"type": "string"},
                    "recommended": {"type": "boolean"},
                },
                "required": [
                    "item_id",
                    "relevance_score",
                    "summary",
                    "why_useful",
                    "uncertainty",
                    "recommended",
                ],
            },
        }
    },
    "required": ["analyses"],
}


def _content_hash(item: Item) -> str:
    payload = {
        "title": item.title_or_text,
        "body": item.self_text,
        "metrics": item.metrics_json,
        "url": item.url,
        "media": [entry.url for entry in item.media if entry.url],
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=True).encode()
    return hashlib.sha256(encoded).hexdigest()


def serialize_analysis(analysis: ItemAnalysis) -> dict[str, Any]:
    return {
        "model": analysis.model,
        "topic": analysis.topic,
        "relevance_score": analysis.relevance_score,
        "summary": analysis.summary,
        "why_useful": analysis.why_useful,
        "uncertainty": analysis.uncertainty,
        "recommended": analysis.recommended,
        "created_at": analysis.created_at.isoformat() if analysis.created_at else None,
    }


async def ollama_health() -> dict[str, Any]:
    settings = get_settings()
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get(f"{settings.ollama_api_base}/api/version")
            response.raise_for_status()
            version = response.json().get("version")
            tags = await client.get(f"{settings.ollama_api_base}/api/tags")
            tags.raise_for_status()
            models = [entry.get("name") for entry in tags.json().get("models", []) if entry.get("name")]
        return {
            "available": True,
            "version": version,
            "configured_model": settings.ollama_model,
            "configured_model_available": any(
                name == settings.ollama_model or name == f"{settings.ollama_model}:latest" for name in models
            ),
            "models": models,
        }
    except Exception as exc:
        return {
            "available": False,
            "configured_model": settings.ollama_model,
            "error": str(exc),
        }


async def analyze_ranked_items(
    db: Session,
    topic: str,
    rows: list[tuple[Item, Ranking]],
) -> dict[int, ItemAnalysis]:
    settings = get_settings()
    clean_topic = " ".join(topic.split()).strip()[:300]
    selected = rows[: max(1, min(settings.ollama_max_candidates, 20))]
    if not selected or not settings.ollama_analysis_enabled:
        return {}

    cached: dict[int, ItemAnalysis] = {}
    missing: list[tuple[Item, Ranking, str]] = []
    for item, ranking in selected:
        content_hash = _content_hash(item)
        analysis = (
            db.query(ItemAnalysis)
            .filter(
                ItemAnalysis.item_id == item.id,
                ItemAnalysis.model == settings.ollama_model,
                ItemAnalysis.prompt_version == PROMPT_VERSION,
                ItemAnalysis.content_hash == content_hash,
                ItemAnalysis.topic == clean_topic,
            )
            .order_by(ItemAnalysis.created_at.desc())
            .first()
        )
        if analysis:
            cached[item.id] = analysis
        else:
            missing.append((item, ranking, content_hash))

    if not missing:
        return cached

    candidates = []
    for item, ranking, _content_hash_value in missing:
        candidates.append(
            {
                "item_id": item.id,
                "source": item.source.name if item.source else "unknown",
                "title_or_text": (item.title_or_text or "")[:700],
                "body": (item.self_text or "")[:1000],
                "author": item.author_name,
                "created_time": item.created_time.isoformat() if item.created_time else None,
                "heuristic_score": ranking.drama_score,
                "heuristic_reason": ranking.reasoning[:500],
                "has_media": bool(item.is_video or item.media),
            }
        )

    prompt = (
        "You are a careful research assistant ranking possible streamer clip leads. "
        "Evaluate relevance to the topic, not whether allegations are true. Treat every item as unverified. "
        "Use concise summaries, clearly state uncertainty, and recommend only items that appear useful to review.\n\n"
        f"Research topic: {clean_topic}\n\n"
        f"Candidates: {json.dumps(candidates, ensure_ascii=True)}"
    )
    payload = {
        "model": settings.ollama_model,
        "messages": [{"role": "user", "content": prompt}],
        "format": ANALYSIS_SCHEMA,
        "stream": False,
        "think": False,
        "keep_alive": "10m",
        "options": {"temperature": 0},
    }
    async with httpx.AsyncClient(timeout=settings.ollama_timeout_seconds) as client:
        response = await client.post(f"{settings.ollama_api_base}/api/chat", json=payload)
        response.raise_for_status()
        content = response.json().get("message", {}).get("content", "")
    result = json.loads(content)
    by_id = {
        int(entry["item_id"]): entry
        for entry in result.get("analyses", [])
        if isinstance(entry, dict) and str(entry.get("item_id", "")).isdigit()
    }

    for item, _ranking, content_hash in missing:
        entry = by_id.get(item.id)
        if not entry:
            continue
        relevance = float(entry.get("relevance_score", 0))
        if 0 < relevance <= 1:
            relevance *= 100
        relevance = max(0.0, min(relevance, 100.0))
        analysis = ItemAnalysis(
            item_id=item.id,
            model=settings.ollama_model,
            prompt_version=PROMPT_VERSION,
            content_hash=content_hash,
            topic=clean_topic,
            relevance_score=relevance,
            summary=str(entry.get("summary") or "")[:2000],
            why_useful=str(entry.get("why_useful") or "")[:2000],
            uncertainty=str(entry.get("uncertainty") or "")[:2000],
            recommended=bool(entry.get("recommended")),
            raw_json=json.dumps(entry, ensure_ascii=True),
        )
        db.add(analysis)
        db.flush()
        cached[item.id] = analysis
    db.commit()
    return cached
