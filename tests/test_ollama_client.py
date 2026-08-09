import json as jsonlib
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Item, ItemAnalysis, Ranking, Source
from app.ollama_client import PROMPT_VERSION, analyze_ranked_items


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class _FakeAsyncClient:
    last_payload = None

    def __init__(self, *args, **kwargs):
        self.timeout = kwargs.get("timeout")

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    async def post(self, url, json):
        type(self).last_payload = json
        candidates = jsonlib.loads(json["messages"][0]["content"].split("Candidates: ", 1)[1])
        item_id = candidates[0]["item_id"]
        content = {
            "analyses": [
                {
                    "item_id": item_id,
                    "relevance_score": 0.87,
                    "summary": "A concise lead summary.",
                    "why_useful": "It may contain a reviewable clip.",
                    "uncertainty": "The claim is unverified.",
                    "recommended": True,
                }
            ]
        }
        return _FakeResponse({"message": {"content": jsonlib.dumps(content)}})


class OllamaAnalysisTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=self.engine)
        Session = sessionmaker(bind=self.engine)
        self.db = Session()
        source = Source(name="reddit", type="reddit", base_url="https://reddit.com")
        self.db.add(source)
        self.db.flush()
        self.item = Item(
            source_id=source.id,
            external_id="lead-1",
            title_or_text="Example streamer clip lead",
            self_text="A post describing a possible incident.",
            url="https://example.com/lead-1",
            is_video=True,
            metrics_json=jsonlib.dumps({"score": 100}),
            raw_json="{}",
        )
        self.db.add(self.item)
        self.db.flush()
        self.ranking = Ranking(
            item_id=self.item.id,
            drama_score=72,
            potential_label="high",
            reasoning="Strong topical match with media.",
        )
        self.db.add(self.ranking)
        self.db.commit()
        self.settings = SimpleNamespace(
            ollama_analysis_enabled=True,
            ollama_max_candidates=10,
            ollama_model="qwen3-64k",
            ollama_timeout_seconds=30,
            ollama_api_base="http://127.0.0.1:11434",
        )

    async def asyncTearDown(self):
        self.db.close()
        self.engine.dispose()

    async def test_structured_analysis_is_saved_and_then_reused(self):
        with patch("app.ollama_client.get_settings", return_value=self.settings), patch(
            "app.ollama_client.httpx.AsyncClient", _FakeAsyncClient
        ):
            first = await analyze_ranked_items(self.db, " example streamer ", [(self.item, self.ranking)])

        self.assertIn(self.item.id, first)
        self.assertEqual(first[self.item.id].relevance_score, 87)
        self.assertEqual(first[self.item.id].topic, "example streamer")
        self.assertEqual(first[self.item.id].prompt_version, PROMPT_VERSION)
        self.assertTrue(first[self.item.id].recommended)
        self.assertFalse(_FakeAsyncClient.last_payload["stream"])
        self.assertFalse(_FakeAsyncClient.last_payload["think"])
        self.assertEqual(_FakeAsyncClient.last_payload["format"]["type"], "object")
        self.assertEqual(self.db.query(ItemAnalysis).count(), 1)

        with patch("app.ollama_client.get_settings", return_value=self.settings), patch(
            "app.ollama_client.httpx.AsyncClient", side_effect=AssertionError("cache should avoid HTTP")
        ):
            second = await analyze_ranked_items(self.db, "example streamer", [(self.item, self.ranking)])

        self.assertEqual(second[self.item.id].id, first[self.item.id].id)
        self.assertEqual(self.db.query(ItemAnalysis).count(), 1)


if __name__ == "__main__":
    unittest.main()
