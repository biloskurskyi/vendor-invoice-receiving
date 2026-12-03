# Vendor Invoice Receiving

Take-home project for Luxe Software: load vendor invoices, match them to the catalog and open purchase orders, let staff review them, and receive merchandise into inventory. The task brief is in [TASK.md](TASK.md).

## Run

Requires Docker.

```
docker compose up
```

or `make run`. The app is served at http://localhost:8080 (Django admin login at http://localhost:8080/admin/). PostgreSQL runs in the same compose project and is not exposed to the host.

On start the app applies migrations and runs `python manage.py load_reference_data`, which loads vendors, the catalog, vendor item codes and purchase orders from `data/`. Rows that already exist are left untouched, so a restart never resets stock. The admin shows this data read-only; create a login with `docker compose exec web python manage.py createsuperuser`.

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

## Configuration

Settings are read from environment variables: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`. `docker-compose.yml` supplies local-only placeholder values so the project starts with one command; set real values in the environment to override them.
