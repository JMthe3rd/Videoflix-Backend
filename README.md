# Videoflix Backend

A Django REST Framework backend for the Developer Akademie Videoflix frontend.
Only backend code is included. The structure follows the previous Quizly and
KanMind projects: domain apps, separate `api/` packages and English docstrings.

## Requirements

- Docker Desktop with Docker Compose for the application stack.
- The supplied frontend, started separately on `http://127.0.0.1:5500`.
- An SMTP account for actual email delivery. Console email is available locally.

The course stack runs Python 3.12, PostgreSQL, Redis, Gunicorn and Nginx.
FFmpeg is already installed by the supplied Dockerfile. PostgreSQL is always
the application database; SQLite is used only by the isolated automated tests.

## Docker setup

The supplied `backend.Dockerfile`, `backend.entrypoint.sh`,
`docker-compose.yml`, `nginx.conf`, `.dockerignore`, `.gitattributes` and
`.env.template` are unchanged. The original setup README is preserved in
[DOCKER_SETUP.md](DOCKER_SETUP.md).

From this directory, create your local configuration if it does not exist:

```bash
cp .env.template .env
```

Keep all existing variable names. Set a random `SECRET_KEY`, database credentials
and administrator password. Configure the SMTP entries with your mail provider's
settings. The `.env` file is ignored by Git and must not be submitted.

The prepared local workspace already contains a `.env` with generated passwords
and console email. Do not overwrite it unless intentionally replacing that setup.
The administrator username and password are in `DJANGO_SUPERUSER_USERNAME` and
`DJANGO_SUPERUSER_PASSWORD` inside that file.

Start the complete stack:

```bash
docker compose up --build
```

The course entrypoint collects static files, applies migrations, creates the
administrator, starts the RQ worker and launches Gunicorn. Nginx exposes port 8000.
Migration files are included in the repository.

- Admin: http://127.0.0.1:8000/admin/
- Queue monitor (staff only): http://127.0.0.1:8000/django-rq/
- API base: http://127.0.0.1:8000/api/

Stop containers without deleting data:

```bash
docker compose down
```

PostgreSQL, Redis, thumbnails and static files use the course Docker volumes.
Original videos and HLS outputs live in `private_media/` inside the project bind
mount. Back up that directory together with the database and public media volume.

## Email configuration

For SMTP delivery use the existing `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`,
`EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL` and `DEFAULT_FROM_EMAIL`
variables. TLS and SSL must not both be enabled. An app password may be required
by your mail provider.

For local testing without an SMTP provider, add:

```dotenv
EMAIL_BACKEND=django.core.mail.backends.console.EmailBackend
DEFAULT_FROM_EMAIL=Videoflix <noreply@example.com>
```

Console mode prints the complete email in the backend worker logs; it does not
send a message to an inbox:

```bash
docker compose logs -f backend
```

To enable actual delivery, remove `EMAIL_BACKEND` or set it to
`django.core.mail.backends.smtp.EmailBackend`, then restart the stack.

Emails contain both plain text and responsive HTML, with an embedded PNG logo
converted from the supplied SVG. The layouts follow the course email designs.
Links target the supplied frontend with `uid` and `token` query parameters.
Password reset links expire after 24 hours and become invalid after use.
Activation tokens are separate from reset tokens and expire after 24 hours too.

New inactive users trigger activation email jobs through `post_save`.
`transaction.on_commit` prevents the worker from reading uncommitted accounts.
SMTP failures are retried up to three times. Failed jobs are visible in the queue
monitor. An administrator can resend activation emails using the user list action.
Redis must be available when submitting work; after a queue outage, use the
resend action to recover registrations whose account was already persisted.

## Frontend integration

The frontend is provided separately at:
https://github.com/Developer-Akademie-Backendkurs/project.Videoflix

No frontend files need to be changed for the default configuration.
Start its static server from the frontend directory:

```bash
python3 -m http.server 5500 --bind 127.0.0.1
```

