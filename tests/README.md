# Farmly Test Framework

Organized `pytest` suite covering database integrity, authentication & CSRF, RBAC, discovery, orders/reviews, producer/transporter/admin APIs, and multi-role end-to-end workflows. Each test runs against an isolated temporary SQLite database.

## Layout
- `conftest.py` — Shared fixtures (`app`, `empty_app`, `csrf_app`, `db_conn`, `client`, `csrf_client`, role-authenticated clients, `make_client`, `user_factory`, `order_factory`).
- `helpers.py` — `FarmlyClient` wrapper (with optional automatic CSRF token handling), seeded `DEMO_ACCOUNTS`, and assertion helpers (`assert_json_error`, `assert_redirect_to`, `extract_csrf_token`).
- `test_db.py` — Schema tables, idempotent seeding, foreign keys, and SQLite `CHECK`/`UNIQUE` constraints.
- `test_auth.py` — Registration, login, logout, password hashing, cookie flags, SQLi defense, strict CSRF enforcement (`TESTING=False`), and mid-session blocking/deletion.
- `test_pages_rbac.py` — Full page & API role-based access control matrix, guest redirects, landing page filtering, and CSRF meta tag checks.
- `test_discovery.py` — Producer/product search & filtering, producer detail responses, blocked-producer hiding, and favorites toggling/isolation.
- `test_orders_reviews.py` — Order creation, server-side pricing integrity, atomic stock rollback, member isolation, and review validation/ownership/duplicate rules.
- `test_producer.py` — Product CRUD & validation, cross-producer isolation, order queues (`Pending` vs `history`), and mark-ready rules.
- `test_transporter.py` — `ready`/`mine` queues, pickup/deliver state machine, and cross-transporter isolation.
- `test_admin.py` — User listing (no `password_hash` leak), search/role filters, block/unblock, and self-block guard.
- `test_workflows.py` — End-to-end multi-role lifecycles (including strict-CSRF onboarding-to-review).

## Running Tests
```bash
pytest -v                # Full suite
pytest -m security -v    # Security, RBAC, CSRF, isolation tests
pytest -m db -v          # Database schema & constraint tests
pytest -m auth -v        # Authentication & session tests
pytest -m e2e -v         # End-to-end multi-role workflows
pytest -m integration -v # API & page integration tests
```

## Optional Coverage Reporting
`pytest-cov` is not required to run the suite. If you want line/branch coverage metrics:
```bash
pip install pytest-cov
pytest --cov=. --cov-report=term-missing
```
