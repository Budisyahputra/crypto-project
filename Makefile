.PHONY: up down build logs test backend-shell db-shell

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

test:
	docker compose run --rm api pytest -v

backend-shell:
	docker compose exec api bash

db-shell:
	docker compose exec db psql -U cryptobot -d crypto_platform