Open http://127.0.0.1:5500/. Keep the frontend and backend on `127.0.0.1`
consistently so the browser sends same-site cookies. The frontend's API base
already points to `http://127.0.0.1:8000/api/`.

The default CORS configuration allows both `localhost:5500` and `127.0.0.1:5500`
with credentials. For a different local frontend address, add these environment
variables and restart the containers:

```dotenv
FRONTEND_URL=http://127.0.0.1:5500
CORS_ALLOWED_ORIGINS=http://localhost:5500,http://127.0.0.1:5500
```

`FRONTEND_URL` controls the email destinations. Trusted origins for Django admin
CSRF protection remain configurable through the course `CSRF_TRUSTED_ORIGINS`.
API writes require JSON and reject untrusted browser origins, matching the
existing frontend without requiring a new CSRF header.

## Accounts and authentication

Registration accepts `email`, `password` and `confirmed_password`.
Accounts remain inactive until the emailed activation link is opened. Email
uniqueness is enforced case-insensitively by both validation and a database
constraint. Django password validators apply to registration and reset.

Login accepts email/password and sets host-only `access_token` and `refresh_token`
HttpOnly cookies. Access tokens last 30 minutes, accommodating the frontend's
20-minute refresh interval. Refresh tokens last one day. Cookie `SameSite` is
`Lax`; `COOKIE_SECURE=True` can be set for HTTPS environments.

Every protected request verifies the JWT signature, expiry, user and login
session. Logout blacklists the refresh token, revokes its session immediately and
clears both cookies, including when the access cookie has expired. Copied access
cookies cannot be reused after logout. A password reset revokes all login sessions.
Missing refresh cookies return 400; invalid refresh cookies return 401.

Login errors do not disclose whether the account exists or is inactive. Duplicate
registration errors are generic. Password-reset requests return the same success
message for known and unknown valid email addresses.

The registration response intentionally omits the illustrative activation token
shown in the endpoint PDF. Returning it would bypass the required email ownership
check. The frontend does not consume that value. Refresh responses include the
access value shown in the endpoint documentation; browser authentication uses
the HttpOnly cookie.

## API endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| POST | `/api/register/` | Register an inactive account |
| GET | `/api/activate/{uidb64}/{token}/` | Activate the account |
| POST | `/api/login/` | Set access and refresh cookies |
| POST | `/api/logout/` | Revoke the session and delete cookies |
| POST | `/api/token/refresh/` | Renew the access cookie |
| POST | `/api/password_reset/` | Request a reset email |
| POST | `/api/password_confirm/{uidb64}/{token}/` | Set a new password |
| GET | `/api/video/` | List ready videos, newest first |
| GET | `/api/video/{id}/{resolution}/index.m3u8` | Fetch a protected HLS playlist |
| GET | `/api/video/{id}/{resolution}/{segment}` | Fetch a protected TS segment |

Password confirmation accepts `new_password` and `confirm_password`.
Video routes require a valid access cookie. The list is a flat array without
pagination and includes `id`, `created_at`, `title`, `description`,
`thumbnail_url` and `category`. Unsupported resolutions and missing files return
404; unauthenticated video requests return 401.

## Video administration and processing

1. Sign in to the Django admin.
2. Add a video with title, description, category and an original video file.
3. Wait for the status to change from **Processing** to **Ready**.
4. Open the frontend with an activated account to view and play the video.

Supported upload extensions are MP4, MOV, MKV, WebM and AVI. FFmpeg verifies the
actual contents during conversion; invalid videos become **Failed**. The supplied
Nginx configuration permits uploads up to 2 GB. No third-party movie files or
sample accounts are bundled.

A background RQ job produces H.264/AAC VOD HLS output in 480p, 720p and 1080p,
with six-second segments and aligned keyframes. A JPEG thumbnail is generated
from the first frame. All renditions must succeed before the catalog exposes the
video. Silent sources are supported. Aspect ratio is maintained with even widths.

