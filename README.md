# 🎥 AI Video Assistant

Turn a YouTube video into a **searchable transcript**, **AI summaries**, **study notes**, **flashcards** and **quizzes**, and track what you’ve learned.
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
| Summaries of a chosen length | `core/summarizer.py` |
| Easy, medium and hard quizzes with explanations (Mistral) | `core/mcq_generator.py`, `core/mcq_parser.py` |
| Chapter summaries, notes, takeaways, definitions, formulas, flashcards | `core/study_guide.py` |
| Flashcard revision (spaced repetition) | `core/revision.py` |
| Learning progress: streak, activity, scores | `api/progress.py` |
| PDF and Word study packs, including Hindi | `core/exporter.py`, `api/study_pack.py` |
| Web UI with search, tabs and downloads | `app.py` |
| REST API with background jobs + OpenAPI docs | `api/` |
| Multi-user accounts (JWT access + refresh tokens) | `api/auth_service.py`, `api/security.py` |
| PostgreSQL storage + Alembic migrations | `db/`, `alembic/` |
| Chat with Video: grounded answers with timestamp citations | `core/chat_with_video.py`, `core/transcript_index.py`, `core/grounding.py` |
| Next.js web app: study workspace, quizzes, library | `frontend/` |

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
   jobs.py         JobManager: jobs stored in PostgreSQL + thread pools
                     media pool (download + Whisper, 1 worker) · llm pool (Mistral)
   workflows.py    background work functions; save results to the database
   errors.py       exception → {code, HTTP status} mapping, uniform error body
   security.py     Argon2id password hashing, JWT access tokens, refresh token hashing
   auth_service.py register / login / refresh rotation / logout / revocation
   repository.py   owner-scoped queries: every private lookup filters by user
   dependencies.py get_db, get_current_user (required on every private route)

 Database (db/, alembic/):
   users ─┬─ refresh_tokens, revoked_access_tokens
          ├─ videos ─┬─ transcripts ── transcript_segments (start/end seconds)
          │          ├─ summaries
          │          ├─ quizzes ─┬─ quiz_questions
          │          │           └─ quiz_attempts
          │          ├─ study_guides ── flashcards ── flashcard_reviews
          │          ├─ chat_sessions ── chat_messages
          │          └─ saved_videos
          └─ processing_jobs (→ video, transcript, summary, quiz they produced)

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
- PostgreSQL 14+ for the REST API (easiest: Docker, see below). The Streamlit app doesn't need it.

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
For the API, also set `DATABASE_URL` and `JWT_SECRET_KEY`:
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as JWT_SECRET_KEY
```
**Never commit `.env`.** It is listed in `.gitignore`.

### 4. Database (for the REST API)
```bash
docker compose up -d          # local PostgreSQL on 127.0.0.1:5432 (see docker-compose.yml)
alembic upgrade head          # create / update tables
```
After changing models in `db/models.py`, create a migration with
`alembic revision --autogenerate -m "describe change"`, review it, then `alembic upgrade head`.

| Variable | Default | Purpose |
|---|---|---|
| `MISTRAL_API_KEY` | — | Required for summary and quiz |
| `MISTRAL_MODEL` | `mistral-small-latest` | Mistral chat model |
| `EMBEDDING_MODEL` | `…/paraphrase-multilingual-MiniLM-L12-v2` | Local sentence-transformers model for chat search |
| `VECTOR_DB_DIR` | `vector_store` | Where ChromaDB stores transcript vectors |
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
| `MAX_ACTIVE_JOBS_PER_USER` | `3` | Active jobs per user before 429 |
| `DATABASE_URL` | — | PostgreSQL URL (required for the API) |
| `APP_ENV` | `development` | `production` makes `JWT_SECRET_KEY` mandatory |
| `JWT_SECRET_KEY` | random per process (dev only) | Signs access tokens; 32+ characters |
| `ACCESS_TOKEN_MINUTES` | `15` | Access token lifetime |
| `REFRESH_TOKEN_DAYS` | `14` | Refresh token lifetime |
| `LOG_LEVEL` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |

---

## Usage

### Streamlit app
```bash
streamlit run app.py
```

### Next.js web app
Needs Node.js 20.9+ and the REST API below running on port 8000.
```bash
cd frontend
npm install
npm run dev        # http://localhost:3000
```
See [frontend/README.md](frontend/README.md) for how it connects and how to test it.

### REST API
```bash
uvicorn api.main:app --reload
```
Interactive docs: http://127.0.0.1:8000/docs (Swagger) · http://127.0.0.1:8000/redoc

Everything except `/health`, `/ready`, register, login and refresh needs
`Authorization: Bearer <access_token>`. Users only ever see their own data; another
user's resource returns `404`, exactly like one that doesn't exist.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness probe |
| GET | `/ready` | Readiness (database, FFmpeg, Mistral key); 503 if not ready |
| POST | `/api/v1/auth/register` | Create an account |
| POST | `/api/v1/auth/login` | Get access + refresh tokens |
| POST | `/api/v1/auth/refresh` | Rotate tokens (old refresh token becomes invalid) |
| POST | `/api/v1/auth/logout` | Revoke current access token (+ refresh token if sent) |
| POST | `/api/v1/auth/logout-all` | Revoke every session |
| GET | `/api/v1/auth/me` | Current user |
| POST | `/api/v1/videos` | Full pipeline: transcript (+ translate) + summary + quiz + study guide |
| POST | `/api/v1/transcriptions` | Transcribe a video |
| POST | `/api/v1/translations` | Translate speech (e.g. Hindi) to English |
| POST | `/api/v1/summaries` | Summarize `transcript` text, a `transcript_id` or a `source_job_id`; optional `target_words` (50-2000) |
| POST | `/api/v1/quizzes` | Quiz from the same inputs; `difficulty`: `easy`, `medium` (default) or `hard` |
| POST | `/api/v1/study-guides` | Chapters, notes and flashcards from a `transcript_id` |
| GET | `/api/v1/jobs` · `/jobs/{id}` · `/jobs/{id}/result` | Your jobs, status, result |
| GET/DELETE | `/api/v1/library/videos[/{id}]` | Your videos (delete cascades) |
| GET | `/api/v1/library/videos/{id}/transcripts` · `/library/transcripts/{id}` | Transcripts with timestamped segments |
| GET | `/api/v1/library/summaries[/{id}]` | Your summaries |
| GET | `/api/v1/library/quizzes[/{id}]` | Your quizzes (answers hidden) |
| POST/GET | `/api/v1/library/quizzes/{id}/attempts` | Submit answers, see scores |
| GET | `/api/v1/library/videos/{id}/study-guides` | Study guides with their flashcards |
| POST | `/api/v1/library/flashcards/{id}/reviews` | Rate a card `again`, `good` or `easy` |
| GET | `/api/v1/library/progress` | Streak, activity, scores, cards to review |
| GET | `/api/v1/library/videos/{id}/export?format=pdf` | Study pack as `pdf` or `docx` |
| GET/POST/DELETE | `/api/v1/library/saved-videos[/{id}]` | Bookmarked videos |
| POST/GET/DELETE | `/api/v1/chat/sessions[/{id}]` | Chat sessions per video |
| GET/POST | `/api/v1/chat/sessions/{id}/messages` | Chat history; add a note |
| POST | `/api/v1/chat/sessions/{id}/ask` | Ask about the video; streams the answer (SSE) |

```bash
curl -X POST localhost:8000/api/v1/auth/register -H "content-type: application/json" \
     -d '{"email": "me@example.com", "password": "a-long-passw0rd"}'
