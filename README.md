# Classwise coaching portal

A Django web app for managing coaching-centre faculty, classes, subject groups,
students, assessments, marks, attendance, combined invoices and fee receipts.

## Run locally on Windows

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser --username owner
python manage.py runserver
```

On initial setup, `createsuperuser` prompts for the Owner email and password.
Choose and store those credentials securely; no default password is embedded in
the source. The custom user manager assigns the Admin role to this superuser.
This existing project already has an initial custom-user migration, so preserve
that migration and database rather than recreating them. Passwords are stored
as Django password hashes and cannot be retrieved as plaintext. Only one Owner
account is allowed.

Open `http://127.0.0.1:8000/` for the STC welcome page and sign-in link, or
`http://127.0.0.1:8000/admin/` for the Django admin interface.

After signing in, Admin users are sent to `/admin-dashboard/` and Faculty users
to `/faculty-dashboard/`. The root URL dispatches users to the dashboard for
their role. Admin-only institute reports are available at `/reports/`.

## First-time setup

1. Add an academic year and select the current year. STC automatically creates
   the default section A class groups and subject offerings: Standards 9–10
   (Gujarati/English) get Maths, Science, Social Science and English; Standards
   11–12 Science groups get Physics, Chemistry, Maths and Biology; Commerce
   groups get Acc, Stat, Eco and BA. Commerce groups are created for both
   mediums because each class group is medium-specific. For an existing
   academic year without groups, select it in **Academic years** and run
   **Create default class groups and subjects**. Additional sections can be
   added from **Class groups**; their default subject offerings are added
   automatically.
3. Create faculty from **Manage faculty**. Enter their name, login username,
   mobile number, password and confirmation; choose standards, then choose the
   subjects to teach. Each selected standard/subject pair is assigned across
   all existing mediums, streams and academic years that offer it. The account
   forces a password change at first sign-in. Admins can edit or permanently
   delete faculty accounts; deleting a faculty account also removes their
   teaching assignments.
4. Create students from the Admin dashboard. Choose a class group to load its
   subjects, then select the subjects the student attends. Student enrollments
   are limited to offerings for that class group. Faculty may update shared
   profile/contact details for students in their assigned subject roster;
   class placement and subject enrolments remain Admin-controlled.
5. Add configurable billing periods and per-offering fee structures. Add
   discounts and individual student adjustments as needed.
6. Generate each student's combined invoice for a billing period. Faculty enter
   receipt numbers when recording payments; each number must be unique across
   the institute within that academic year, regardless of which faculty member
   records it.

Faculty can view students enrolled in their assigned offerings and can record
attendance, marks, assessments and payments only for those offerings/students.
They can update shared student profile/contact details for students in their
assigned subjects, but cannot change class placement, subject enrolments,
active status, or manage institute fee policy. Admin manages the central student
database, including academic groups, subject enrollments, student addresses and
multiple student/guardian phone numbers. The legacy primary and guardian phone
fields remain available for existing data. Admin also manages billing periods,
fee structures, discounts, individual adjustments and invoice generation.
Receipt numbers are unique across the institute within each academic year.
Removing a faculty assignment no longer deletes a student's subject enrollment.
Students with financial history are deactivated rather than deleted, preserving
records.

## Password handling

Never store or email plaintext passwords. Django hashes passwords before saving
them. The Owner sets a one-time temporary password in the faculty creation
form; the application records only the hash and a flag requiring a password
change at first sign-in. Share temporary credentials using a private channel.
Faculty can change their password from the account security page; the Owner can
edit, deactivate or reset faculty accounts in the admin site. Faculty accounts
cannot self-register.

## Database configuration

SQLite is the local default. To use PostgreSQL, install the declared
`psycopg[binary]` dependency and set:

```powershell
$env:DJANGO_DB_ENGINE = "postgresql"
$env:POSTGRES_DB = "classwise"
$env:POSTGRES_USER = "classwise_app"
$env:POSTGRES_PASSWORD = "<secret from your secret manager>"
$env:POSTGRES_HOST = "localhost"
$env:POSTGRES_PORT = "5432"
```

