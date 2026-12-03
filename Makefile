.PHONY: run test outcomes

run:
	docker compose up --build

test:
	docker compose run --rm web pytest

outcomes:
	docker compose run --rm web python manage.py write_outcomes
