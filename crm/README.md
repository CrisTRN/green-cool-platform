# GREEN COOL PLATFORM — backend și interfață web

API FastAPI, PostgreSQL, portal tehnicieni și interfață operațională. Aplicația este independentă de site-ul public.

Copiați `.env.example` în `.env` local și completați valorile aprobate. Consultați [deployment](../docs/DEPLOYMENT.md).

```bash
docker compose --env-file .env config --quiet
python -m unittest discover -s tests -v
node --check app/static/app.js
node --check app/static/booking.js
```

Pentru testele PostgreSQL consultați [TESTING.md](../docs/TESTING.md). Starea validării este în [PROGRESS.md](../docs/PROGRESS.md).
