# Farmly — Farmer & Producer Marketplace (SWE5307 Assessment 2 — v2)

A responsive, accessible Flask + SQLite + JavaScript web application, personalized with Disney Comic Universe demo data.

## Tech Stack
- **Backend:** Python 3, Flask
- **Database:** SQLite (`farmly.db`, auto-initialized and seeded on first run)
- **Frontend:** HTML5, CSS3 (Grid, Flexbox, custom properties, responsive breakpoints at 375px / 768px / 1280px), Vanilla JavaScript (`fetch` API)
- **Maps:** Leaflet + OpenStreetMap tiles
- **Security:** Password hashing via Werkzeug (`scrypt`/`pbkdf2`), parameterized SQL queries (`?`), server-side role-based access control, CSRF token protection, `HttpOnly` & `SameSite=Lax` session cookies.

## Setup & Run
```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

pip install -r requirements.txt
python app.py
```
Open `http://127.0.0.1:5000` in your browser.

## Demo Accounts
| Role | Name | Email | Password |
|---|---|---|---|
| Member | Donald Duck | `donald@farmly.gr` | `NYC_Password123!` |
| Producer | Scrooge McDuck | `scrooge@farmly.gr` | `NYC_Password123!` |
| Producer | Daisy Duck | `daisy@farmly.gr` | `NYC_Password123!` |
| Producer | Grandma Duck | `grandma@farmly.gr` | `NYC_Password123!` |
| Transporter | Launchpad McQuack | `launchpad@farmly.gr` | `NYC_Password123!` |
| Admin | John Menounos | `admin@farmly.gr` | `NYC_Password123!` |

## Running Tests
```bash
pytest -v
```
