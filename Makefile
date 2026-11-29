.PHONY: demo test lint dev-api dev-web

demo:
	docker compose up --build

test:
	cd backend && python3 -m ruff check slm_eval tests && python3 -m pytest -q

lint: test
	cd frontend && npm run lint && npm run build

dev-api:
	cd backend && DEMO_MODE=1 DEMO_PACE_MS=0 python3 -m slm_eval serve --host 127.0.0.1 --port 8000

dev-web:
	cd frontend && npm run dev
