# Videoflix implementation checklist

This maps the supplied Videoflix checklist, endpoint documentation and Signals
checklist to the backend. Frontend-only behavior remains with the course frontend.

## Technical requirements

| Requirement | Implementation | Verification |
| --- | --- | --- |
| Backend/frontend separated | Backend-only project, documented API and CORS | Automated API and preflight tests |
| Django REST Framework | Domain `api/` packages, explicit serializers/views | Django system checks and API tests |
| Short single-purpose functions | Maximum 14 physical lines; helpers outside views | AST convention check |
| snake_case and meaningful names | Python modules and functions follow prior projects | Ruff and convention check |
| No unused code | Clean imports, no commented-out implementation | Ruff |
| Documentation | English docstrings, README, course setup README | Reviewed |
| PostgreSQL | Production `core.settings` uses course database environment | Configuration checked; container test pending |
| Redis caching | Versioned shared catalog cache with commit invalidation | Behavior tested using test cache; real Redis pending |
| Django RQ | Email, encoding and cleanup jobs; retry policies | RQ worker round trip using fakeredis |
| Docker | Original supplied infrastructure files unchanged | Byte-for-byte ZIP comparison; container test pending |
| Django Signals | Receivers in app `signals.py`, imported in `AppConfig.ready` | After-commit scheduling tests |
| PEP 8 | Ruff E/F/I checks and formatter | Passed |

No expensive processing runs inside signal handlers. No `pre_save` or `pre_delete`
receiver is required. Signals queue work only after database commits.

## Functional requirements

| Story | Backend implementation | Verification |
| --- | --- | --- |
| 1: Registration | Inactive account, unique email, hashed password, activation mail | Registration/uniqueness/token/mail tests |
| 2: Login | Email/password, generic errors, HttpOnly JWT cookies, inactive denial | Account and cookie tests |
| 3: Logout | Refresh blacklist, immediate session revocation, cookie deletion | Copied-cookie and expired-access tests |
| 4: Password reset | Generic request response, frontend links, 24-hour one-use token, session revocation | Reset and email rendering tests |
| 5: Video dashboard | Flat metadata list, newest first, category, thumbnail, ready videos only | Catalog/cache tests |
| 6: Playback | Protected M3U8/TS routes, 480p/720p/1080p FFmpeg encoding | Stream tests plus real encoding and FFprobe |
| 7: Legal pages | Course frontend owns those pages; no public hosting requested | No backend implementation needed |

Responsive layouts, form button states, navigation, hero rendering and player
controls are supplied frontend responsibilities. Responsive transactional emails
are implemented in this backend. The actual frontend browser workflow remains
pending until the container stack is available.

## Endpoint compatibility decisions

- The course frontend's exact URLs and payload field names are supported.
- Invalid login and refresh credentials return 401. Missing refresh cookies return
  400. Video and stream requests require authentication.
- Password reset only sends mail for eligible accounts, but responds identically
  for unknown addresses as required by the security checklist.
- Registration does not return the illustrative activation token from the PDF,
  because that would allow activation without accessing the email inbox. The
  frontend does not use this token in registration responses.
- The original video is managed through Django admin; no extra upload API or
  frontend implementation is introduced.
- Thumbnail URLs are public; originals and HLS files are private despite the
  unmodified Nginx `/media/` alias.

## Recorded local verification

Verified on 11 December 2026:

- 47 automated tests passed, including real FFmpeg conversion with audio and
  silent video input; no encoding test was skipped.
- Coverage: 99% including branches across `auth_app` and `videos_app`.
- Ruff lint and formatting checks passed.
- All authored functions, including tests and check scripts, satisfy the 14-line
  physical length limit and have docstrings.
- Django system checks passed; no missing migrations were detected.
- All seven supplied infrastructure files match their original ZIP SHA-256 hashes.
- Every pinned production dependency is available as a compatible wheel for
  CPython 3.12 on Alpine Linux ARM64, including `psycopg2-binary`.
- The local environment uses the `venv/` name already excluded by the unchanged
  course Docker ignore file. The supplied entrypoint has executable permissions.

The local interpreter is Python 3.13. Wheel availability is an additional
compatibility check, not a substitute for actually building and starting Docker.

## Verification still requiring the target environment

- Run `docker compose up --build` with Docker Desktop available.
- Verify migrations, automatic administrator creation, worker startup and Nginx
  routes against the real PostgreSQL and Redis containers.
- Configure SMTP and check delivery of both emails in an actual inbox.
- Use the supplied frontend to register, activate, log in, reset a password,
  select all playback resolutions and log out.
- Run the academy's external acceptance tests if supplied separately.

These checks are not claimed as completed by local unit/integration tests.
