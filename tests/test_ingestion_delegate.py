import pytest

from paperread.ingestion import delegate


@pytest.mark.asyncio
async def test_ingest_via_mcp_service(monkeypatch):
    captured: dict = {}

    class FakeResponse:
        status_code = 200
        text = "ok"

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, json=None):
            captured["url"] = url
            captured["json"] = json
            return FakeResponse()

    monkeypatch.setattr(delegate.httpx, "AsyncClient", FakeClient)
    monkeypatch.setattr(
        delegate.file_storage,
        "load_document",
        lambda paper_id: object(),
    )

    await delegate.ingest_via_mcp_service("p1", "sample.pdf")
    assert captured["url"].endswith("/ingest")
    assert captured["json"] == {"paper_id": "p1", "filename": "sample.pdf"}