TOKEN=$(curl -s -X POST localhost:8000/api/v1/auth/login -H "content-type: application/json" \
     -d '{"email": "me@example.com", "password": "a-long-passw0rd"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
curl -X POST localhost:8000/api/v1/videos -H "Authorization: Bearer $TOKEN" -H "content-type: application/json" \
     -d '{"url": "https://youtu.be/jNQXAC9IVRw", "summarize": true, "quiz": true}'
curl -H "Authorization: Bearer $TOKEN" localhost:8000/api/v1/jobs/<job_id>/result
```
Errors always look like `{"error": {"code": "invalid_url", "message": "..."}}`.

> Background jobs run in the API process. Run a single API process (`uvicorn`
> without `--workers N`). Jobs interrupted by a restart are marked failed.

### Command line
```bash
python main.py "https://youtu.be/<id>"         # transcript  → transcript.txt
python translator.py "https://youtu.be/<id>"   # Hindi → English → translated_output.txt
python -m core.summarizer                      # summarize transcript_test.txt → summary.txt
python test.py                                 # manual end-to-end smoke test (network)
```

---

## Learning tools
- **One AI call per study guide.** Chapters, notes, takeaways, definitions, formulas and flashcards come from a single
  Mistral call. Its reply is checked: unusable items are dropped, and chapter times are moved to a real moment in the
  transcript. If the reply is incomplete, it's tried once more.
- **Caching.** Summaries, quizzes, study guides and translations are stored per transcript and options. Asking for the
  same thing again returns the stored one without an AI call; `"refresh": true` creates a new version. Identical
  requests made at the same time share one job. Exports are cached by their content.
- **Flashcards** come back after 1, 3, 7, 14 and 30 days as you keep remembering them, and after 10 minutes when you
  forget one. A card counts as mastered from the 14-day step. Writing a new study guide replaces its cards.
- **Quiz answers can be wrong.** They're written by the AI and not checked, and small models slip most on hard,
  calculation-heavy questions.
- **PDF export** covers Latin, Greek, Cyrillic, maths symbols and Hindi. For other scripts, export to Word.
  Fonts are in `core/fonts` with their licenses.

---

## Chat with Video
1. **Index.** After transcription, whole segments are grouped into ~320-character chunks that overlap by one
   segment and keep their start/end times. They're embedded locally and stored in ChromaDB. Older transcripts are
   indexed on their first question.
2. **Retrieve.** The question finds the closest chunks. Follow-ups also search with the previous question and reuse
   what the last answer cited, so every question costs at most one Mistral call. Questions like "what is this about?"
   sample the whole video. If nothing is related, the model isn't called.
3. **Answer.** Mistral may use only those excerpts, must cite them, and must decline if they don't hold the answer.
4. **Check.** Every sentence has to be close in meaning to the transcript, and every number has to appear in it.
   Otherwise the answer is marked "couldn't be matched to the transcript". This catches invented topics and figures,
   not every error: a sentence that flips a meaning ("does" / "does not") can pass. Numbers are only checked for
   transcripts in Latin script.

**Access control.** `/ask` first loads the chat, video and transcript through owner-scoped queries (404 otherwise);
then every vector query also filters by user id. Deleting a video deletes its vectors.

ChromaDB runs inside the API process, so keep to one API process.

```bash
python -m evals.run              # retrieval quality + hallucination checks (local, free)
python -m evals.run --answers --pause 31   # also real Mistral answers, paced for 2 requests/minute
```
`tests/test_retrieval_eval.py` fails if quality drops. It's skipped until the embedding model is downloaded
(`RUN_EVALS=1` downloads it). The dataset is small and hand-written: it catches regressions, it doesn't prove quality.

---

## Testing
```bash
pytest                                    # SQLite, no services needed
TEST_DATABASE_URL=postgresql+psycopg2://user:pw@localhost:5432/empty_test_db pytest   # also on PostgreSQL
```
The tests mock yt-dlp, FFmpeg, Whisper and Mistral, so they need no network,
no FFmpeg and no API key, and never call paid APIs. `TEST_DATABASE_URL` must point
to an **empty, throwaway** database: tables are dropped between tests.
`tests/test_isolation.py` proves users can't read, change or reference each other's data.

---

## Security notes
- Secrets come only from environment variables or `.env`. `Settings` hides the key from `repr()`, and the log handler redacts it.
- Passwords are hashed with Argon2id; refresh tokens are stored only as SHA-256 hashes. No plaintext passwords or tokens are stored or logged.
- Access tokens are short-lived (15 min) HS256 JWTs with a pinned algorithm. Logout adds the token to a deny-list; logout-all invalidates every earlier token.
- Refresh tokens are single-use. Reusing an old one revokes that whole login session (stolen-token detection).
- Login returns the same error for a wrong password and an unknown email, with equal timing.
- The web UI accepts **only YouTube video URLs**. Local file paths, playlists and other hosts are rejected, which stops users from making FFmpeg read files on the server.
- FFmpeg is always called with an argument list (never a shell) and a timeout.
- Downloaded files are named by video id, never by the video title.

## Roadmap
- External job queue (Redis, Celery) for multi-process API deployments
- Rate limiting and account lockout on login
