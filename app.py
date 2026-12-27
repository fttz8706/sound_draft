"""Single-user, loopback-only podcast workstation."""
import json
import os
import sqlite3
import tempfile
import threading
import time
import uuid
from contextlib import asynccontextmanager, closing
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from filelock import FileLock, Timeout
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import pipeline
import xiaoyuzhou as xyz

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get("SHENGAO_DATA", ROOT / ".data")).expanduser().resolve()


def encode(data):
    return json.dumps(data, ensure_ascii=False)


def now():
    return int(time.time() * 1000)


def summary(episode):
    return {k: v for k, v in episode.items() if k not in ("description", "audio_url")}


class Database:
    def __init__(self, path):
        self.path = path
        self.run("""CREATE TABLE IF NOT EXISTS tasks(
            id TEXT PRIMARY KEY, updated INTEGER, data TEXT,
            raw TEXT DEFAULT '', script TEXT DEFAULT '')""")
        self.run("CREATE TABLE IF NOT EXISTS podcasts(id TEXT PRIMARY KEY, data TEXT)")
        self.run("CREATE TABLE IF NOT EXISTS catalogs(id TEXT PRIMARY KEY, data TEXT)")

    def run(self, sql, args=()):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            return db.execute(sql, args).fetchall()

    def task(self, key):
        rows = self.run("SELECT data,raw,script FROM tasks WHERE id=?", (key,))
        if not rows:
            raise HTTPException(404, "找不到该稿件")
        data, raw, script = rows[0]
        return dict(json.loads(data), raw=raw, script=script)

    def tasks(self):
        return [json.loads(row[0]) for row in self.run("SELECT data FROM tasks ORDER BY updated DESC")]

    def save(self, task, **texts):
        task["updated"] = now()
        for field in texts:
            task["has_" + field] = True
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("""INSERT INTO tasks(id,updated,data) VALUES (?,?,?)
                ON CONFLICT(id) DO UPDATE SET updated=excluded.updated,data=excluded.data""",
                       (task["id"], task["updated"], encode(task)))
            for field, text in texts.items():
                assert field in ("script", "raw")
                db.execute(f"UPDATE tasks SET {field}=? WHERE id=?", (text, task["id"]))

    def podcasts(self):
        return [json.loads(r[0]) for r in self.run("SELECT data FROM podcasts ORDER BY rowid DESC")]

    def catalog(self, pid):
        row = self.run("SELECT data FROM catalogs WHERE id=?", (pid,))
        return json.loads(row[0][0]) if row else None


class Submission(BaseModel):
    url: str = Field("", max_length=4096)
    podcast_id: str = ""
    episode_id: str = ""
    source_id: str = ""
    mode: str = Field("script", pattern="^(raw|script)$")
    model: str = ""
    effort: str = ""


class Workstation:
    def __init__(self, root):
        self.root = root
        self.db = Database(root / "studio.sqlite3")
        self.lock = threading.Lock()
        self.worker = None
        self.stop = threading.Event()
        self.active = None
        for task in self.db.tasks():
            if task["status"] == "running":
                task.update(status="failed", error="上次运行中断，可重新尝试。")
                self.db.save(task)

    def start(self, req):
        with self.lock:
            if self.active:
                raise HTTPException(409, "已有任务正在处理，请等待完成或先取消该任务。")
            source = self.db.task(req.source_id) if req.source_id else None
            raw = source["raw"] if source else ""
            episode = None
            if source:
                req.url = source["url"]
                req.podcast_id = source["podcast_id"]
                req.episode_id = source["episode_id"]
            if raw:
                if req.mode != "script":
                    raise HTTPException(400, "原稿已存在，请直接打开")
                episode = source["episode"]
            elif req.episode_id:
                catalog = self.db.catalog(req.podcast_id) or {}
                episode = next((e for e in catalog.get("episodes", []) if e["id"] == req.episode_id), None)
                if not episode and not req.url:
                    raise HTTPException(404, "找不到这期节目，请刷新单集列表")
                if episode:
                    req.url = "" if req.episode_id.startswith("rss-") else (
                        f"https://www.xiaoyuzhoufm.com/episode/{req.episode_id}")
            elif not req.url.strip():
                raise HTTPException(400, "请粘贴单集链接")
            if not episode:
                try:
                    kind, eid = xyz.parse_link(req.url)
                except ValueError as exc:
                    raise HTTPException(400, str(exc)) from exc
                if kind != "episode":
                    raise HTTPException(400, "请粘贴小宇宙的单集链接。")
                req.url = f"https://www.xiaoyuzhoufm.com/episode/{eid}"
            config = pipeline.settings()
            if not raw and not (config["whisper"] and config["ffmpeg"]):
                raise HTTPException(409, "请检查本地 Whisper 和 FFmpeg 的安装与路径。")
            if req.mode == "script":
                if not config["codex"]:
                    raise HTTPException(409, "请先安装并登录本地 Codex CLI。")
                if not any(m["id"] == req.model and req.effort in m["efforts"] for m in config["models"]):
                    raise HTTPException(400, "请选择可用的模型和推理强度")
            # Preserve previous successful editions. Retrying a failure updates it in place.
            reuse = source and source["status"] != "done"
            task = dict(id=source["id"] if reuse else uuid.uuid4().hex,
                        url=req.url, podcast_id=req.podcast_id, episode_id=req.episode_id,
                        episode=summary(episode) if episode else None, status="running",
                        phase="polish" if raw else "resolve", progress=0, error="",
                        model=req.model, effort=req.effort, mode=req.mode,
                        has_raw=bool(raw), has_script=False)
            self.db.save(task, **({"raw": raw} if raw else {}))
            initial = task.copy()
            self.active = task["id"]
            self.stop.clear()
            self.worker = threading.Thread(target=self.process, args=(task, episode, raw), daemon=True)
            self.worker.start()
            return initial

    def process(self, task, episode, raw):
        def checkpoint():
            if self.stop.is_set():
                raise InterruptedError()

        def stage(phase, **texts):
            checkpoint()
            task.update(phase=phase, progress=0)
            self.db.save(task, **texts)

        def progress(value):
            checkpoint()
            value = min(100, max(0, int(value)))
            if value != task["progress"]:
                task.update(progress=value)
                self.db.save(task)

        try:
            with tempfile.TemporaryDirectory(prefix="episode-", dir=self.root) as folder:
                workspace = Path(folder)
                if not raw:
                    if not episode or (task["url"] and not episode.get("audio_url")):
                        episode = xyz.resolve_episode(task["url"])
                    if not episode.get("audio_url"):
                        raise ValueError("该单集没有公开可下载的音频。")
                    task["episode"] = summary(episode)
                    stage("download")
                    audio = workspace / "audio.mp3"
                    xyz.download_audio(episode["audio_url"], audio, progress)
                    stage("transcribe")
                    raw = pipeline.transcribe(audio, workspace, progress, self.stop)
                    if not raw.strip():
                        raise ValueError("Whisper 没有识别到语音，请检查单集音频。")
                    self.db.save(task, raw=raw)
                if task["mode"] == "script":
                    stage("polish")
                    script = pipeline.polish(raw, episode, task["model"], task["effort"],
                                             workspace, progress, self.stop)
                    checkpoint()
                    if not script.strip():
                        raise ValueError("Codex 没有返回正文，请重试。")
                    self.db.save(task, script=script)
                task.update(status="done", progress=100)
        except Exception as exc:
            if self.stop.is_set():
                task.update(status="canceled")
            else:
                task.update(status="failed", error=str(exc)[:800] or "任务失败，请重试。")
        finally:
            with self.lock:
                self.active = None
                self.db.save(task)

    def close(self):
        if self.worker:
            self.stop.set()
            self.worker.join()


