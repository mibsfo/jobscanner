# Deploying to Firebase

## Recommendation: Firebase Hosting + Cloud Functions (Python)

The site is static files plus a small API, so it does not need App Hosting (which is aimed at
server-rendered framework apps and runs on Cloud Run).

| Option | Billing | Fit |
| --- | --- | --- |
| **Hosting (static site) + Functions (api)** | Hosting has a no-cost tier without billing. Functions need the pay-as-you-go Blaze plan, with a no-cost usage tier | Best fit: `firebase.json` is already set up for this |
| App Hosting | Requires Blaze; bills Cloud Run CPU/memory and bandwidth beyond free limits | More than this app needs |

Check current prices on firebase.google.com/pricing before enabling Blaze, and set a budget alert.

## The database decision (needed before the API can run in the cloud)

The deployed function cannot reach a database on your own computer. Options, cheapest first:

1. **Sync to Firestore**: keep the local database as the master; after each scan, write `jobs.doc` (already
   Firestore-shaped) plus companies/settings/rules to Firestore; add a Firestore version of `repo.py`.
   Status changes from the website would write to Firestore and sync back on the next scan.
2. **Hosted Postgres** (Cloud SQL, or a managed provider): set `DATABASE_URL` as a Functions secret and
   point the scanner at it too. Simplest code-wise; has a monthly minimum.
3. **Keep it local**: only the static site on Hosting is useful then, so stay local.

## Before going public: authentication

The API has no login yet (deferred). Planned: Firebase Authentication with email/password and Google
sign-in, an allow-list of accounts, and the function verifying the ID token on every `/api/*` call.

## Steps (when the above are settled)

```bash
cd jobscanner
npm install -g firebase-tools
firebase login
cp .firebaserc.example .firebaserc          # set your project id
python3.11 -m venv functions/venv && functions/venv/bin/pip install -r functions/requirements.txt
firebase functions:secrets:set DATABASE_URL
firebase deploy --only hosting,functions
```

Hosting serves `functions/jobscanner/web`; `/api/**` rewrites to the `api` function in `us-east4` (`firebase.json`).
The **Scan now** button is hidden in the cloud; scans keep running from your computer's schedule.
