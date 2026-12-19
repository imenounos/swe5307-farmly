# Farmly — Farmer & Producer Marketplace (SWE5307 Assessment 2)

A responsive, accessible Flask + SQLite + JavaScript web application implementing the **Farmly** design from Assessment 1.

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
| Role | Email | Password |
|---|---|---|
| Member | `nikos@farmly.gr` | `Member123!` |
| Producer | `eleni@farmly.gr` | `Producer123!` |
| Transporter | `dimitris@farmly.gr` | `Courier123!` |
| Admin | `admin@farmly.gr` | `Admin123!` |

## Running Tests
```bash
pytest -v
```
