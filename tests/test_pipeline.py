import json
import os
import sys
import threading

import pytest

import pipeline


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    for key in (
        "CODEX_MODELS", "WHISPER_DEVICE", "WHISPER_MODEL", "WHISPER_LANGUAGE",
        "WHISPER_BIN", "FFMPEG_BIN", "CODEX_BIN",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))


def test_model_cache_and_config(tmp_path, monkeypatch):
    (tmp_path / "config.toml").write_text('model="local"\nmodel_reasoning_effort="high"')
    cache = {"models": [
        {"slug": "hidden", "visibility": "hide"},
        {"slug": "quick", "supported_reasoning_levels": ["low"]},
        {"slug": "local", "supported_reasoning_levels": [{"effort": "high"}]},
    ]}
    (tmp_path / "models_cache.json").write_text(json.dumps(cache))
    prefs = pipeline.settings()
    assert prefs["default_model"] == "local"
    assert prefs["default_effort"] == "high"
    assert prefs["models"] == [
        {"id": "local", "efforts": ["high"]}, {"id": "quick", "efforts": ["low"]},
    ]
    monkeypatch.setenv("CODEX_MODELS", "quick, custom/model, --skip-git-repo-check")
    prefs = pipeline.settings()
    assert prefs["default_model"] == "quick"
    assert prefs["default_effort"] == "low"
    assert [m["id"] for m in prefs["models"]] == ["quick", "custom/model"]
    (tmp_path / "models_cache.json").write_text("{")
    assert pipeline.settings()["models"][0]["efforts"]


def test_chunking_preserves_original_text():
    size = pipeline._CHUNK_SIZE
    text = ("大家好，很高兴认识你们。\n" * size) + "x" * (size + 1)
    pieces = pipeline._split(text)
    assert "".join(pieces) == text
    assert all(0 < len(piece) <= size for piece in pieces)
    assert pieces[0].endswith("。")


@pytest.fixture
def command(monkeypatch, tmp_path):
    if os.name == "nt":
        pytest.skip("Fake executables use POSIX shebangs")

    def create(name, script):
        path = tmp_path / name
        path.write_text(
            f"#!{sys.executable}\nimport sys, os, json, time\nfrom pathlib import Path\n"
            "args = sys.argv[1:]\ndef value(key): return args[args.index(key) + 1]\n" + script,
            encoding="utf-8",
        )
        path.chmod(0o755)
        monkeypatch.setenv(name.upper() + "_BIN", str(path))

    create("ffmpeg", "pass")
    monkeypatch.setenv("CODEX_MODELS", "local")
    return create


def test_whisper_output_and_progress(command, tmp_path, monkeypatch):
    monkeypatch.setenv("WHISPER_MODEL", "small")
    monkeypatch.setenv("WHISPER_DEVICE", "cpu")
    command("whisper", """
import shutil
assert shutil.which('ffmpeg') == os.environ['FFMPEG_BIN']
assert value('--model') == 'small' and value('--language') == 'zh'
assert value('--output_format') == 'txt' and value('--device') == 'cpu'
sys.stderr.write('100%|download|1GiB/s\\r37%|test|45 frames/s\\r100%|test|50 frames/s')
target = Path(value('--output_dir')) / (Path(args[0]).stem + '.txt')
target.write_text('第一段\\n第二段\\n', encoding='utf-8')
""")
    updates = []
    transcript = pipeline.transcribe(
        tmp_path / "测试 01.mp3", tmp_path, updates.append, threading.Event()
    )
    assert transcript == "第一段\n第二段"
    assert updates == [0, 37, 100]
    assert not list(tmp_path.rglob("*.txt"))


def test_skipped_audio_is_error_even_if_whisper_exits_zero(command, tmp_path, monkeypatch):
    monkeypatch.setenv("WHISPER_LANGUAGE", "auto")
    command("whisper", """
assert '--language' not in args
sys.stderr.write('Failed to load audio: some private information')
""")
    with pytest.raises(RuntimeError, match="解码") as exc:
        pipeline.transcribe(tmp_path / "x.mp3", tmp_path, lambda p: None, threading.Event())
    assert "private" not in str(exc.value)


def test_cancellation_stops_whisper(command, tmp_path):
    command("whisper", """
sys.stderr.write('50%|test|45 frames/s\\r')
sys.stderr.flush()
time.sleep(3)
""")
    cancel = threading.Event()
    with pytest.raises(RuntimeError, match="取消"):
        pipeline.transcribe(
            tmp_path / "x.mp3", tmp_path, lambda p: cancel.set() if p else None, cancel,
        )


def test_polish_uses_stdin_and_passes_context_between_parts(command, tmp_path):
    (tmp_path / "config.toml").write_text('[mcp_servers.demo]\ncommand="false"')
    command("codex", """
assert args[0] == 'exec' and args[-1] == '-'
assert value('--model') == 'local' and 'model_reasoning_effort="high"' in args
assert value('--sandbox') == 'read-only'
assert 'mcp_servers.demo.enabled=false' in args and 'features.shell_tool=false' in args
prompt = json.loads(sys.stdin.buffer.read().decode().splitlines()[-1])
assert prompt['单集'] == '节目标题'
if prompt['位置'] == '1/2':
    assert prompt['后文开头'] == '下一段'
    assert prompt['前文末尾'] == ''
    result = '**主持人**：你好。'
else:
    assert prompt['本段原稿'] == '下一段'
    assert prompt['前文末尾'] == '**主持人**：你好。'
    result = '**嘉宾**：你好。'
Path(value('--output-last-message')).write_text(result, encoding='utf-8')
""")
    updates = []
    answer = pipeline.polish(
        "前" * pipeline._CHUNK_SIZE + "下一段", {"title": "节目标题"},
        "local", "high", tmp_path, updates.append, threading.Event(),
    )
    assert answer == "**主持人**：你好。\n\n**嘉宾**：你好。"
    assert updates == [0, 50, 100]
    assert not list(tmp_path.rglob("speech.md"))


def test_polish_validates_arguments_and_detects_login_failure(command, tmp_path):
    command("codex", "sys.stderr.write('401 unauthorized'); sys.exit(1)")
    for model, effort in [("bad", "high"), ("local", "bad")]:
        with pytest.raises(ValueError, match="强度"):
            pipeline.polish("文本", {}, model, effort, tmp_path, print, threading.Event())
    with pytest.raises(RuntimeError, match="codex login"):
        pipeline.polish("文本", {}, "local", "medium", tmp_path, print, threading.Event())


def test_whisper_prefers_user_override_then_cached_weights(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    weights = tmp_path / "whisper"
    weights.mkdir()
    assert pipeline.settings()["whisper_model"] == "turbo"
    (weights / "small.pt").touch()
    assert pipeline.settings()["whisper_model"] == "small"
    monkeypatch.setenv("WHISPER_MODEL", "large-v3")
    assert pipeline.settings()["whisper_model"] == "large-v3"
