"""Run the actual HTTP handlers, worker thread and SQLite DB without network or CLIs."""

import threading
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

import app

BASE = "http://127.0.0.1"
PID = "a" * 24
EID = "b" * 24
LINK = f"https://www.xiaoyuzhoufm.com/episode/{EID}"
SHOW = dict(id=PID, title="访谈", cover="", author="主播", episode_count=2)
EP = dict(id=EID, title="第一期", podcast_id=PID, podcast_title=SHOW["title"], cover="",
          url=LINK, duration=60, published="", description="简介", audio_url="https://example.org/new.mp3")
RAW = "嗯，今天，我们聊一聊。"
SCRIPT = "**主持人**：今天，我们聊一聊。"
MODEL = dict(mode="script", model="test-model", effort="high")


@pytest.fixture
def studio(monkeypatch, tmp_path):
    def download(url, path, progress):
        path.write_bytes(b"audio")
        progress(100)

    config = dict(whisper=True, ffmpeg=True, codex=True,
                  models=[{"id": MODEL["model"], "efforts": ["medium", "high"]}])
    monkeypatch.setattr(app, "DATA", tmp_path)
    monkeypatch.setattr(app.pipeline, "settings", lambda: config)
    monkeypatch.setattr(app.xyz, "resolve_episode", Mock(return_value=EP))
    monkeypatch.setattr(app.xyz, "download_audio", Mock(side_effect=download))
    monkeypatch.setattr(app.xyz, "resolve_podcast", Mock(return_value=SHOW))
    monkeypatch.setattr(app.pipeline, "transcribe", Mock(return_value=RAW))
    monkeypatch.setattr(app.pipeline, "polish", Mock(return_value=SCRIPT))
    return config


@pytest.fixture
def client(studio):
    with TestClient(app.app, base_url=BASE) as api:
        yield api


def submit(api, **fields):
    response = api.post("/api/tasks", json=fields)
    assert response.status_code == 202, response.text
    return response.json()["id"]


def finished(api, key):
    worker = app.app.state.studio.worker
    worker.join(timeout=10)
    assert not worker.is_alive()
    return api.get(f"/api/tasks/{key}").json()


def test_second_server_cannot_share_an_active_workspace(client):
    with pytest.raises(RuntimeError, match="已在运行"), TestClient(app.app, base_url=BASE):
        pytest.fail("另一服务实例取得了正在使用的数据目录")
    assert client.get("/api/state").status_code == 200


def test_busy_rejects_second_submission_and_cancel_releases_lock(client, tmp_path):
    entered = threading.Event()

    def transcribe(audio, directory, progress, cancel):
        progress(30)
        entered.set()
        assert cancel.wait(timeout=10)
        raise InterruptedError()

    app.pipeline.transcribe.side_effect = transcribe
    key = submit(client, url=LINK, mode="raw")
    assert entered.wait(timeout=10)
    endpoint = f"/api/tasks/{key}"
    active = client.get(endpoint).json()
    assert (active["phase"], active["progress"]) == ("transcribe", 30)
    assert client.post("/api/tasks", json=dict(url=LINK, **MODEL)).status_code == 409
    assert client.delete(endpoint).status_code == 409
    assert client.post(endpoint + "/cancel").status_code == 200
    assert finished(client, key)["status"] == "canceled"
    assert client.post(endpoint + "/cancel").status_code == 409
    assert not list(tmp_path.glob("episode-*"))
    app.pipeline.transcribe.side_effect = None
    again = submit(client, source_id=key, mode="raw")
    assert again == key
    assert finished(client, again)["raw"] == RAW
    app.pipeline.polish.assert_not_called()


