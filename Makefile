.PHONY: backend frontend phones

backend:
	cd backend && .venv/bin/uvicorn main:app --reload --reload-include '.env' --port 8000

frontend:
	cd frontend && npm run dev -- --port 5174

# Serves the apps to phones on the same trusted Wi-Fi or hotspot, over HTTPS.
# There are no logins, so do not run this on a public network.
phones: frontend/.cert/cert.pem
	cd frontend && GG_PHONES=1 npm run dev

frontend/.cert/cert.pem:
	mkdir -p frontend/.cert
	openssl req -x509 -newkey rsa:2048 -nodes -days 30 -subj /CN=galiguide.local \
		-addext "subjectAltName=DNS:localhost,DNS:galiguide.local" \
		-keyout frontend/.cert/key.pem -out $@
