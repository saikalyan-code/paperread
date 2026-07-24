"""Tests for GROBID client health check."""

from paperread.ingestion.grobid_client import grobid_is_alive


def test_grobid_is_alive_ok(monkeypatch):
    class FakeResponse:
        status_code = 200
        text = "true"

    class FakeClient:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            assert url.endswith("/api/isalive")
            return FakeResponse()

    monkeypatch.setattr("paperread.ingestion.grobid_client.httpx.Client", lambda timeout: FakeClient())
    result = grobid_is_alive()
    assert result["ok"] is True
    assert result["status_code"] == 200
