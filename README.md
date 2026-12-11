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

4. Create the database:

   ```bash
   python manage.py migrate
   ```

5. Optional: create an administrator account to open the Django admin at `/admin/` and create staff users:

   ```bash
   python manage.py createsuperuser
   ```

6. Start the development server:

   ```bash
   python manage.py runserver
   ```

7. Open http://127.0.0.1:8000/ in your browser.

## Tests

```bash
python manage.py test
```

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

## Security notes

- This is a study project, not a production system.
- Payment is simulated: `journal.payments.FakeProvider` confirms any payment, and no real money is involved.
- Do not use real passwords or real personal data.
- `db.sqlite3` and `media/` (uploaded files) are listed in `.gitignore` and are not committed to Git.
- `config/settings.py` is set up for development only: `SECRET_KEY` is a hard-coded insecure key and `DEBUG = True`. Both must be changed before any public deployment.

## Project structure

- `accounts/`: user model with roles, registration and login.
- `journal/`: issues, submissions, the submission cycle, comments, payments and their tests.
- `config/`: Django project settings and root URLs.
- `templates/`: HTML templates for all pages.
- `static/`: site CSS and JavaScript (currently on the `design-styling` branch, not yet merged into `master`).
- `design/`: wireframe mockups of the screens (PNG and HTML).
