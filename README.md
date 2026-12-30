# Vendor Invoice Receiving

Take-home project for Luxe Software: load vendor invoices, match them to the catalog and open purchase orders, let staff review them, and receive merchandise into inventory. The task brief is in [TASK.md](TASK.md); design decisions are in [DECISIONS.md](DECISIONS.md); the required results file is [results/outcomes.json](results/outcomes.json).

## Run

Requires Docker.

```
docker compose up
```

or `make run`. The app is served at http://localhost:8080, on this machine only (Django admin login at http://localhost:8080/admin/). PostgreSQL runs in the same compose project and is not exposed to the host.

On start the app applies migrations and runs `python manage.py load_reference_data`, which loads vendors, the catalog, vendor item codes and purchase orders from `data/`. Rows that already exist are left untouched, so a restart never resets stock. It also creates the demo login `staff` with the password from `DEMO_USER_PASSWORD` (locally `local-dev-only-not-a-secret`), if it does not exist yet.

The last command on start, `python manage.py load_sales_example`, loads an example for discounts at checkout: one store (its discount limits are 1,000.00 and 10 pieces), the logins `maya` (associate), `dev` and `rosa` (managers) and `elena` (owner) with the same password, and two open sales, 1001 and 1002. It also leaves existing rows untouched, and does nothing if `DEMO_USER_PASSWORD` is empty. Sales are visible in the admin and through the API below.

Every page needs a login. At http://localhost:8080 staff upload an invoice file (`.json` or `.csv`, up to 1 MB), open it to see the vendor's file next to how the system read and matched it, correct a line's product (for an unknown vendor code) or quantity, and approve or reject the invoice. The Stock and Purchase orders pages show the current numbers.

The admin shows this data read-only; create an admin login with `docker compose exec web python manage.py createsuperuser`.

## API

A program submits and reads invoices with the same login (HTTP Basic; a browser session works too). Without a login the answer is 403 (no password prompt, so a browser never keeps the password for forged requests).

```
curl -u staff:local-dev-only-not-a-secret -F file=@data/invoices/inv_01.json http://localhost:8080/api/invoices/
curl -u staff:local-dev-only-not-a-secret http://localhost:8080/api/invoices/
curl -u staff:local-dev-only-not-a-secret http://localhost:8080/api/invoices/1/
```

`POST /api/invoices/` takes the file in the multipart field `file`, applies the same rules as the upload page and answers 201 with the stored invoice: its status, lines, charges and issues. A file that is not allowed (kind, size, encoding) answers 400 and nothing is stored. Amounts and quantities are JSON strings, so no decimal is lost. Approving and rejecting stay on the review screen.

### Discounts at checkout

The logins `maya`, `dev`, `rosa` and `elena` use the same password. A user sees only the sales of their own store.

| Request | What it does |
|---|---|
| `GET /api/sales/<id>/` | the sale: lines, discounts, subtotal, discount, total |
| `POST /api/sales/<id>/discounts/` | apply a discount: `percent`, and `line_id` for one item (without it, the whole sale) |
| `POST /api/discounts/<id>/approve/` | approve a pending discount |
| `POST /api/discounts/<id>/reject/` | reject a pending discount |
| `POST /api/discounts/<id>/cancel/` | cancel a pending or approved discount |
| `POST /api/sales/<id>/complete/` | complete the sale |
| `GET /api/store/`, `PATCH /api/store/` | read or change `max_discount_amount` and `max_discount_quantity`; only the owner can change them, `null` means no limit |

```
curl -u maya:local-dev-only-not-a-secret -H 'Content-Type: application/json' -d '{"percent": "10"}' http://localhost:8080/api/sales/1001/discounts/
curl -u dev:local-dev-only-not-a-secret -X POST http://localhost:8080/api/discounts/1/approve/
curl -u maya:local-dev-only-not-a-secret -X POST http://localhost:8080/api/sales/1001/complete/
```

The discount id is in the answer to the first request. Every request about a sale or a discount answers with the whole sale. A pending discount also shows `above_limits` (`percent`, `amount`, `quantity`: which limits of the person who asked, or of the store, it is above) and `needs_owner`. A broken rule answers 400, no right to do it 403, a sale of another store 404.

## Test

```
make test
```

Tests run inside the container against PostgreSQL.

## Results file

```
make outcomes
```

runs `python manage.py write_outcomes`: it takes the data as shipped, submits the 12 sample invoices in filename order with no human step, and writes `results/outcomes.json`. The whole run happens in one database transaction that is rolled back, so the working database (stock, invoices, logins) is left exactly as it was and the file is the same on every run.

## Repository layout

- `config/` — Django settings and root URLs.
- `receiving/` — the app: `parsing.py` (files to one shape), `matching.py` (vendor, items, PO, issues), `services.py` (every change to invoices and stock), `views.py` and `api.py` (pages and API over the services), `management/commands/` (data load, demo user, results file), `tests/`.
- `sales/` — the app for discounts at checkout: `models.py` (role, store, employee, sale, sale line, discount), `services.py` (discount rules, totals, every change to a sale), `api.py` (API over the services), `management/commands/` (example data).
- `data/` — the sample catalog, purchase orders and 12 invoices, as shipped.
- `results/outcomes.json` — the results file, written by `make outcomes`.

## Configuration

Settings are read from environment variables: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DEMO_USER_PASSWORD`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`. `docker-compose.yml` supplies local-only placeholder values so the project starts with one command; set real values in the environment to override them.
