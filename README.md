# GREEN COOL PLATFORM

Aplicație independentă pentru CRM, gestiune, intervenții, documente și mentenanță. Site-ul de prezentare are un repository separat.

## Structură

- `crm/` — API FastAPI, interfață web, portal tehnicieni, migrații PostgreSQL și configurație Docker Compose.
- `mobile/` — aplicații native iOS și Android.
- `docs/` — arhitectură, API, securitate, testare și progres.
- `crm/app/static/branding/` — resurse vizuale și licența fonturilor.

## Pornire locală DEV

Din `crm/`, copiați `.env.example` în `.env` și completați local imaginile aprobate și parolele unice. Nu comiteți fișierul `.env`. Configurația Compose expune API-ul numai pe loopback. Consultați [deployment](docs/DEPLOYMENT.md) înainte de pornire.

```bash
cd crm
docker compose --env-file .env config --quiet
docker compose --env-file .env up --build
```

Porniți containerele numai într-un mediu DEV autorizat. Documentația de acceptanță și blocajele sunt în [PROGRESS.md](docs/PROGRESS.md).

## Teste

Cu Python 3.12 și dependențele din `crm/requirements.txt` instalate:

```bash
cd crm
python -m unittest discover -s tests -v
cd ..
PG_BIN=/cale/catre/postgresql/bin python crm/tests/run_isolated_postgres.py
```

Suita PostgreSQL creează un cluster temporar local. Detalii în [TESTING.md](docs/TESTING.md). Build-urile native necesită Xcode sau Android SDK și Gradle.
