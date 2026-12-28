# Testare

Din crm/ cu Python și dependențele din requirements.txt și httpx instalate:

```bash
python -m unittest discover -s tests -v
node --check app/static/app.js
node --check app/static/booking.js
```

Testele HTTP folosesc un store și o identitate simulate. Pentru PostgreSQL real, folosiți exclusiv o bază dispensabilă. Scriptul crm/tests/run_isolated_postgres.py creează un cluster temporar pe socket Unix, îl oprește și îl elimină la final. Variabila PG_BIN trebuie să indice binarele unei instalări locale cu btree_gist. Nu rulați ca root. Pe macOS pot fi necesare permisiuni pentru memoria partajată.

```bash
PG_BIN=/cale/catre/bin python crm/tests/run_isolated_postgres.py
```

Testele acoperă migrații repetate, suprapuneri concurente, rollback, sesiuni, limitare autentificare și protejarea ultimului administrator. Docker, browser și aplicații native necesită validări separate.

## Verificări suplimentare

Suita izolată include MFA, backup criptat și restaurare, exporturi, planificare, notificări, SAGA simulat și sincronizare GPS. Pentru Python 3.12 instalați dependențele din crm/requirements.txt și httpx pentru testele HTTP. Folosiți binarele PostgreSQL ale mediului local pentru PG_BIN.

Auditul dependențelor se execută cu pip-audit conform docs/SECURITY.md. Sintaxa JavaScript se verifică prin node --check. Verificarea sintactică Swift nu înlocuiește build-ul Xcode. Testele Android necesită SDK 35 și Gradle.

## Test de interfață în Chrome

Testul browser_smoke.mjs verifică autentificarea, crearea și editarea utilizatorilor, păstrarea sesiunii proprii și meniul lateral pe desktop și mobil. Necesită Node 22+, Chrome și o instanță DEV dispensabilă pe loopback. Creează un utilizator fictiv în acea instanță.

```bash
CRM_TEST_URL=http://127.0.0.1:8090 CHROME_BIN=/cale/catre/chrome \
  CRM_TEST_USER=admin CRM_TEST_PASSWORD="$DEV_TEST_PASSWORD" node crm/tests/browser_smoke.mjs
```
