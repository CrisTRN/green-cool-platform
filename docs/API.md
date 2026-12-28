# API DEV

Rutele sunt definite în crm/app/main.py. Prefixul este /api/v1. Interfața OpenAPI automată este dezactivată în configurația DEV curentă.

- POST /auth/login și /auth/logout gestionează sesiunea. GET /session returnează rolurile și permisiunile.
- POST /auth/password schimbă parola și revocă sesiunile.
- GET și POST /users, PUT /users/{id}, POST /users/{id}/reset-password necesită users.manage.
- GET /public/services și POST /public/bookings sunt publice. Solicitarea este în așteptare.
- GET /bookings, /teams, /customers, /appointments necesită permisiunea corespunzătoare.
- POST /teams și POST /bookings/{id}/confirm sunt autorizate în backend.

Operațiile de scriere necesită X-GC-Dev cu valoarea 1. CORS pentru origini externe nu este activat. Erorile de validare nu includ valorile introduse.

## Operațiuni

- /customer-records gestionează dosare, adrese, contacte și căutare. /customer-records/duplicates returnează potriviri pentru verificare manuală.
- /reports/customers acceptă format=csv sau format=xlsx.
- /jobs și /jobs/{id} filtrează accesul după permisiuni și alocări. Subrutele assignees, transition, reschedule, notes și checklist aplică reguli de stare.
- /calendar acceptă start, end și filtre opționale team și technician.
- /services/{code}/requirements configurează cerințele de finalizare.
- /dashboard calculează indicatorii pe interval. /openapi.json este disponibil utilizatorilor cu acces operațional.

## Stocuri și achiziții

- /stock/locations, /stock/products și /stock/products/import gestionează nomenclatorul.
- /stock/movements primește o cheie UUID de idempotency. Repetarea cu alte date este refuzată.
- /stock/balances, /stock/history și /reports/stock oferă situații autorizate.
- /purchases/suppliers, /purchases/suppliers/{id}/catalog și /purchases/orders gestionează achizițiile.

## Documente

- /quotes și /quote-templates gestionează devize și șabloane. O versiune nouă indică previous_id.
- /quotes/{id}/accept înregistrează acceptarea ultimei versiuni și produce un document nou.
- /documents generează și listează documente, iar /documents/{id}/pdf verifică hash-ul înainte de descărcare.
- /document-settings configurează prefixele înainte de prima numerotare.

## Portal teren

- /me/jobs și /me/time returnează exclusiv datele utilizatorului.
- /me/jobs/{id}/clock acceptă o cheie UUID și acțiunile travel, arrive, start, pause, resume, stop.
- /me/jobs/{id}/photos acceptă conținut JPEG sau PNG și categoria în query. /jobs/{id}/photos listează metadatele, iar /photos/{id} livrează previzualizarea autorizată.
- /me/jobs/{id}/signature păstrează o semnătură desenată imuabilă.

## Parteneri

- /partners gestionează parteneri, contracte, tarife, cerințe și reguli de export.
- /partners/{id}/template-files primește fișiere pasive, iar /templates salvează maparea unei versiuni.
- /jobs/{id}/partner asociază partenerul. /partner-documents generează documentul mapat.
- /jobs/{id}/partner-export produce ZIP numai din elementele permise și selectate.
- /public/bookings/{id}/photos primește imagini folosind tokenul temporar returnat la crearea solicitării.

## Flotă și pontaj

Endpointurile /api/v1/fleet/vehicles, /fleet/journeys, /tools, /employees și /times aplică permisiunile din access.py. Rapoartele /reports/journeys și /reports/times acceptă start și end cu fus orar și format csv sau xlsx.

## Echipamente și profitabilitate

API-ul oferă /equipment, /warranties, /service-contracts, /maintenance/generate și /profitability. Raportul acceptă start, end și group. Generatorul periodic rulează prin python crm/maintenance_tick.py cu variabilele bazei configurate.

## SAGA WEB DEV

/api/v1/saga/transfers pregătește exporturi DEV. Rutele xml, simulate, reconcile și events permit verificarea locală. Nu există transport extern activ.

## Mobil și planificare

Rutele /mobile permit sincronizarea pontajului și sesiunilor GPS. /routes creează propuneri și /routes/{id}/apply aplică după confirmare. /notifications oferă notificări interne.

## Securitate și exporturi

- /auth/mfa și acțiunile begin, confirm, disable gestionează MFA. Politica administrativă și cheia se configurează prin variabilele de mediu.
- /privacy/requests listează cererile autorizate. /privacy/customers/{id}/requests înregistrează cereri, /privacy/requests/{id}/resolve le soluționează, iar /privacy/customers/{id}/export exportă datele. /privacy/retention-review evaluează retenția fără ștergere automată.
- /exports listează rapoartele disponibile utilizatorului. /exports/{kind} oferă exporturi autorizate în formatele acceptate de raport.
- /mobile/jobs listează lucrările alocate. Fotografiile și semnăturile pot fi retransmise fără duplicare dacă datele coincid. /mobile/gps/{id}/distance calculează distanța din punctele înregistrate.

## Programări interne

- POST /bookings creează o solicitare internă în așteptare. Câmpul customer_id este opțional.
- POST /bookings/schedule primește obiectele booking și schedule și creează solicitarea și programarea într-o singură tranzacție.
- POST /bookings/{id}/schedule confirmă o solicitare existentă. Obiectul schedule conține team_id și starts_local, o dată și oră fără offset în Europe/Bucharest.
- GET /scheduling/availability acceptă date, service_code și quantity. Intervalele sugerate sunt între 08:00 și 18:00. Conflictele se verifică din nou la confirmare.
