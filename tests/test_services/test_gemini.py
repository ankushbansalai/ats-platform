import json
from unittest.mock import MagicMock, patch

import pytest
from google.genai.errors import ClientError, ServerError


def _response(data: dict) -> MagicMock:
    r = MagicMock()
    r.text = json.dumps(data)
    return r


def _server_error(code=503):
    return ServerError(code, {"error": {"code": code, "message": "Service Unavailable", "status": "UNAVAILABLE"}})


def _client_error_429():
    return ClientError(429, {"error": {"code": 429, "message": "RESOURCE_EXHAUSTED: quota exceeded", "status": "RESOURCE_EXHAUSTED"}})


def _client_error_400():
    return ClientError(400, {"error": {"code": 400, "message": "Invalid request", "status": "INVALID_ARGUMENT"}})


def _mock_client(side_effect):
    client = MagicMock()
    client.models.generate_content.side_effect = side_effect
    return client


# ── success ──────────────────────────────────────────────────────────────────

def test_call_gemini_success():
    with patch("app.services.gemini.get_client", return_value=_mock_client([_response({"role": "Engineer"})])):
        from app.services.gemini import call_gemini
        result = call_gemini("contents", {}, "system", retries=1)
    assert result == {"role": "Engineer"}


def test_call_gemini_returns_parsed_json():
    payload = {"overall_score": 85, "verdict": "Strong Match"}
    with patch("app.services.gemini.get_client", return_value=_mock_client([_response(payload)])):
        from app.services.gemini import call_gemini
        result = call_gemini("contents", {}, "system", retries=1)
    assert result["overall_score"] == 85


# ── retries ───────────────────────────────────────────────────────────────────

def test_call_gemini_retries_on_503():
    with patch("app.services.gemini.get_client") as mock_get:
        with patch("app.services.gemini.time.sleep"):
            mock_client = _mock_client([_server_error(503), _response({"ok": True})])
            mock_get.return_value = mock_client
            from app.services.gemini import call_gemini
            result = call_gemini("contents", {}, "system", retries=2)
    assert result == {"ok": True}
    assert mock_client.models.generate_content.call_count == 2


def test_call_gemini_retries_on_429():
    with patch("app.services.gemini.get_client") as mock_get:
        with patch("app.services.gemini.time.sleep"):
            mock_client = _mock_client([_client_error_429(), _response({"ok": True})])
            mock_get.return_value = mock_client
            from app.services.gemini import call_gemini
            result = call_gemini("contents", {}, "system", retries=2)
    assert result == {"ok": True}
    assert mock_client.models.generate_content.call_count == 2


def test_call_gemini_raises_non_retryable_client_error():
    """400 errors (bad request) should NOT be retried — raised immediately."""
    with patch("app.services.gemini.get_client") as mock_get:
        mock_client = _mock_client([_client_error_400()])
        mock_get.return_value = mock_client
        from app.services.gemini import call_gemini
        with pytest.raises(ClientError):
            call_gemini("contents", {}, "system", retries=3)
    assert mock_client.models.generate_content.call_count == 1


def test_call_gemini_raises_after_exhausted_retries():
    """All retries fail → raises the last ServerError."""
    with patch("app.services.gemini.get_client") as mock_get:
        with patch("app.services.gemini.time.sleep"):
            mock_client = _mock_client([_server_error(503)] * 3)
            mock_get.return_value = mock_client
            from app.services.gemini import call_gemini
            with pytest.raises(ServerError):
                call_gemini("contents", {}, "system", retries=3)
    assert mock_client.models.generate_content.call_count == 3
