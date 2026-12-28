# ABJAD SCHOOL

Flask-based school portal starter with Student, Teacher, Admin and public pages.

## Features
- Public landing page, sign up and sign in
- Role-based Student, Teacher and Admin dashboards
- Course management and student enrollment
- Assignments and student file submissions
- Teacher/admin grading and feedback
- Results, announcements and timetable
- SQLite database and protected uploaded files

## Run locally on macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

Open http://127.0.0.1:5000

## Create the first admin locally

Set environment variables before starting:

```bash
export ADMIN_EMAIL="your-admin-email@example.com"
export ADMIN_PASSWORD="choose-a-strong-password"
export SECRET_KEY="replace-with-a-long-random-secret"
python app.py
```

The first admin is created only if that email does not already exist. Public sign-up creates student accounts only. Admins create teacher accounts from the Users page.

## Deploy to Render

1. Push all project files to your GitHub repository.
2. In Render, create a new Blueprint or Web Service using this repository.
3. If using the included `render.yaml`, choose Blueprint deployment.
4. Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` as secret environment variables in Render.
5. Keep the persistent disk mounted at `/var/data`.

The included Render disk is important: the database and uploaded assignment files need persistent storage. Confirm that persistent disks are available on your chosen Render plan before relying on this for real school records.

## Before real school use
- Set a strong unique `SECRET_KEY` and admin password.
- Use HTTPS (Render provides this).
- Back up the persistent database and uploads regularly.
- Add privacy notice, school policies, password reset and email verification before opening registration widely.
- This is a functional starter, not a fully audited production student information system.
