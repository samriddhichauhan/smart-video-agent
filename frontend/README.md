# Frontend

Next.js (App Router), TypeScript, Tailwind CSS and shadcn/ui. It talks to the FastAPI backend in `../api`.

## Run it

Start the backend first (see the [main README](../README.md)), then:

```bash
npm install
cp .env.example .env.local    # only needed if the API isn't on http://127.0.0.1:8000
npm run dev                   # http://localhost:3000
```

## How it connects

The browser never calls FastAPI or sees a token.

- `src/app/api/session/*` logs in, registers and logs out, and keeps the tokens in `httpOnly` cookies.
- `src/app/api/v1/[...path]` forwards requests with the access token and refreshes it when it expires.
  Refresh tokens are single-use, so simultaneous requests share one refresh (`src/lib/server/refresher.ts`).
  That sharing is in memory: run **one** Next.js process, or move it to a shared store first.
- Chat answers are server-sent events, passed through as they arrive (`src/lib/sse.ts`).
- State-changing requests from other origins are rejected.
- `src/proxy.ts` redirects signed-out visitors. The API does the real authorization.

| Path | What's there |
|---|---|
| `src/app` | Routes |
| `src/components/workspace` | Player, transcript, summary, study notes, flashcards, chat, export |
| `src/components/quiz` | Quiz player, page and list |
| `src/components/app` | App shell, dashboard, progress, library, submission, settings |
| `src/components/ui` | shadcn/ui |
| `src/lib` | API client, queries, types, formatting, export |

## Not there yet

The API can't edit a profile, so the profile is read-only.

## Test

```bash
npm run typecheck && npm run lint && npm test
npx playwright install chromium      # once; or set PLAYWRIGHT_CHANNEL=msedge
npm run build && npm run test:e2e
```

Browser tests run the real FastAPI app on a fresh SQLite file, with only the download, Whisper, the embedding
model and Mistral replaced (`e2e/backend.py`). They need the backend's Python packages; set `PYTHON` to choose the interpreter.
The study page also loads YouTube's player, so they need internet access.
