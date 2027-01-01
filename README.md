# Emergency Response Tool

A web app that connects people who need blood with matching donors in their city.

## Start it

On Windows, double-click `run.bat`. The first run sets everything up and needs internet. Your browser then opens http://127.0.0.1:5000.

Or by hand:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Admin login: `admin@gmail.com` / `admin123`. Change it before anyone else uses the app (see Settings).

## How it works

1. A requester registers and sends a blood request with proof from the hospital.
2. The admin opens the proof, then approves or rejects the request.
3. Available donors in the same city with compatible blood see it and can accept. The admin can also assign a donor, including one from another city.
4. The requester and donor see each other's phone number.
5. The requester marks the blood as received, which closes the request.

Statuses: `Pending`, `Approved`, `Donor Assigned`, `Completed`, `Rejected`, `Cancelled`.

## Features

- **Requester:** send requests with urgency and units, follow progress, see the donor's contact, cancel or complete.
- **Donor:** save a profile, pause availability, accept a request, release it if unable to donate.
- **Admin:** totals, search and filters, proof review, ranked donor matches, block accounts, history.
- **Matching:** red cell compatibility (for example O- can give to everyone), then same city, exact group and area.
- **Security:** hashed passwords, login sessions, a limit on wrong passwords, role checks on every action, private proof files.

Dashboards refresh every 8 seconds.

## Storage

The app uses MongoDB (`emergency_db` at `localhost:27017`) if it is running when the app starts. If not, it saves to `data/db.json`. The start-up message says which one is in use. Data is not copied between the two.

MongoDB download: https://www.mongodb.com/try/download/community

Collections: `users`, `donors`, `requests`, `files` (proof documents).

## Settings

Set these as environment variables before starting:

| Name | Purpose | Default |
| --- | --- | --- |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Admin login | `admin@gmail.com`, `admin123` |
| `MONGO_URI` | MongoDB address | `mongodb://localhost:27017/` |
| `STORAGE` | `mongo` or `file` to force one | tries MongoDB first |
| `SECRET_KEY` | Signs login sessions | created in `data/secret_key` |
| `PRODUCTION` | Set to `1` online: HTTPS-only cookies, and refuses a weak admin password | off |

PowerShell example: `$env:ADMIN_PASSWORD = "a-strong-password"; python app.py`

## Put it online (free)

1. **Database:** create a free cluster at https://www.mongodb.com/cloud/atlas/register. Add a database user, allow access from `0.0.0.0/0` under Network Access (Render's free plan has no fixed address), and copy the connection string.
2. **App:** at https://dashboard.render.com choose New, then Blueprint, and select this repository. Render reads `render.yaml`.
3. When asked, enter:
   - `MONGO_URI`: the connection string, with the real password in it
   - `ADMIN_EMAIL`: any email for the admin login
   - `ADMIN_PASSWORD`: a private password of at least 12 characters

On the free plan the site sleeps after 15 minutes without visitors, and the next visit takes about a minute to load. Never write these values in a file in this repository.

## Tests

```
python -m unittest discover tests
```

Install `mongomock` to also run them against a simulated MongoDB.

## Files

```
app.py        routes, rules and matching
store.py      MongoDB and file storage
templates/    pages
static/       styles, scripts and font
tests/        automated tests
uploads/      proof documents when MongoDB is not used
render.yaml   hosting setup
```

Built with Python, Flask, MongoDB, HTML, CSS and JavaScript. The pictures in `outputs/` show the first version.
