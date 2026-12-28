# Deployment DEV

Deploymentul pe server necesită aprobarea administratorului. Configurați în `crm/.env` imaginile Python 3.12 și PostgreSQL 16 aprobate, parole unice și opțiunile de securitate. Păstrați secretele în afara Git.

Din `crm/` validați configurația cu `docker compose --env-file .env config --quiet`. API-ul este legat de 127.0.0.1, implicit pe portul 8090. Baza de date nu expune porturi. Cookie-urile Secure trebuie activate pentru HTTPS.

Build-ul Docker, validarea PostgreSQL 16 și acceptanța operațională rămân de verificat. Pentru rollback folosiți o copie verificată a datelor și o versiune compatibilă a aplicației. Nu ștergeți volumele.
