# Hosting the reviewer workspace

## Release model

Use the four supplied synthetic files only. Build the private SQLite store locally, then generate the aggregate release in the same checkout.

```sh
python run.py --data "/path/to/official/csv" --home "/path/to/private" --build-only
python -m cohortwin.public_release --home "/path/to/private"
python -m unittest discover -s tests
```

The generated `cohortwin/release.json` is ignored by Git. Keep it out of the public source repository and web directory. Include it only in the server function bundle. The generator starts with the dashboard groups, checks each exact candidate through the local query compiler and the shared privacy guard in order, and saves no membership lists. The menu is fixed independently of observed counts. The verified challenge release contains 293 combinations with 152 releasable totals. This protects small counts and small pairwise nested differences. It cannot guarantee privacy against arbitrary auxiliary information or comparisons across different published snapshots.

## Vercel configuration

- Use the Other framework preset. `vercel.json` configures a Python WSGI function, `node stage.mjs` for static assets, response headers and routes. The Node step copies only the five public browser assets. Keep `public/index.html`, `public/landing.js` and `public/landing.css` in the static directory.
- Deploy `api/index.py`, `cohortwin/` including the generated release, the three landing files, `stage.mjs`, `requirements.txt` and `vercel.json`. Exclude local state, all invitation files, CSV files, archives and databases. This deployment uses a file allowlist. A Git-only build lacks the generated private release. Never expose it through a public output directory.
- Connect a **private** Vercel Blob store to the project. The server uses the injected `BLOB_READ_WRITE_TOKEN`. Keep this credential server-side. Do not use a public store. Keep development and preview access limited to trusted code.
- Set a sensitive production-only variable `CT_INVITES` to a JSON map of assigned usernames to SHA-256 hex digests of independently generated random codes. Each username is 1–40 lowercase letters, digits or hyphens. Generate each code with `secrets.token_urlsafe(24)` in a private operator tool. Compute each digest using `hashlib.sha256(code.encode()).hexdigest()`. Keep the actual codes in a private location, separate from the application. Share one row privately per reviewer. Never paste a code into a URL, issue, commit, recording or submission note.
- To add a reviewer, generate and append a fresh entry. To revoke a profile, remove that entry. For a lost password, replace its digest with a fresh code and have the reviewer redeem a new profile. Each change requires a fresh production deployment. Apply protection to superseded deployment URLs. Deleting a digest does not erase historical Blob objects.

## Optional study planner

Hosted AI is off until the server has a production-only secret named `CT_STUDY_OPENAI_KEY`. Setting it adds the OpenAI option to **Ask CohorTwin** and enables `use_ai` on `/api/plan` and `/api/study-plan`. Optionally pin a compatible model with `CT_STUDY_MODEL`. Remove the secret and redeploy to turn AI off.

Guests share 100 provider attempts per UTC day, counted in the private Blob store. Each visitor also gets about 10 per ten minutes on each server instance. Repeated masked wording is answered from memory without a new call. These limits reduce cost and are not a replacement for a hard spend limit on the OpenAI project. Never ship the secret to a browser. The local CLI key is separate.

Each invite has 12 provider attempts across sessions and workers. Before calling the provider, the server reserves a create-only private Blob slot with no question, result or patient data. A failed provider call consumes its slot. Storage errors, concurrent slot collisions and exhausted budgets allow only a local interpretation when the grammar supports it. Keep slot objects for the life of the invite. Replacing the invite creates a fresh allowance. Provider charges can apply. The caller cannot select a hosted model or send tool definitions. Study comparisons use the existing release index and the same authenticated session checks.

## Session and profile boundaries

Redemption checks a high-entropy invite verifier tied to a username. A create-only object stores a display name, a fresh salt and a scrypt password verifier. Each invitation can claim one profile. The operator and reviewers have identical research permissions. There is no email collection, automated password recovery or public signup.

An opaque random token is part of an eight-hour Secure, HttpOnly, SameSite cookie. Each session requires a private server-side marker and a current invite entry. Logout deletes its marker and clears the cookie. Expired markers are rejected even if an abandoned session left a marker in storage. A housekeeping process can remove stale objects. The application uses a per-process sign-in throttle. For higher traffic, enforce a distributed rate limit, retention policy and access review. This demonstration is limited to synthetic data.

## Verification

Guest access is on by default because the deployed file holds only prechecked totals. Confirm that a signed-out visitor can open `/workspace`, run a reviewed query and see a protected result. Guests never reach the profile store. With `CT_GUEST=off`, a signed-out GET of `/workspace` must redirect to the landing page and the report, catalog and POST endpoints must refuse access. Check invite reuse, creating a profile, a fresh login, the safety checks, a protected number, and logout with an isolated temporary invite. Remove the temporary entry and redeploy before distributing access. Inspect runtime errors after the deployment.
