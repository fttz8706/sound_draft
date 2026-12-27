# 声稿 · 小宇宙播客转录

在装有 Whisper 的电脑上运行这套网页。粘贴小宇宙单集链接即可下载公开音频，用 Whisper 转录，再用本机 Codex CLI 整理对话。网页和 API 共用一个本地端口。

![声稿工作台](docs/preview.png)

## 启动

需要 Python 3.11 或更新版本。请先在同一个终端里确认下面的命令可以运行。

```bash
whisper --help
ffmpeg -version
codex --version
codex login status
```

转录适配的是 OpenAI Whisper 的 `whisper` 命令，依赖 FFmpeg。仅转录可以不装 Codex。润色需要已登录且支持 `codex exec --ephemeral` 的 Codex CLI。首次使用可运行 `codex login`。

解压运行包，在包含 `run.py` 的目录中执行以下命令。Windows 也可用 `py -3 run.py`。

```bash
python3 run.py
```

打开 [http://127.0.0.1:8765](http://127.0.0.1:8765)。保持终端运行，退出时按 Ctrl+C。右上角的设置按钮可检查三个命令是否在当前服务环境的 PATH 中。绿色状态点表示网页可以连接本机服务。服务无法直接调用另一台电脑的命令。

- 如果当前 Python 缺少网页依赖，启动器会在项目下创建或复用 `.venv`，并用 pip 安装 `requirements.txt`。首次安装需要网络和 Python 的 venv 模块。
- 运行包内含 `web/dist`，无需 Node.js。从 Git 源码首次启动还需 Node.js 22.12+ 和 npm，启动器会自动执行 `npm ci` 和前端构建。
- 如果命令装在虚拟环境中，请先激活对应环境，再运行启动命令。也可按下文设置路径。

## 使用

1. 在工作台粘贴单集链接，如 [播客新手入门指南 EP02 环境篇](https://www.xiaoyuzhoufm.com/episode/60365d5f84056b20cdf9fa22)。支持带分享参数的标准小宇宙链接。
2. 选择模型和推理强度，点击「获取演讲稿」。也可以点击链接旁的「仅转录」，先拿到原稿。
3. 点击「添加关注」并粘贴节目主页或任意单集链接。关注按播客节目归类。同一主播的不同节目可分别添加。用「播客单集」旁的下拉框切换节目、搜索往期、直接转录。单集右侧的「…」也可以直接获取演讲稿。初始精选是八期公开单集，不会自动加入关注。
4. 任务结束后在「稿件库」查看原稿和演讲稿，支持复制、下载 TXT 或 Markdown。已有原稿可直接润色。重新润色成功的稿件会另存一个版本，失败任务在原记录上重试。
5. 同一数据目录只允许一个运行中的服务和一个任务。多个浏览器标签页共用此限制。刷新或关闭网页不会停止任务。取消时可能需要等网络请求返回。如果润色失败或中途取消，已经完成的原稿仍在稿件库。

## 本地配置

在启动服务前设置环境变量，修改后重启服务。默认无需在网页里填写路径、令牌或 API 密钥。

| 环境变量 | 作用 |
| --- | --- |
| `WHISPER_BIN`、`FFMPEG_BIN`、`CODEX_BIN` | 相应可执行文件的完整路径，不含额外参数 |
| `WHISPER_MODEL` | 指定模型名或本地模型文件。默认优先复用标准缓存中的多语言模型，若找不到则用 turbo，首次运行可能需要下载权重 |
| `WHISPER_LANGUAGE` | 默认 zh。设为 auto 可自动识别语言 |
| `WHISPER_DEVICE` | 可选 cpu 或 cuda，默认交给 Whisper |
| `CODEX_HOME` | 默认使用用户目录下的 .codex，读取 config.toml 和 models_cache.json |
| `CODEX_MODELS` | 用英文逗号分隔模型 ID，手动覆盖下拉列表。实际可用性取决于账户和服务商 |
| `SHENGAO_DATA` | 保存任务、稿件和关注记录的目录，默认为项目下的 .data |
| `PORT` | 本机端口，默认 8765 |

例如，在 macOS 或 Linux 终端中可以使用 `WHISPER_MODEL=small WHISPER_DEVICE=cpu python3 run.py`。在 PowerShell 中可先执行 `$env:WHISPER_MODEL = "small"`，再执行 `py -3 run.py`。

## 公开来源与隐私

- 只处理有权访问的公开音频，单个文件上限为 2 GB。小宇宙公开网页可能仅展示最近的单集。为获取往期，服务会用节目名称查询 Apple Podcasts 公开目录，并尝试匹配发布者的公开 RSS。不会把你的稿件发送给目录服务。网站改版、访问限制、付费节目或发布平台差异可能导致缺集。列表会标明已获取的数量，可手动刷新或直接粘贴单集链接。
- 本地服务仅监听回环地址，供单人使用。数据保存在 `.data/studio.sqlite3`。音频和命令临时文件通常在任务结束时删除。备份前先停止服务，保留 .data 目录即可。
- Whisper 在本机转录。选择润色时，Codex CLI 会使用其配置的模型服务处理节目信息和文本，可能联网和产生用量。长稿按自然断句分块，附带前后文。模型按上下文合并同一人的连续发言，并在有依据时标记主持人和嘉宾。没有声纹识别，请核对人名、数字、引述和发言归属。
- 精选单集、节目名称和封面缩略图来自对应小宇宙公开页面，来源见 `web/public/featured.json`，权利归各自所有者。工作台动效参考[用户提供的交互设计帖](https://x.com/jackluos3lpo/status/2134911869416808690)。

## 开发与测试

Python 服务基于 FastAPI、SQLite 和单工作线程，前端使用 React、TypeScript、Motion 和 Vite。修改网页后，在 `web` 目录运行 `npm ci` 和 `npm run build`。开发时也可在本地服务运行期间执行 `npm run dev`，开发代理默认连接 8765 端口。

在已安装服务依赖的 Python 环境下运行 `python -m pip install pytest` 和 `python -m pytest -q`。测试使用临时目录、模拟公开页面与命令，无需下载模型或调用收费服务。
