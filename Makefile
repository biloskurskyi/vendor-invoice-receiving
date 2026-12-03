.PHONY: run test

run:
	docker compose up --build

test:
	docker compose run --rm web pytest
