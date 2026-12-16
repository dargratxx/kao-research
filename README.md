# KAO Scientific Portal

A scientific journal portal for the Kyrgyz Academy of Education (KAO). Authors submit articles, and the editorial office checks, peer-reviews and edits them; accepted articles are published, and the author pays for publication. The journal comes out 4 times a year. Planned interface languages are Kyrgyz, Russian and English (ky / ru / en); the interface is currently in Russian.

## Requirements

- Python 3.12 or newer (the project has been run on Python 3.13)
- pip
- Git

## Installation and running

1. Clone the repository:

   ```bash
   git clone https://github.com/dargratxx/kao-research.git
   cd kao-research
   ```

2. Create and activate a virtual environment.

   macOS / Linux:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

   Windows (PowerShell):

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```

   Windows (cmd):

   ```bat
   python -m venv .venv
   .venv\Scripts\activate.bat
   ```

3. Install the dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Create your local settings file from the template (it turns on development mode):

   macOS / Linux / Git Bash:

   ```bash
   cp .env.example .env
   ```

   Windows (cmd / PowerShell):

   ```bat
   copy .env.example .env
   ```

   Without `.env` the project starts in production mode and stops with
   "Не задан DJANGO_SECRET_KEY". `.env` is in `.gitignore` and must never be committed.

5. Create the database:

   ```bash
   python manage.py migrate
   ```

6. Optional: create an administrator account to open the Django admin at `/admin/` and create staff users:

   ```bash
   python manage.py createsuperuser
   ```

7. Start the development server:

   ```bash
   python manage.py runserver
   ```

8. Open http://127.0.0.1:8000/ in your browser.

## Tests

```bash
python manage.py test
```

The page-rendering test runs only when LibreOffice is installed; otherwise it is skipped.

## Roles

Authors register on the site themselves; all other users are created by a KAO staff member in the Django admin (`User.role`).

- **Author** (`author`): submits articles or saves drafts, fixes them when returned, sees comments and pays for publication.
- **Executive secretary** (`executive_secretary`): checks the submission fields and requirements, enters the anti-plagiarism originality percentage, checks revisions and the edited text, and publishes paid articles.
- **Chief editor** (`chief_editor`): assigns a reviewer, gives the final approval and sets the publication fee.
- **Reviewer** (`reviewer`): reviews the articles assigned to them and either returns them to the author with a scientific comment or passes them on.
- **Editor** (`editor`): edits the text of the article after review.
- **Administrator** (`admin`): can see the whole queue and perform any step.

## Submission cycle

Statuses in the order they are defined in `journal/models.py`; who acts on each status is defined in `journal/workflow.py`.

1. `draft`: the author saves a draft.
2. `secretary_check`: the executive secretary checks the fields and requirements.
3. `antiplagiarism`: the executive secretary enters the originality percentage.
4. `reviewer_assignment`: the chief editor assigns a reviewer.
5. `peer_review`: the reviewer reviews the article.
6. `revision`: the author revises the article.
7. `revision_check`: the executive secretary checks the revision.
8. `editing`: the editor edits the article.
9. `final_check`: the executive secretary checks the edited article.
10. `chief_approval`: the chief editor approves the article and sets the fee.
11. `awaiting_payment`: the author pays.
12. `paid`: the executive secretary publishes the article.
13. `published`: the article is published.
14. `rejected`: the submission was rejected.

Branches in the cycle:

- **Returning to the author.** The secretary (on `secretary_check` and `revision_check`), the reviewer (on `peer_review`) and the chief editor (on `chief_approval`) can send a submission back to `revision`. A comment is required.
- **After a revision.** A revised submission goes back to `secretary_check` if no reviewer has been assigned yet, and to `revision_check` otherwise.
- **Review without remarks.** The reviewer can pass the article straight to `editing`.
- **Back to the editor.** On `final_check` the secretary can return the article to `editing`.
- **Rejecting.** A submission can be rejected only by the secretary on `secretary_check` and by the chief editor on `chief_approval`, always with a comment.

## Test data

Fill the local database with demo users, an open issue and sample submissions:

```bash
python manage.py seed_demo
```

The command is safe to run more than once: it skips anything that already exists and never changes existing users or their passwords. It refuses to run when `DEBUG = False`.

All demo users get the password `Test12345!` (local development only):

| Username | Role |
| --- | --- |
| `demo_author1` | Author |
| `demo_author2` | Author |
| `demo_secretary` | Executive secretary |
| `demo_chief` | Chief editor |
| `demo_reviewer` | Reviewer |
| `demo_editor` | Editor |
| `demo_admin` | Administrator (also `is_staff` and `is_superuser`, can open `/admin/`) |

It also creates the issue "Демо-выпуск журнала КАО", open for submissions, and five submissions in these statuses:

- `secretary_check`
- `antiplagiarism`
- `peer_review` (reviewer `demo_reviewer`)
- `revision`
- `awaiting_payment` (fee 3500 som)

Each submission has a small 9-page DOCX file.

## Security

### What is protected

- **Article files are private.** Files are stored under random names
  (`submissions/2026/12/<uuid>.docx`) and are never served from `/media/`.
  They are downloaded only through `/submissions/<id>/file/`, which checks access:
  the author, staff for submitted (non-draft) articles, and only the assigned reviewer.
- **Drafts and own submissions.** Staff cannot open drafts. A staff member cannot open
  or move their own submission in the editorial queue, and an author cannot be
  assigned as the reviewer of their own article. If two staff members press buttons
  at the same time, the submission moves only once.
- **Uploaded DOCX files are checked before anyone opens them in Word:** size limit
  (`MAX_UPLOAD_MB`, 20 MB), zip bombs, macros, ActiveX, external templates/images/objects
  loaded from the internet or a network share, dangerous fields (`DDE`, `INCLUDEPICTURE`, ...),
  embedded documents, XML bombs (any DTD is rejected; XML is parsed with `defusedxml`),
  and links other than `http`, `https` and `mailto`.
  A template on the author's own computer (a document created from a `.dotx`) is allowed.
- **Embedded OLE objects: only MathType equations.** Both the `ProgID` in the document
  (`Equation.DSMT4`) and the CLSID inside the object (`{0002CE03-0000-0000-C000-000000000046}`)
  must belong to MathType; a mismatch is rejected. Everything else is rejected: embedded
  files and programs (Package), embedded Word/Excel documents, linked objects, and the old
  Microsoft Equation 3.0 (`{0002CE02-...}`), which Microsoft removed from Office because of
  its vulnerabilities. Equations made with Word's built-in editor are plain text and always
  pass. Keep Office and MathType up to date on the editors' computers.
- **Page count cannot be faked through file properties.** `docProps/app.xml` is easy to
  edit, so pages are also counted independently (`journal/docx.py`):
  - by rendering the file with LibreOffice and counting PDF pages, when LibreOffice is
    installed (`DOCX_RENDERER=auto`);
  - by estimating the layout from the content: text, fonts, sizes, line spacing,
    margins, columns, tables, images, page and section breaks. On test articles the
    real page count was within 0.93–1.19 of the estimate.

  If the file properties disagree with the content, the submission still reaches the
  secretary, but the secretary and the chief editor see a red warning about a possible
  attempt to bypass the page check, and a log of such attempts that is kept even if the
  author uploads another file. The author does not see these details. Existing files can
  be rechecked with `python manage.py check_files`.
- **Payments.** `FakeProvider` (accepts any payment) works only with
  `PAYMENT_ALLOW_FAKE=True`, which is on only in development mode. In production the site
  refuses to start until a real provider is configured (`python manage.py check`).
  The paid amount must equal the price set by the chief editor.
- **Login and registration.** 5 wrong passwords for one username, or 20 from one IP,
  lock login for 15 minutes (even with the correct password). Registration is limited to
  5 accounts per IP per hour; email is required and unique; passwords need 10+ characters;
  new users are always authors.
- **Browser protection:** Content Security Policy (only our scripts, nonce for the inline
  script), no embedding in other sites (`X-Frame-Options: DENY`, `frame-ancestors 'none'`),
  `nosniff`, `Referrer-Policy`, HttpOnly/SameSite cookies, open redirects after login are
  ignored. In production: HTTPS redirect, HSTS, Secure `__Host-` cookies.
- **Security log.** Login lockouts, rejected files, page-count mismatches and attempts to
  open someone else's file are written to the `security` logger (console / systemd journal).

### Settings

All secrets and server-specific settings come from environment variables or `.env`
(see `.env.example`). Production mode is the default; development mode is enabled only
by `DJANGO_DEBUG=True`. Before deploying, run:

```bash
python manage.py check --deploy
```

With a correct production `.env` it reports no issues.

### Security checks

```bash
pip install bandit pip-audit
python manage.py test
pip-audit -r requirements.txt
bandit -r accounts config journal -x "*/migrations/*,*/tests.py,*/test_*.py"
```

All three pass. Lines marked `# nosec` were reviewed by hand; each has a comment with the
reason. The same checks, plus `check --deploy`, are in `.github/workflows/security.yml` and
run on every push once the branch is on GitHub (the deploy check stays red until the server
settings and a real payment provider are configured). Keep Django on the latest patch
release: 6.1.1 had 9 known vulnerabilities, fixed in 6.1.4.

