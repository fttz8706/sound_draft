"""Public Xiaoyuzhou pages, publisher feeds and streamed audio."""

import hashlib
import html
import ipaddress
import json
import re
import socket
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlencode

import httpx

_SITE = "https://www.xiaoyuzhoufm.com"
_ID = r"[a-f0-9]{24}"
_LINK = re.compile(
    rf"(?<![a-z0-9.\-@/])https?://(?:www\.)?xiaoyuzhoufm\.com/"
    rf"(podcast|episode)/({_ID})(?=/?(?:[?#\s，。、）)】]|$))", re.I,
)
_NEXT = re.compile(rb"""<script\b[^>]*\bid=["']__NEXT_DATA__["'][^>]*>(.*?)</script>""", re.S)
_MAX_AUDIO = 2 * 1024**3


def parse_link(url: str) -> tuple[str, str]:
    """Extract only a kind and an id, never request a user-provided URL."""
    match = _LINK.search(url)
    if not match:
        raise ValueError("请粘贴小宇宙单集或播客主页的完整链接。")
    return match[1].lower(), match[2].lower()


def _public_ip(url: httpx.URL) -> str:
    if (url.scheme not in ("http", "https") or not url.host or url.userinfo
            or url.port is not None or "%" in url.host):
        raise ValueError("资源地址无效，仅支持公开的 HTTP(S) 地址。")
    try:
        records = socket.getaddrinfo(url.raw_host.decode("ascii"), None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise ValueError("无法连接资源服务器，请检查网络。") from exc
    addresses = [ipaddress.ip_address(row[4][0]) for row in records]
    if not addresses or any(not ip.is_global or ip.is_multicast or ip.is_reserved for ip in addresses):
        raise ValueError("资源指向非公网地址，已停止访问。")
    return str(min(addresses, key=lambda ip: ip.version))


@contextmanager
def _stream(address: str, timeout: float = 10) -> Iterator[httpx.Response]:
    """Pin each connection to a checked IP, keeping the original host for TLS."""
    try:
        url = httpx.URL(address)
        for _ in range(6):
            ip = _public_ip(url)
            host = url.raw_host.decode("ascii")
            headers = {"Host": host, "Accept-Encoding": "identity"}
            with httpx.Client(timeout=timeout, trust_env=False) as client, client.stream(
                "GET", url.copy_with(host=ip), headers=headers, extensions={"sni_hostname": host}
            ) as response:
                if response.has_redirect_location:
                    url = url.join(response.headers["location"])
                    continue
                response.raise_for_status()
                yield response
                return
        raise ValueError("资源重定向次数过多。")
    except httpx.HTTPStatusError as exc:
        raise ValueError(f"资源访问失败（HTTP {exc.response.status_code}），请检查链接是否公开有效。") from exc
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise ValueError("资源请求失败，请检查网络后重试。") from exc


def _read(url: str, *, timeout: float = 10) -> bytes:
    with _stream(url, timeout) as response:
        body = bytearray()
        for chunk in response.iter_bytes(65536):
            if len(body) + len(chunk) > 24 * 1024**2:
                raise ValueError("播客页面或订阅源过大。")
            body.extend(chunk)
        return bytes(body)


def _page(kind: str, item_id: str) -> dict:
    data = _NEXT.search(_read(f"{_SITE}/{kind}/{item_id}"))
    if data:
        try:
            item = json.loads(data[1])["props"]["pageProps"][kind]
            if item.get("eid" if kind == "episode" else "pid") == item_id:
                return item
        except (KeyError, AttributeError, ValueError, TypeError):
            pass
    raise ValueError("未能读取小宇宙页面，请确认链接有效且内容已公开。")


def _url(value: str | None) -> str:
    return value if isinstance(value, str) and value.startswith(("https://", "http://")) else ""


def _image(item: dict) -> str:
    image = item.get("image") or {}
    return _url(image.get("middlePicUrl") or image.get("picUrl"))


def _podcast(item: dict) -> dict:
    if not re.fullmatch(_ID, item.get("pid", "")) or not item.get("title"):
        raise ValueError("未能读取播客信息，请尝试粘贴节目主页链接。")
    return {
        "id": item["pid"], "title": item["title"], "cover": _image(item),
        "author": item.get("author") or "", "episode_count": int(item.get("episodeCount") or 0),
    }


def _episode(item: dict, podcast: dict) -> dict:
    eid = item.get("eid", "")
    if not re.fullmatch(_ID, eid) or not item.get("title"):
        raise ValueError("未能读取单集信息。")
    source = (item.get("media") or {}).get("source") or {}
    audio = source.get("url") or (item.get("enclosure") or {}).get("url")
    if (item.get("isPrivateMedia") or item.get("payType", "FREE") != "FREE"
            or source.get("mode", "PUBLIC") != "PUBLIC"):
        audio = ""
    return {
        "id": eid, "url": f"{_SITE}/episode/{eid}", "title": item["title"],
        "podcast_id": podcast["id"], "podcast_title": podcast["title"],
        "cover": _image(item) or podcast["cover"], "duration": int(item.get("duration") or 0),
        "published": item.get("pubDate") or "", "description": item.get("description") or "",
        "audio_url": _url(audio),
    }


def resolve_episode(url: str) -> dict:
    kind, eid = parse_link(url)
    if kind != "episode":
        raise ValueError("这是播客主页，请粘贴具体的单集链接，或先关注播客再选择单集。")
    item = _page(kind, eid)
    episode = _episode(item, _podcast(item.get("podcast") or {}))
    if not episode["audio_url"]:
        raise ValueError("该单集未提供公开音频，暂不支持付费或私密内容。")
    return episode


def resolve_podcast(url: str) -> dict:
    kind, item_id = parse_link(url)
    page = _page(kind, item_id)
    return _podcast(page if kind == "podcast" else page.get("podcast") or {})


def _duration(value: str) -> int:
    seconds = 0
    for part in value.split(":"):
        if not part.isdigit() or len(part) > 7:
            return 0
        seconds = seconds * 60 + int(part)
    return seconds


def _rss(url: str) -> Iterator[dict]:
    raw = _read(url, timeout=6)
    if b"<!DOCTYPE" in raw.upper() or b"\x00" in raw:
        raise ValueError("不支持的订阅源格式。")
    for item in ET.fromstring(raw).iterfind("channel/item"):
        enclosure = item.find("enclosure")
        if enclosure is None:
            continue
        try:
            date = parsedate_to_datetime(item.findtext("pubDate") or "")
            published = date.astimezone(timezone.utc).isoformat()
        except (ValueError, OverflowError):
            published = ""
        yield {
            "title": item.findtext("title"), "audio_url": enclosure.get("url"),
            "guid": item.findtext("guid"), "url": item.findtext("link"),
            "published": published, "duration": _duration(item.findtext("{*}duration") or ""),
            "description": item.findtext("description"),
        }


def _itunes(collection_id: int) -> Iterator[dict]:
    results = json.loads(_read(
        f"https://itunes.apple.com/lookup?id={collection_id}&country=cn&entity=podcastEpisode&limit=200",
        timeout=6,
    ))
    for item in results["results"]:
        if item.get("kind") == "podcast-episode":
            yield {
                "title": item.get("trackName"), "audio_url": item.get("episodeUrl"),
                "guid": item.get("episodeGuid"), "url": item.get("trackViewUrl"),
                "published": item.get("releaseDate") or "",
                "duration": int(item.get("trackTimeMillis") or 0) // 1000,
                "description": item.get("description"),
            }


def _key(text: str) -> str:
    return re.sub(r"\W+", "", text.casefold())


def _merge(podcast: dict, recent: list[dict], archive: Iterator[dict]) -> list[dict]:
    """Only trust a directory match when recent titles or Xiaoyuzhou ids overlap."""
    pid = podcast["id"]
    known = {row["id"]: row for row in recent}
    original_ids = set(known)
    titles = {_key(row["title"]) for row in recent}
    # Publishers sometimes rename the same recording on different platforms.
    recordings = {
        (row["published"][:10], row["duration"]) for row in recent
        if row["published"] and row["duration"]
    }
    overlap = set()
    matched_id = False
    for row in archive:
        audio = _url(row["audio_url"])
        if not audio or not row["title"]:
            continue
        title = _key(row["title"])
        tracked = re.match(rf"https?://dts-api\.xiaoyuzhoufm\.com/track/({_ID})/({_ID})/", audio)
        if tracked and tracked[1] != pid:
            continue
        guid = row.pop("guid") or audio
        eid = tracked[2] if tracked else guid
        if eid in original_ids:
            matched_id = True
            continue
        if title in titles:
            overlap.add(title)
            continue
        if (row["published"][:10], row["duration"]) in recordings:
            continue
        if tracked:
            row["url"] = f"{_SITE}/episode/{eid}"
        else:
            eid = "rss-" + hashlib.sha256(f"{pid}/{guid}".encode()).hexdigest()[:24]
            row["url"] = _url(row["url"]) or f"{_SITE}/podcast/{pid}"
        row.update(
            id=eid, podcast_id=pid, podcast_title=podcast["title"], cover=podcast["cover"],
            description=html.unescape(re.sub(r"<[^>]*>", "", (row["description"] or "")[:12000]))[:6000],
        )
        known[eid] = row
    if not matched_id and len(overlap) < 2:
        return recent
    return sorted(known.values(), key=lambda row: row["published"], reverse=True)


_FEED_ERRORS = (ValueError, ET.ParseError, KeyError, AttributeError, TypeError, OverflowError)


def _archive(podcast: dict, recent: list[dict]) -> list[dict]:
    query = urlencode(dict(term=podcast["title"], media="podcast", country="cn", limit=5))
    results = json.loads(_read(f"https://itunes.apple.com/search?{query}", timeout=6))
    show = next((s for s in results["results"] if _key(s["collectionName"]) == _key(podcast["title"])), None)
    if not show:
        return recent
    # The publisher's RSS can include the entire catalogue. Apple's directory
    # also has episode metadata for feeds which restrict direct RSS access.
    rss = _rss(show.get("feedUrl") or "")
    directory = _itunes(int(show["collectionId"]))
    sources = (rss, directory) if podcast["episode_count"] > 200 else (directory, rss)
    best = recent
    for source in sources:
        try:
            rows = _merge(podcast, recent, source)
        except _FEED_ERRORS:
            continue
        if len(rows) > len(best):
            best = rows
        if len(best) >= podcast["episode_count"]:
            break
    return best


def list_episodes(podcast_id: str, *, full: bool = True) -> dict:
    if not re.fullmatch(_ID, podcast_id):
        raise ValueError("无效的播客编号。")
    page = _page("podcast", podcast_id)
    podcast = _podcast(page)
    rows = [_episode(item, podcast) for item in page.get("episodes") or []]
    total = podcast["episode_count"]
    if full and len(rows) < total:
        try:
            rows = _archive(podcast, rows)
        except _FEED_ERRORS:
            pass  # Public pages remain usable if a third-party catalogue is unavailable.
    return {"episodes": rows, "complete": len(rows) >= total, "total": max(total, len(rows)), "podcast": podcast}


def _media_header(data: bytes) -> bool:
    # Never hand an HTML error, playlist or script to ffmpeg for autodetection.
    return (
        data.startswith((b"ID3", b"RIFF", b"OggS", b"fLaC", b"\x1a\x45\xdf\xa3", b"#!AMR"))
        or data[4:8] in (b"ftyp", b"moov", b"mdat")
        or (len(data) >= 2 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0)
    )


def download_audio(url: str, path: Path, progress: Callable[[int], None]) -> None:
    """Stream to a sibling temporary file. A progress callback can raise to cancel."""
    partial = path.with_suffix(path.suffix + ".part")
    try:
        progress(0)
        with _stream(url, timeout=30) as response:
            mime = response.headers.get("Content-Type", "").split(";")[0].lower()
            if mime.startswith(("text/", "image/")) or mime in ("application/json", "application/xml"):
                raise ValueError("下载地址未返回音频，请确认单集可以公开收听。")
            size = int(response.headers.get("Content-Length") or 0)
            downloaded = 0
            with partial.open("wb") as audio:
                for chunk in response.iter_bytes(256 * 1024):
                    if downloaded == 0 and not _media_header(chunk):
                        raise ValueError("下载内容不是受支持的音频文件。")
                    downloaded += len(chunk)
                    if max(size, downloaded) > _MAX_AUDIO:
                        raise ValueError("音频超过 2 GB，无法下载。")
                    audio.write(chunk)
                    progress(min(99, downloaded * 100 // size) if size else 0)
            if not downloaded or (size and downloaded != size):
                raise ValueError("音频文件为空或下载不完整，请重试。")
        progress(100)
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)
