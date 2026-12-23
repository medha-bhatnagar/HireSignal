

https://github.com/user-attachments/assets/136c03d0-3263-45e3-bee7-51ed94b54e34

https://github.com/user-attachments/assets/de3c571d-7eb1-4fbe-8f82-93454b59cdca

# HireSignal

A Chrome extension that generates an AI summary of any GitHub profile and scores how well that
developer matches a pasted job description — built to help recruiters and hiring managers get a
quick, structured read on a candidate's public GitHub activity. It opens in Chrome's side panel, right
beside the profile.





## What it does

- **AI Profile Summary** — one click on any GitHub profile generates a plain-language summary of
  the developer's experience level, primary technologies, and technical strengths.
- **Job Match** — paste in a job description and get an estimated score, the skills found and not
  found in the developer's public work, and a short explanation.
- **PDF export** — either result can be exported as a PDF report.
- **Optional GitHub sign-in** — using the extension anonymously works out of the box; signing in
  raises your rate limit and uses your own GitHub API quota instead of a shared one.

## Why this project exists

This started as a working extension and became a deliberate exercise in applying real backend
system-design concepts on top of it — not just calling an LLM API, but building the infrastructure
a production system around an AI feature actually needs:

- **Authentication** — hand-rolled GitHub OAuth (not a library), issuing short-lived JWTs from a
  Django backend, with a background service worker handling the OAuth popup so it survives Chrome
  stopping if the panel closes mid-flow.
- **Two-tier rate limiting** — a lower limit for anonymous users, a higher one for signed-in users,
  enforced with database-backed fixed-window counters. Anonymous requests are also counted by IP
  address, because a device ID can be faked.
- **Caching** — profile analyses and job-match results are cached (Django's cache framework,
  database-backed), so repeat lookups of the same profile or job description cost zero additional
  LLM tokens or GitHub API calls.
- **Encrypted credential storage** — each signed-in user's personal GitHub access token is
  encrypted at rest (Fernet symmetric encryption), never exposed back to the client.
- **A shared daily AI limit** — everyone uses one free Groq key, so a counter stops new AI requests
  before the key runs out and shows a clear message. It holds when many requests arrive at once.
- **Real budget analysis** — the LLM provider's token-per-day limit, not its request-count limit,
  turned out to be the actual bottleneck once real per-request token usage was measured against it.

## Architecture

```
Chrome Extension (React + TypeScript, Manifest V3)
  ├── Side panel         — follows the open GitHub profile and keeps results for each person
  ├── Background worker  — owns the GitHub OAuth flow (chrome.identity)
  └── lib/               — auth + backend API client, kept separate from UI components
        │
        │  HTTPS (JWT or anonymous device ID)
        ▼
Django Backend
  ├── accounts/    — GitHub OAuth code-exchange, JWT issuance
  ├── clients/     — optional-auth decorator (anonymous OR signed-in, never blocked)
  ├── common/      — rate limiting, search history, field-level encryption
  ├── cache/       — cache-aside helper (Django DatabaseCache backend)
  ├── developers/  — GitHub data fetching + AI summary generation
  └── jobs/        — job-match result storage
        │
        ▼
GitHub API (per-user or shared token) + Groq (LLM inference)
```

## Tech stack

- **Frontend**: React, TypeScript, Vite, Chrome Extension Manifest V3
- **Backend**: Django, Django REST Framework, `djangorestframework-simplejwt`
- **Database**: Postgres online, SQLite for local development
- **AI**: Groq (`openai/gpt-oss-120b`)
- **Security**: Fernet field-level encryption for stored GitHub tokens

## Running it locally

You'll need your own API keys — none are distributed with this repo (see `.env.example`).

**Backend:**
```bash
cd backend_folder/dashboard_project
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then fill in each value
python manage.py migrate
python manage.py createcachetable
python manage.py runserver
```

Run the tests, which use stand-ins for GitHub and Groq:
```bash
python manage.py test
```

**Frontend:**
```bash
cd frontend
npm install
npm run build
```

Then load `frontend/dist` as an unpacked extension via `chrome://extensions` (Developer mode →
Load unpacked), open a GitHub profile and click the HireSignal icon.

For GitHub sign-in, create your own GitHub OAuth App. Put its client ID in `src/lib/config.ts` and
`.env`, and its client secret in `.env`. Set its callback URL to
`https://onaihjbkoaedkaampplmpmaidoiofppn.chromiumapp.org/`, which is this extension's permanent ID.

## Putting it online

1. Create a Postgres database. Run `migrate` and `createcachetable` from your computer with
   `DATABASE_URL` set to its address.
2. Import the repo in Vercel with `backend_folder/dashboard_project` as the root directory, and add
   the values from `.env.example`. Use a new `DJANGO_SECRET_KEY` and leave out `DJANGO_DEBUG`.
3. Put the server's address in `frontend/live-server.json`.
4. Run `npm run build:live` for a copy to share by hand (`dist-live`), or `npm run build:store` for
   the Chrome Web Store (`dist-store`).

To delete what's saved about someone and stop analyzing their profile, run
`python manage.py remove_profile <username>` with the same `DATABASE_URL`.

## Known limitations / what's next
 
- Sign-out clears local credentials but doesn't yet revoke the JWT server-side (no token
  blacklist implemented yet).
- Summaries are saved for 30 days, so they can miss recent work.
- The match score is the AI's estimate. It hasn't been tested for accuracy, so treat it as a starting
  point and not a hiring decision.
- Everyone shares about 90 AI requests a day, because the project runs on free plans.