For a managed PostgreSQL provider that supplies a connection URL, set
`DATABASE_URL` instead of the `POSTGRES_*` variables. Keep that value in the
provider's secret settings, never in Git.

The optional `.env.example` documents environment settings. Django does not
automatically parse `.env` files; load variables from your shell, IDE, service
manager or deployment platform.

## Deployment configuration

Before deploying, set `DJANGO_SECRET_KEY` to a private random value,
`DJANGO_DEBUG=false`, and `DJANGO_ALLOWED_HOSTS` to a comma-separated list of
the site's hostnames. Configure `DJANGO_CSRF_TRUSTED_ORIGINS` for exact HTTPS
origins if needed. With debug disabled, HTTPS redirects, secure session/CSRF
cookies, and HSTS are enabled by default. If TLS terminates at a reverse proxy,
trust its HTTPS header only when the proxy is under your control. Use
PostgreSQL, HTTPS, managed backups and a secret manager for a live online
deployment. Gunicorn is included as the production WSGI server and WhiteNoise
serves collected static files. The local runserver is for development only.

On a Linux host, configure dependency installation, migrations, static-file
collection, and the WSGI start command as separate build/release/start steps:

```text
python -m pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py collectstatic --noinput
gunicorn coaching.wsgi:application --bind 0.0.0.0:$PORT
```

Use the hosting provider's secret/configuration settings for environment
variables, and follow its instructions for persistent PostgreSQL storage and
HTTPS. Do not run `runserver` as the public production server.

Run checks with:

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test portal
python manage.py collectstatic --noinput
```

## GitHub review and release flow

The GitHub Actions workflow runs Django checks, migration checks, the portal
test suite against PostgreSQL, static-file collection, and Django's production
security checks on pushes and pull requests targeting `main`.

For changes to reach real users only after review:

1. Keep production credentials and student data out of Git. `.gitignore`
   excludes the local database, `.env`, uploaded media, and virtual environment.
   The workflow deploys application code only; local SQLite records are not
   copied to the production database.
2. Push changes on a feature branch and open a pull request into `main`.
3. Review the changes and require the **Django CI** check to pass before merging.
   Configure this under the GitHub repository's branch protection/rulesets.
4. Configure your hosting provider to deploy from `main`. Merging the reviewed
   pull request then triggers the host's deployment. Keep automatic deployment
   from feature branches disabled.

The local Git repository is initialized on `main`, but it has no commit or
GitHub remote yet. Create a private GitHub repository, review the files, then
commit and push this project. Configure a rule for `main` that allows changes
through pull requests and requires the **Django CI / test** check to pass before
merging. Merging is the confirmation that sends the change toward production.

## Render deployment

The root `render.yaml` defines a Singapore-based web service, static collection,
pre-deploy database migrations, and deployment from `main` only after GitHub CI
checks pass. In Render, create a Blueprint from the GitHub repository and enter
your existing PostgreSQL connection URL when prompted for `DATABASE_URL`.
Render generates `DJANGO_SECRET_KEY`; the service hostname is read from Render
automatically. Add any custom domain to `DJANGO_ALLOWED_HOSTS` in Render's
environment settings.

The Blueprint selects Render's paid `0.5c-512mb` web plan; review current
pricing before applying it. It does not create a database. Confirm your
existing database permits connections from Render and configure any required
TLS options with its provider. Render terminates HTTPS and redirects inbound
HTTP at its load balancer; the Blueprint trusts Render's forwarded HTTPS header.
Do not use this deployment for real student records until backups and recovery
have been tested. No GitHub repository has been created or Render service
provisioned from this workspace.

## Daily attendance

Faculty select one of their assigned class/subject offerings and today's date.
The roster includes only active students enrolled in that offering. Checked
students are marked present and unchecked students absent. Submitting records
attendance for the entire roster at once; the date is validated server-side to
allow today only, and attendance for an offering is locked after submission.
