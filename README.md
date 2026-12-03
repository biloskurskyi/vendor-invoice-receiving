# Vendor Invoice Receiving

Take-home project for Luxe Software: load vendor invoices, match them to the catalog and open purchase orders, let staff review them, and receive merchandise into inventory. The task brief is in [TASK.md](TASK.md).

## Run

Requires Docker.

```
docker compose up
```

or `make run`. The app is served at http://localhost:8080 (Django admin login at http://localhost:8080/admin/). PostgreSQL runs in the same compose project and is not exposed to the host.

## Test

```
make test
```

Tests run inside the container against PostgreSQL.

## Configuration

Settings are read from environment variables: `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`. `docker-compose.yml` supplies local-only placeholder values so the project starts with one command; set real values in the environment to override them.
