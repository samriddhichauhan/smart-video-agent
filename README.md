# 🎥 AI Video Assistant

Turn a YouTube video into a **searchable transcript**, an **AI summary** and a **multiple-choice quiz**.
Hindi (and other non-English) videos can be translated to English.

Built with Python, Streamlit, OpenAI Whisper, Mistral AI (via LangChain), yt-dlp and FFmpeg.

---

## Features

| Feature | Where |
|---|---|
| YouTube URL validation + duration limits | `utils/validators.py`, `utils/audio_processor.py` |
| Audio download, WAV conversion, chunking | `utils/audio_processor.py` |
| Speech-to-text (Whisper) | `core/transcriber.py` |
| Timestamped transcripts `[MM:SS]` | `core/timestamp_transcriber.py` |
| Hindi → English translation | `translator.py` (CLI) |
| Map-reduce summarization (Mistral) | `core/summarizer.py` |
| MCQ quiz generation (Mistral) | `core/mcq_generator.py` |
| Web UI with search, tabs and downloads | `app.py` |
| REST API with background jobs + OpenAPI docs | `api/` |

---

## Architecture

```
            YouTube URL
                 │
   utils/validators.py  ── reject non-YouTube URLs, playlists, local paths
                 │       (canonical https://www.youtube.com/watch?v=<id>)
                 ▼
   utils/audio_processor.py
     1. yt-dlp metadata  ── enforce MAX_VIDEO_DURATION_MINUTES, block live streams
     2. yt-dlp download  ── <video_id>.mp3
     3. FFmpeg           ── 16 kHz mono WAV
     4. FFmpeg segment   ── downloads/chunks/<video_id>/chunk_000.wav …
                 ▼
   core/transcriber.py   ── Whisper (model loaded once, lazily)
                 ▼
             Transcript
          ┌──────┴───────┐
          ▼              ▼
 core/summarizer.py   core/mcq_generator.py    ── Mistral via core/llm.py
          ▼              ▼
   app.py (Streamlit) · main.py / translator.py (CLI) · api/ (FastAPI)

 FastAPI backend (api/):
   routers/        thin handlers: validate → enqueue job → 202 Accepted
   schemas.py      Pydantic request/response models
   services.py     AIServices: adapters over core/ + utils/ (injected via Depends)
   jobs.py         JobManager: in-memory job store + thread pools
                     media pool (download + Whisper, 1 worker) · llm pool (Mistral)
   workflows.py    background work functions run by the pools
   errors.py       exception → {code, HTTP status} mapping, uniform error body

 Cross-cutting:
   core/config.py          settings from environment / .env
   core/logging_config.py  structured logs, API key redaction
   core/exceptions.py      typed errors → friendly UI messages
   core/pipeline.py        shared "URL → transcript" workflow
```

---

## Setup

### 1. Prerequisites
- Python 3.11+ (tested on 3.13)
- [FFmpeg](https://ffmpeg.org/download.html), either on your `PATH` or referenced by `FFMPEG_PATH`
- A [Mistral API key](https://console.mistral.ai/) (only needed for summary and quiz)

### 2. Install
```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
# for running tests
pip install -r requirements-dev.txt
```

### 3. Configure
```bash
cp .env.example .env    # Windows: copy .env.example .env
```
Edit `.env` and set at least `MISTRAL_API_KEY`, plus `FFMPEG_PATH` if FFmpeg isn't on your PATH.
**Never commit `.env`.** It is listed in `.gitignore`.

| Variable | Default | Purpose |
|---|---|---|
| `MISTRAL_API_KEY` | — | Required for summary and quiz |
| `MISTRAL_MODEL` | `mistral-small-latest` | Mistral chat model |
| `WHISPER_MODEL` | `small` | `tiny` / `base` / `small` / `medium` / `large` |
| `FFMPEG_PATH` | auto (PATH) | Full path to `ffmpeg` executable |
| `DOWNLOAD_DIR` | `downloads` | Where audio and chunks are stored |
| `MAX_VIDEO_DURATION_MINUTES` | `60` | Longer videos are rejected before download |
| `CHUNK_LENGTH_MINUTES` | `10` | Audio chunk size for Whisper |
| `MAX_LLM_INPUT_CHARS` | `120000` | Max transcript size for summarization |
| `MAX_MCQ_INPUT_CHARS` | `30000` | Transcript is truncated to this for quizzes |
| `SUBPROCESS_TIMEOUT_SECONDS` | `900` | FFmpeg timeout |
| `MEDIA_WORKERS` | `1` | Parallel download+Whisper jobs (API) |
| `LLM_WORKERS` | `2` | Parallel Mistral jobs (API) |
| `MAX_PENDING_JOBS` | `20` | Active jobs before API returns 429 |
| `MAX_STORED_JOBS` | `200` | Finished jobs kept in memory |
| `LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |

---

## Usage

### Web app
```bash
streamlit run app.py
```

### REST API
```bash
uvicorn api.main:app --reload
```
Interactive docs: http://127.0.0.1:8000/docs (Swagger) · http://127.0.0.1:8000/redoc

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness probe |
| GET | `/ready` | Readiness (FFmpeg + Mistral key); 503 if not ready |
| POST | `/api/v1/videos` | Full pipeline: transcript (+ translate) + summary + quiz |
| POST | `/api/v1/transcriptions` | Transcribe a video |
| POST | `/api/v1/translations` | Translate speech to English |
| POST | `/api/v1/summaries` | Summarize `transcript` text or a `source_job_id` |
| POST | `/api/v1/quizzes` | Quiz from `transcript` text or a `source_job_id` |
| GET | `/api/v1/jobs` | List recent jobs |
| GET | `/api/v1/jobs/{id}` | Job status and stage |
| GET | `/api/v1/jobs/{id}/result` | Job result (409 until it succeeds) |

All processing endpoints return `202 Accepted` with a `job_id`. Poll the status URL, then fetch the result:
```bash
curl -X POST localhost:8000/api/v1/videos -H "content-type: application/json" \
     -d '{"url": "https://youtu.be/jNQXAC9IVRw", "summarize": true, "quiz": true}'
curl localhost:8000/api/v1/jobs/<job_id>
curl localhost:8000/api/v1/jobs/<job_id>/result
```
Errors always look like `{"error": {"code": "invalid_url", "message": "..."}}`.

> Jobs live in memory: they are lost on restart, and you should run a single API
> process (`uvicorn` without `--workers N`).

### Command line
```bash
python main.py "https://youtu.be/<id>"         # transcript  → transcript.txt
python translator.py "https://youtu.be/<id>"   # Hindi → English → translated_output.txt
python -m core.summarizer                      # summarize transcript_test.txt → summary.txt
python test.py                                 # manual end-to-end smoke test (network)
```

---

## Testing
```bash
pytest
```
The unit tests in `tests/` mock yt-dlp, FFmpeg, Whisper and Mistral, so they need
no network, no FFmpeg and no API key. They never call paid APIs.

---

## Security notes
- Secrets come only from environment variables or `.env`. `Settings` hides the key from `repr()`, and the log handler redacts it.
- The web UI accepts **only YouTube video URLs**. Local file paths, playlists and other hosts are rejected, which stops users from making FFmpeg read files on the server.
- FFmpeg is always called with an argument list (never a shell) and a timeout.
- Downloaded files are named by video id, never by the video title.

## Roadmap
- Chat with the video (RAG). `core/chat_with_video.py` is a placeholder.
- Persistent job store / external queue (Redis, Celery) for multi-process API deployments
- API authentication and rate limiting
- Timestamped transcript and translation in the web UI
- PDF export