The original source is immutable after creation to avoid races with queued jobs.
Metadata can be edited. To replace a source, delete the video and create a new
entry. Deletion queues removal of the associated originals, HLS and thumbnail.
Use **Retry processing failed videos** in admin after fixing a processing problem.
FFmpeg failures are recorded in worker logs and safe status messages in admin.
Jobs automatically retry once; each FFmpeg command has a 900-second deadline,
and the complete video job has a 3600-second deadline.

Optional additional settings:

```dotenv
VIDEO_TASK_TIMEOUT=3600
FFMPEG_TIMEOUT=900
FFMPEG_PRESET=veryfast
```

Catalog metadata is cached in Redis for five minutes and invalidated on committed
metadata changes and processing outcomes. Authentication runs before cache reads.
Versioned cache keys prevent an older concurrent request from restoring stale
catalog entries. API responses use `Cache-Control: private, no-store`.

Originals and HLS output are deliberately outside `/media/`: the unchanged course
Nginx configuration serves that directory without authentication. Only thumbnails
are public. Playlists and segments are delivered through authenticated API routes,
and segment names are allowlisted to prevent path traversal.

## Automated checks

For local tests, use Python 3.12 or newer:

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements-dev.txt
python manage.py test tests --settings=core.test_settings
python -m coverage run manage.py test tests --settings=core.test_settings
python -m coverage report
python -m ruff check .
python -m ruff format --check .
python scripts/check_conventions.py
python scripts/check_course_files.py
python manage.py makemigrations --check --dry-run --settings=core.test_settings
```

The name `venv` matches the unchanged course `.dockerignore`, keeping local
dependencies out of the Docker build context.

On Windows use `venv\Scripts\Activate.ps1` to activate the environment.
The test configuration uses SQLite, a local memory cache, a fake Redis server
for real RQ enqueue/worker tests and a local memory email backend. Those test
substitutions do not alter the Docker settings or application database.
Tests use temporary file directories and never modify real video data.

If FFmpeg and FFprobe are installed locally, the integration test generates a
synthetic clip, encodes all three real resolutions, probes their heights and
fetches authenticated HLS manifests. Without FFmpeg that test is explicitly
skipped. FFmpeg is present in the course Docker image.

To run tests inside the production stack, install development dependencies first:

```bash
docker compose exec backend pip install -r requirements-dev.txt
docker compose exec backend python manage.py test tests --settings=core.test_settings
```

`core.settings` remains the normal entrypoint. `core.test_settings` must only be
used for automated tests.

## Project structure

- `core/`: application settings, entrypoints and central URL configuration.
- `auth_app/`: users, revocable sessions, emails and account API.
- `videos_app/`: video metadata, private storage, signals, encoding and API.
- `tests/`: account, streaming, queue and real FFmpeg tests.
- `scripts/check_conventions.py`: function length and naming checks.
- `DOCKER_SETUP.md`: unchanged original course instructions.
- `docs/CHECKLIST.md`: implementation and verification mapping.

Functions have at most 14 physical lines, including their signature and docstring.
The convention check excludes generated migrations and permits framework-defined
names such as `setUp`. Views handle HTTP responses; helpers live outside views.

## Submission and verification limits

Submit only this backend directory as the GitHub repository. Keep `.env`, virtual
environments, user media, static build output and local test artifacts out of Git.
The supplied frontend and course documents are not copied into the backend.
A public deployment is not required for this assignment.

Local application checks and the real FFmpeg integration pass. A full Docker
build/start, PostgreSQL/Redis service integration and a browser workflow against
the container stack still need to be verified on a computer with Docker Desktop.
Actual SMTP inbox delivery also requires your provider configuration. See
`docs/CHECKLIST.md` for the precise verification status.

## Reference documentation

- [Django email](https://docs.djangoproject.com/en/5.2/topics/email/)
- [Django transaction commit callbacks](https://docs.djangoproject.com/en/5.2/topics/db/transactions/#performing-actions-after-commit)
- [Django RQ](https://github.com/rq/django-rq)
- [Simple JWT](https://django-rest-framework-simplejwt.readthedocs.io/en/stable/)
- [FFmpeg HLS muxer](https://ffmpeg.org/ffmpeg-formats.html#hls-2)
