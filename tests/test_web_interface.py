"""Smoke tests for the web interface.

The provider-model gap that shipped earlier hid here precisely because
nothing exercised /api/state or /api/health. These stand the real server
up on a socket, hit the routes, and assert the response shapes — cheap
insurance against config/route regressions.
"""

import json
import threading
import urllib.error
import urllib.request

import pytest

from aegis.interface.engine import AegisEngine
from aegis.interface.web.health import system_health
from aegis.interface.web.server import build_server, serialize_event
from aegis.tools.base import ToolResult

from test_chat_session import make_session


@pytest.fixture
def engine(tmp_path):
    return AegisEngine(make_session(tmp_path, provider_name="spy"))


@pytest.fixture
def base_url(engine):
    server, port = build_server(engine, port=8900)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()


def _get(base, path):
    with urllib.request.urlopen(base + path, timeout=5) as response:
        return response.status, response.read()


def _get_json(base, path):
    status, body = _get(base, path)
    return status, json.loads(body)


def _post_json(base, path, payload):
    data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        base + path,
        data=data,
        headers={"Content-Type": "application/json"},
    )

    with urllib.request.urlopen(request, timeout=10) as response:
        return response.status, json.loads(response.read())


# -- routes ---------------------------------------------------------------


def test_index_page_is_served(base_url):
    status, body = _get(base_url, "/")

    assert status == 200
    assert b"Project Aegis" in body


def test_state_endpoint_shape(base_url):
    status, data = _get_json(base_url, "/api/state")

    assert status == 200
    for key in ("meta", "snapshot", "rhythm", "providers"):
        assert key in data, f"/api/state missing '{key}'"

    assert data["meta"]["owner"] == "Gavin"


def test_state_resolves_a_model(base_url):
    """The exact gap that shipped before: an active provider with no
    backing model left this empty. Guard it."""
    _, data = _get_json(base_url, "/api/state")
    snapshot = data["snapshot"]

    assert snapshot["provider"] == "spy"
    assert snapshot["model"] == "test-model"
    assert snapshot["model"], "active provider resolved no model"


def test_health_endpoint_shape(base_url):
    status, data = _get_json(base_url, "/api/health")

    assert status == 200
    for key in ("architecture", "uptime", "python"):
        assert key in data

    # memory/storage are best-effort: present as a dict or explicitly None
    assert "memory" in data


def test_send_roundtrips_events(base_url):
    status, data = _post_json(base_url, "/api/send", {"message": "hello"})

    assert status == 200
    assert isinstance(data["events"], list)


def test_empty_message_is_handled(base_url):
    status, data = _post_json(base_url, "/api/send", {"message": "   "})

    assert status == 200
    assert data["events"] == []


def test_unknown_route_is_404(base_url):
    with pytest.raises(urllib.error.HTTPError) as caught:
        _get(base_url, "/api/does-not-exist")

    assert caught.value.code == 404


def test_state_is_safe_under_concurrent_polls(base_url):
    """snapshot() runs under the cognition lock; hammering it from many
    threads must never error or deadlock."""
    errors = []

    def poll():
        try:
            status, _ = _get_json(base_url, "/api/state")
            assert status == 200
        except Exception as error:  # noqa: BLE001
            errors.append(error)

    threads = [threading.Thread(target=poll) for _ in range(12)]

    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join(timeout=10)

    assert not errors, errors


# -- units ----------------------------------------------------------------


def test_system_health_reports_expected_keys():
    health = system_health()

    assert isinstance(health["architecture"], str)
    assert isinstance(health["uptime"], str)
    # memory is a dict when the probe succeeds, otherwise None
    assert health["memory"] is None or "total_gb" in health["memory"]


def test_serialize_event_reply_and_tool():
    reply = serialize_event("reply", "hello")
    assert reply == {"kind": "reply", "text": "hello"}

    result = ToolResult(
        "list_files", True, "found 3 files", details=["a", "b"]
    )
    tool = serialize_event("tool", result)

    assert tool["kind"] == "tool"
    assert tool["tool"]["name"] == "list_files"
    assert tool["tool"]["success"] is True
    assert tool["tool"]["details"] == ["a", "b"]


# -- workspace (A4) ---------------------------------------------------------


def test_state_includes_the_workspace(base_url, engine):
    _, data = _get_json(base_url, "/api/state")

    assert data["snapshot"]["workspace"] == str(
        engine.session.config.project_root
    )


def test_workspace_endpoint_sets_a_valid_folder(
    base_url, engine, tmp_path
):
    external = tmp_path / "external"
    external.mkdir()

    status, data = _post_json(
        base_url, "/api/workspace", {"path": str(external)}
    )

    assert status == 200
    assert data["ok"] is True
    assert data["workspace"] == str(external.resolve())
    assert engine.workspace() == str(external.resolve())


def test_workspace_endpoint_refuses_system_roots(base_url, engine):
    before = engine.workspace()

    status, data = _post_json(
        base_url, "/api/workspace", {"path": "C:\\"}
    )

    assert status == 200
    assert data["ok"] is False
    assert "system or top-level" in data["error"]
    assert engine.workspace() == before


def test_workspace_endpoint_requires_a_path(base_url):
    status, data = _post_json(base_url, "/api/workspace", {})

    assert data["ok"] is False
