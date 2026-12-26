.PHONY: backend frontend

backend:
	cd backend && .venv/bin/uvicorn main:app --reload --reload-include '.env' --port 8000

frontend:
	cd frontend && npm run dev -- --port 5174