def test_failed_polish_preserves_raw_then_reuses_it_without_whisper(client, studio):
    app.pipeline.polish.side_effect = RuntimeError("模型暂不可用")
    key = submit(client, url=LINK, **MODEL)
    failed = finished(client, key)
    assert failed["status"] == "failed" and failed["error"] == "模型暂不可用"
    assert failed["raw"] == RAW and failed["has_raw"] and not failed["has_script"]
    app.pipeline.polish.side_effect = None
    studio.update(whisper=False, ffmpeg=False)
    retry = submit(client, source_id=key, **MODEL)
    assert retry == key
    result = finished(client, retry)
    assert result["status"] == "done" and result["script"] == SCRIPT and not result["error"]

    app.pipeline.polish.return_value = "第二版"
    version = submit(client, source_id=key, **(MODEL | {"effort": "medium"}))
    assert version != key and finished(client, version)["script"] == "第二版"
    assert client.get(f"/api/tasks/{key}").json()["script"] == SCRIPT
    assert [call.args[2:4] for call in app.pipeline.polish.call_args_list] == [
        ("test-model", "high"), ("test-model", "high"), ("test-model", "medium")]
    app.xyz.resolve_episode.assert_called_once_with(LINK)
    app.xyz.download_audio.assert_called_once()
    app.pipeline.transcribe.assert_called_once()


def test_empty_transcription_fails_before_polish(client):
    app.pipeline.transcribe.return_value = "  "
    task = finished(client, submit(client, url=LINK, **MODEL))
    assert task["status"] == "failed" and not task["has_raw"]
    assert "Whisper" in task["error"]
    app.pipeline.polish.assert_not_called()


def test_follow_expand_cached_feed_and_transcribe_without_link(client, monkeypatch):
    older = EP | dict(id="rss-" + "c" * 24, audio_url="https://example.org/old.mp3")

    def catalogue(pid, *, full):
        return dict(episodes=[EP, older] if full else [EP], total=2, complete=full, podcast=SHOW)

    lookup = Mock(side_effect=catalogue)
    monkeypatch.setattr(app.xyz, "list_episodes", lookup)
    endpoint = f"/api/podcasts/{PID}/episodes"
    assert client.get(endpoint).status_code == 404
    for _ in range(2):
        assert client.post("/api/podcasts", json={"url": LINK}).json() == SHOW
    assert client.get("/api/state").json()["podcasts"] == [SHOW]
    assert not client.get(endpoint).json()["complete"]
    expanded = client.get(endpoint + "?full=true").json()
    assert expanded["complete"] and len(expanded["episodes"]) == 2
    assert "audio_url" not in expanded["episodes"][0]
    assert client.get(endpoint).json() == expanded and lookup.call_count == 2

    source = dict(podcast_id=PID, episode_id=older["id"], mode="raw")
    assert finished(client, submit(client, **source))["raw"] == RAW
    app.xyz.resolve_episode.assert_not_called()
    assert app.xyz.download_audio.call_args.args[0] == older["audio_url"]
    assert client.delete(f"/api/podcasts/{PID}").status_code == 200
    assert client.get("/api/state").json()["podcasts"] == []
    assert client.post("/api/tasks", json=source).status_code == 404


def test_database_survives_restart_and_recovers_interrupted_tasks(studio):
    with TestClient(app.app, base_url=BASE) as client:
        client.post("/api/podcasts", json={"url": LINK})
        key = submit(client, url=LINK, **MODEL)
        assert finished(client, key)["status"] == "done"
        summary = client.get("/api/state").json()["tasks"][0]
        assert "raw" not in summary and "script" not in summary
        # Simulate a process that exited after starting a second task.
        app.app.state.studio.db.save(summary | dict(id="interrupted", status="running"))
    with TestClient(app.app, base_url=BASE) as client:
        assert client.get("/api/state").json()["podcasts"] == [SHOW]
        assert client.get("/api/tasks/interrupted").json()["status"] == "failed"
        endpoint = f"/api/tasks/{key}"
        assert client.get(endpoint).json()["script"] == SCRIPT
        assert client.delete(endpoint).status_code == 200
        assert client.get(endpoint).status_code == 404


def test_local_origin_and_model_checks_precede_any_external_call(client, studio):
    payload = dict(url=LINK, **MODEL)
    assert client.post("/api/tasks", json=payload, headers={"origin": "https://example.org"}).status_code == 403
    assert client.get("/api/state", headers={"host": "example.org"}).status_code == 400
    for invalid in ({"model": "unknown"}, {"effort": "unknown"}):
        assert client.post("/api/tasks", json=payload | invalid).status_code == 400
    studio["codex"] = False
    assert client.post("/api/tasks", json=payload).status_code == 409
    app.xyz.resolve_episode.assert_not_called()
    assert finished(client, submit(client, url=LINK, mode="raw"))["status"] == "done"
