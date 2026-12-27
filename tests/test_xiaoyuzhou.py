import json
import socket
from contextlib import contextmanager

import httpx
import pytest

import xiaoyuzhou as xyz

PID = "a" * 24
EID = "b" * 24
OLDER = "c" * 24
AUDIO = "https://media.xyzcdn.net/voice.mp3"
LINK = f"https://www.xiaoyuzhoufm.com/episode/{EID}"
SHOW = {"pid": PID, "title": "听谈", "image": {"picUrl": "https://image.xyzcdn.net/cover.jpg"},
        "author": "主持", "episodeCount": 3}
EP = {"eid": EID, "title": "第三期", "duration": 123, "podcast": SHOW,
      "pubDate": "2025-02-02T00:00:00Z", "enclosure": {"url": AUDIO}}


def page(**items):
    body = json.dumps({"props": {"pageProps": items}})
    return f'<script type="application/json" id="__NEXT_DATA__">{body}</script>'.encode()


def test_pasted_link_and_follow_from_episode(monkeypatch):
    def read(url):
        assert url == LINK
        return page(episode=EP)
    monkeypatch.setattr(xyz, "_read", read)
    pasted = f"我在小宇宙听《听谈》 https://xiaoyuzhoufm.com/episode/{EID}/?s=xx#xx"
    episode = xyz.resolve_episode(pasted)
    assert episode["duration"] == 123
    assert episode["audio_url"] == AUDIO
    assert episode["cover"] == SHOW["image"]["picUrl"]
    assert xyz.resolve_podcast(pasted)["id"] == PID
    with pytest.raises(ValueError, match="播客主页"):
        xyz.resolve_episode(LINK.replace("episode", "podcast"))


@pytest.mark.parametrize("url", [
    "file:///etc/hosts", LINK.replace(".com/", ".com.evil/"),
    LINK.replace("www.", "user@www."), LINK + "0", LINK + "/extra",
])
def test_only_canonical_links(url):
    with pytest.raises(ValueError):
        xyz.parse_link(url)


@pytest.mark.parametrize("extra", [{"payType": "PAID"}, {"isPrivateMedia": True}, {"enclosure": {}}])
def test_nonpublic_media_rejected(monkeypatch, extra):
    monkeypatch.setattr(xyz, "_read", lambda _: page(episode=EP | extra))
    with pytest.raises(ValueError, match="公开音频"):
        xyz.resolve_episode(LINK)


def test_apple_catalogue_supplements_recent_without_replacing_source(monkeypatch):
    show = SHOW | {"episodes": [EP, EP | {"eid": "e" * 24, "title": "第二期"}]}
    def read(url, **kwargs):
        if "xiaoyuzhoufm.com" in url:
            return page(podcast=show)
        if "/search?" in url:
            return json.dumps({"results": [{"collectionName": "听谈", "collectionId": 33}]}).encode()
        assert "/lookup?id=33" in url
        return json.dumps({"results": [
            {"kind": "podcast-episode", "trackName": eid,
             "episodeUrl": f"https://dts-api.xiaoyuzhoufm.com/track/{pid}/{eid}/media.xyzcdn.net/x.mp3",
             "releaseDate": "2024-01-01T00:00:00Z", "trackTimeMillis": 25000}
            for pid, eid in ((PID, EID), (PID, OLDER), ("d" * 24, "f" * 24))
        ]}).encode()
    monkeypatch.setattr(xyz, "_read", read)
    result = xyz.list_episodes(PID)
    assert result["complete"] and result["total"] == 3
    recent, _, old = result["episodes"]
    assert recent["title"] == EP["title"] and recent["audio_url"] == AUDIO
    assert old["id"] == OLDER and old["duration"] == 25


def test_rss_needs_recent_overlap_and_preserves_stable_ids(monkeypatch):
    show = SHOW | {"episodes": [EP, EP | {"eid": "e" * 24, "title": "第二期"}]}
    recent = [xyz._episode(row, xyz._podcast(show)) for row in show["episodes"]]
    titles = ["同名播客", "其他集", "第一期"]
    def read(url, **kwargs):
        items = "".join(
            f'<item><title>{name}</title><guid>id{i}</guid><enclosure url="{AUDIO}"/>'
            '<duration>01:01:15</duration><pubDate>Wed, 01 Jan 2025 00:00:00 GMT</pubDate></item>'
            for i, name in enumerate(titles)
        )
        return f"<rss><channel>{items}</channel></rss>".encode()
    monkeypatch.setattr(xyz, "_read", read)
    def merged():
        return xyz._merge(xyz._podcast(show), recent, xyz._rss("https://example.org/rss"))
    assert merged() == recent
    titles[:2] = ["第三期", "第二期"]
    row = merged()[-1]
    assert row["id"].startswith("rss-") and row["id"] == merged()[-1]["id"]
    assert row["duration"] == 3675
    assert row["published"].startswith("2025-01-01")
    recent.append(dict(recent[0], id="f" * 24, title="第一期的改名版",
                       published="2025-01-01T01:00:00Z", duration=3675))
    assert len(merged()) == len(recent)


def test_recent_only_and_unavailable_directory_stay_usable(monkeypatch):
    monkeypatch.setattr(xyz, "_page", lambda *_: SHOW | {"episodes": [EP]})
    calls = []
    def offline(*args, **kwargs):
        calls.append(True)
        raise ValueError("网络错误")
    monkeypatch.setattr(xyz, "_read", offline)
    initial = xyz.list_episodes(PID, full=False)
    assert not calls and not initial["complete"]
    assert xyz.list_episodes(PID) == initial and calls == [True]


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "::ffff:127.0.0.1"])
def test_private_destinations_blocked_at_redirect(monkeypatch, address):
    def resolve(host, *args, **kwargs):
        ip = "8.8.8.8" if host == "media.xyzcdn.net" else address
        return [(None, None, None, None, (ip, 443))]
    def redirect(request):
        assert request.url.host == "8.8.8.8"
        assert request.headers["host"] == "media.xyzcdn.net"
        assert request.extensions["sni_hostname"] == "media.xyzcdn.net"
        return httpx.Response(302, headers={"location": "https://private.example/"})
    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=httpx.MockTransport(redirect)))
    with pytest.raises(ValueError, match="非公网"):
        xyz._read(AUDIO)


def test_download_reports_progress_rejects_playlists_and_cleans_up(monkeypatch, tmp_path):
    data = b"ID3" + b"a" * 530000
    @contextmanager
    def stream(*args, **kwargs):
        yield httpx.Response(200, content=data)
    monkeypatch.setattr(xyz, "_stream", stream)
    path = tmp_path / "episode.mp3"
    def cancel(pct):
        if pct > 0:
            raise InterruptedError()
    with pytest.raises(InterruptedError):
        xyz.download_audio(AUDIO, path, cancel)
    assert not list(tmp_path.iterdir())
    progress = []
    xyz.download_audio(AUDIO, path, progress.append)
    assert progress[0] == 0 and progress[-1] == 100 and progress == sorted(progress)
    assert path.read_bytes() == data
    data = b"#EXTM3U\n"
    with pytest.raises(ValueError, match="音频"):
        xyz.download_audio(AUDIO, path, progress.append)
    assert list(tmp_path.iterdir()) == [path]
