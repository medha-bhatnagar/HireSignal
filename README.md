

https://github.com/user-attachments/assets/6ea6f396-6ecc-4332-8c53-98ad34fd588b



https://github.com/user-attachments/assets/d2005735-65d7-4abe-aa7d-9c5a96cd1c5f



https://github.com/user-attachments/assets/6aee926e-cfa2-4ecb-9872-c5ab3991320a

<div align="center">

<img src="frontend/public/icons/icon128.png" width="88" alt="HireSignal icon" />

# HireSignal

**A Chrome extension that turns any public GitHub profile into an AI summary and a job-match score, right beside the profile.**

![React](https://img.shields.io/badge/React-19-61DAFB?logo=react&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)
![Chrome MV3](https://img.shields.io/badge/Chrome-Manifest%20V3-4285F4?logo=googlechrome&logoColor=white)
![Django](https://img.shields.io/badge/Django-REST-092E20?logo=django&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Neon-4169E1?logo=postgresql&logoColor=white)
![Groq](https://img.shields.io/badge/LLM-Groq-F55036)
![Tests](https://img.shields.io/badge/tests-20%20passing-brightgreen)

**Live server:** [hire-signal-beige.vercel.app](https://hire-signal-beige.vercel.app) · **Built by** [Medha Bhatnagar](https://github.com/medha-bhatnagar)

</div>

---

## Demo

<!-- NEW DEMO: drag your side-panel recording into this spot while editing the README on GitHub.
     GitHub turns it into a link like https://github.com/user-attachments/assets/... that plays inline. -->

**Earlier version (popup), summary and job match:**

https://github.com/user-attachments/assets/136c03d0-3263-45e3-bee7-51ed94b54e34

## At a glance

| | |
|---|---|
| **What it is** | A Chrome extension (side panel) plus a Django API that read a developer's public GitHub work and use an LLM to summarize it and compare it with a job description |
| **Who it's for** | Recruiters and hiring managers who review candidates on GitHub |
| **Status** | Backend deployed on Vercel with a Neon Postgres database |
| **My role** | Solo project: product, backend, frontend, deployment |
| **Stack** | React, TypeScript, Vite, Chrome Manifest V3 · Django, Django REST Framework, PostgreSQL · Groq (`openai/gpt-oss-120b`) |
| **Tests** | 20 backend tests covering sign-in renewal, caching, rate limits, encryption and LLM failures |

## What it does

1. **Open any GitHub profile** and click the HireSignal icon. The side panel opens next to the page and follows you from one profile to the next.
2. **AI summary:** a plain-language read on the developer's experience level, main technologies and strengths.
3. **Job match:** paste a job description to get an estimated score, the skills found and not found in their public work, and a short explanation. The job description stays in place, so you can compare several candidates for one role.
4. **PDF export:** save either result as a report to share.
5. **No account needed.** Signing in with GitHub is optional and raises your limit.

## Engineering highlights

This started as an LLM feature and became an exercise in building everything a production AI feature needs around it.

- **Hand-rolled GitHub OAuth with short-lived JWTs.** The Django backend exchanges the code and issues access and refresh tokens. A background service worker owns the sign-in flow, so it finishes even if the panel closes halfway through.
- **Encrypted credentials.** Each signed-in user's GitHub token is encrypted at rest with Fernet and never sent back to the client.
- **Two-tier rate limits that hold under load.** Anonymous and signed-in users get different limits, counted with database row locks so simultaneous requests are counted correctly. Anonymous use is also counted by IP address, because a device ID can be faked.
- **A shared daily AI cap.** Everyone shares one free Groq key, so a counter stops new AI requests before the key runs out and shows a clear message. In a concurrency test it allowed exactly 90 of 150 simultaneous requests.
- **Caching that saves real money.** Summaries and job matches are cached in the database, so repeat lookups use no extra LLM tokens or GitHub API calls. Summaries refresh after 30 days.
- **Budget analysis with real numbers.** Measuring token use per request showed the provider's daily *token* limit, not its request limit, was the real constraint.
- **Reliable LLM output.** Replies are checked as JSON (score range, skill lists) and retried once if malformed. Failed matches are never saved.
- **Tech stack detection.** Languages and dependency files are read through the GitHub API to see what a developer actually builds with.

## Product decisions

- **Side panel instead of a popup.** The first version was a popup that covered the profile. The side panel keeps results visible beside the profile being reviewed.
- **Structured results instead of one block of text.** Score, skills found, skills not found and a short explanation, so a recruiter can scan it in seconds.
- **Honest labels.** Scores are marked as AI estimates and skills as "not found" instead of "missing," since public work doesn't show everything a person can do.
- **Optional sign-in.** People can try it right away, with higher limits as the reason to sign in.
- **$0 a month to run.** Free tiers throughout, with the AI cap keeping usage inside them.
- **Privacy.** A published privacy policy and a command to remove anyone's saved profile on request.

## Architecture

```
Chrome extension (React + TypeScript, Manifest V3)
  ├── Side panel         follows the open GitHub profile and keeps results for each person
  ├── Background worker  owns the GitHub OAuth flow (chrome.identity)
  └── lib/               auth, API client and PDF export, kept separate from UI components
        │
        │  HTTPS (JWT or anonymous device ID)
        ▼
Django backend (Vercel)
  ├── accounts/    GitHub OAuth code exchange, JWT issuance
  ├── clients/     optional-auth decorator (anonymous or signed in, never blocked)
  ├── common/      rate limiting, field-level encryption, privacy pages, admin commands
  ├── cache/       cache-aside helper (database-backed cache)
  ├── developers/  GitHub data fetching, tech stack detection, AI summaries
  ├── analysis/    job-match analysis
  ├── jobs/        job-match result storage
  └── ai/          LLM calls and output checks
        │
        ▼
GitHub API (per-user or shared token) · Groq (LLM) · Neon Postgres
```

## Try it

1. Clone the repo and build the extension against the live server:
   ```bash
   cd frontend
   npm install
   npm run build:live
   ```
2. Go to `chrome://extensions`, turn on **Developer mode**, click **Load unpacked** and choose `frontend/dist-live`.
3. Open any GitHub profile and click the HireSignal icon. The first result can take up to a minute.

## Run it locally

You'll need your own API keys. None are included in this repo (see `.env.example`).

**Backend**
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

**Frontend**
```bash
cd frontend
npm install
npm run build
```
Load `frontend/dist` as an unpacked extension.

For GitHub sign-in, create your own GitHub OAuth App. Put its client ID in `src/lib/config.ts` and `.env`, and its client secret in `.env`. Set its callback URL to `https://onaihjbkoaedkaampplmpmaidoiofppn.chromiumapp.org/`, which is this extension's permanent ID.

<details>
<summary><b>Deploying your own copy</b></summary>

1. Create a Postgres database. Run `migrate` and `createcachetable` from your computer with `DATABASE_URL` set to its address.
2. Import the repo in Vercel with `backend_folder/dashboard_project` as the root directory, and add the values from `.env.example`. Use a new `DJANGO_SECRET_KEY` and leave out `DJANGO_DEBUG`.
3. Put the server's address in `frontend/live-server.json`.
4. Run `npm run build:live` for a copy to share by hand (`dist-live`), or `npm run build:store` for the Chrome Web Store (`dist-store`).

To delete what's saved about someone and stop analyzing their profile, run `python manage.py remove_profile <username>` with the same `DATABASE_URL`.
</details>

## Limitations and what's next

- The match score is the AI's estimate. It hasn't been tested for accuracy, so treat it as a starting point, not a hiring decision.
- Everyone shares about 90 AI requests a day, because the project runs on free plans.
- Summaries are saved for 30 days, so they can miss recent work.
- Sign-out clears local credentials but doesn't yet revoke the JWT on the server.
- Next: Chrome Web Store release, and testing match scores against labeled examples.

## How it was built

I wrote the original Django backend myself. I built the frontend and later updates with AI tools, including Claude, and checked the work with automated tests and hands-on testing in Chrome.