### Server checklist

1. `.env` on the server: no `DJANGO_DEBUG`, a new `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`,
   `DJANGO_CSRF_TRUSTED_ORIGINS`, your own `DJANGO_ADMIN_URL`, `DJANGO_BEHIND_PROXY=True`,
   `DJANGO_PROTECTED_MEDIA_PREFIX=/protected-media/`, `DJANGO_MEDIA_ROOT`, `DJANGO_CACHE_DIR`,
   a real `PAYMENT_PROVIDER`, SMTP settings.
2. Install LibreOffice for exact page counting: `sudo apt install libreoffice-writer-nogui`.
3. nginx (HTTPS only):

   ```nginx
   client_max_body_size 25m;

   location /protected-media/ {
       internal;                      # only Django can send these files
       alias /srv/kao/media/;
   }
   # Do NOT add "location /media/": article files must go through Django.

   location / {
       proxy_pass http://unix:/run/kao/gunicorn.sock;
       proxy_set_header Host $host;
       proxy_set_header X-Forwarded-For $remote_addr;
       proxy_set_header X-Forwarded-Proto $scheme;
   }
   ```
4. Keep the media folder outside any public web root (only the internal location above
   points to it) and back it up together with the database.

### Not covered by code

- Phishing look-alike domains and fake emails: use one official domain, set up SPF, DKIM
  and DMARC for its mail, and tell authors that the journal never asks for passwords or
  payments by email.
- Two-factor login for staff accounts is not implemented yet and is the recommended next
  step, because a stolen staff password gives access to unpublished articles.
- `db.sqlite3` and `media/` (uploaded files) are listed in `.gitignore` and are not
  committed to Git. Do not use real passwords or real personal data in development.

## Project structure

- `accounts/`: user model with roles, registration and login.
- `journal/`: issues, submissions, the submission cycle, comments, payments and their tests.
  `journal/docx.py` checks uploaded files and counts pages; `journal/test_security.py`
  tests the protections.
- `config/`: Django project settings and root URLs.
- `templates/`: HTML templates for all pages.
- `static/`: site CSS and JavaScript (currently on the `design-styling` branch, not yet merged into `master`).
- `design/`: wireframe mockups of the screens (PNG and HTML).