@asynccontextmanager
async def lifespan(application):
    DATA.mkdir(exist_ok=True, parents=True, mode=0o700)
    try:
        with FileLock(DATA / "studio.lock", timeout=0):
            application.state.studio = Workstation(DATA)
            try:
                yield
            finally:
                application.state.studio.close()
    except Timeout as exc:
        raise RuntimeError("声稿已在运行，请勿重复启动。") from exc


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.middleware("http")
async def local_only(request: Request, call_next):
    origin = request.headers.get("origin")
    if origin and urlsplit(origin).netloc != request.headers.get("host"):
        return JSONResponse({"detail": "仅允许本地页面操作"}, status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' https: data:; style-src 'self' 'unsafe-inline'; "
        "frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/state")
def state():
    db = app.state.studio.db
    return dict(settings=pipeline.settings(), podcasts=db.podcasts(), tasks=db.tasks())


@app.post("/api/tasks", status_code=202)
def submit(req: Submission):
    return app.state.studio.start(req)


@app.get("/api/tasks/{key}")
def task(key: str):
    return app.state.studio.db.task(key)


@app.post("/api/tasks/{key}/cancel")
def cancel(key: str):
    studio = app.state.studio
    with studio.lock:
        if key != studio.active:
            raise HTTPException(409, "该任务已结束")
        studio.stop.set()
    return {"ok": True}


@app.delete("/api/tasks/{key}")
def delete_task(key: str):
    studio = app.state.studio
    with studio.lock:
        if key == studio.active:
            raise HTTPException(409, "请先停止运行中的任务")
        studio.db.run("DELETE FROM tasks WHERE id=?", (key,))
    return {"ok": True}


class Follow(BaseModel):
    url: str = Field(min_length=1, max_length=4096)


@app.post("/api/podcasts")
def follow(req: Follow):
    try:
        podcast = xyz.resolve_podcast(req.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    app.state.studio.db.run("INSERT OR REPLACE INTO podcasts VALUES (?,?)",
                            (podcast["id"], encode(podcast)))
    return podcast


@app.delete("/api/podcasts/{pid}")
def unfollow(pid: str):
    db = app.state.studio.db
    db.run("DELETE FROM podcasts WHERE id=?", (pid,))
    db.run("DELETE FROM catalogs WHERE id=?", (pid,))
    return {"ok": True}


@app.get("/api/podcasts/{pid}/episodes")
def episodes(pid: str, full: bool = False, refresh: bool = False):
    db = app.state.studio.db
    if not any(p["id"] == pid for p in db.podcasts()):
        raise HTTPException(404, "请先关注该播客")
    cached = db.catalog(pid)
    if not cached or refresh or (full and not cached["complete"] and not cached["expanded"]):
        try:
            data = xyz.list_episodes(pid, full=full)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        data.update(expanded=full, fetched=now())
        db.run("INSERT OR REPLACE INTO catalogs VALUES (?,?)", (pid, encode(data)))
    else:
        data = cached
    return dict(data, episodes=[summary(e) for e in data["episodes"]])


app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True, check_dir=False), name="ui")
