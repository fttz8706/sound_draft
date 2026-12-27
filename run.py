"""Start the local app with one command, keeping server dependencies isolated."""
import importlib.util
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def server_python() -> Path:
    venv = ROOT / ".venv"
    exe = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if all(importlib.util.find_spec(m) for m in ("fastapi", "uvicorn", "httpx", "filelock")):
        return Path(sys.executable)
    if not exe.exists():
        print("正在创建声稿专用的 Python 环境…", flush=True)
        builder = "venv" if importlib.util.find_spec("ensurepip") else "virtualenv"
        if not importlib.util.find_spec(builder):
            raise SystemExit("缺少 Python 虚拟环境支持，请先安装 python3-venv 或 virtualenv。")
        subprocess.run([sys.executable, "-m", builder, str(venv)], check=True)
    check = [str(exe), "-c", "import fastapi, uvicorn, httpx, filelock"]
    if subprocess.run(check, stderr=subprocess.DEVNULL).returncode:
        print("正在安装网页服务依赖…", flush=True)
        subprocess.run([str(exe), "-m", "pip", "install", "-r", "requirements.txt"], check=True)
    return exe


def build_ui():
    web = ROOT / "web"
    if (web / "dist" / "index.html").exists():
        return
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("首次从源码启动需要 Node.js 22.12+ 和 npm，请安装后重试。")
    subprocess.run([npm, "ci"], cwd=web, check=True)
    subprocess.run([npm, "run", "build"], cwd=web, check=True)


if __name__ == "__main__":
    if sys.version_info < (3, 11):
        raise SystemExit("请使用 Python 3.11 或更新版本。")
    os.chdir(ROOT)
    build_ui()
    python = server_python()
    port = str(int(os.getenv("PORT", "8765")))
    print(f"在浏览器中打开 http://127.0.0.1:{port} ，按 Ctrl+C 退出。", flush=True)
    args = [str(python), "-m", "uvicorn", "app:app", "--host", "127.0.0.1", "--port", port]
    if os.name == "nt":
        raise SystemExit(subprocess.call(args))
    os.execv(str(python), args)
