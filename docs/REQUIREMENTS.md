# Green Cool CRM — cerințe operaționale v1
Data: 2026-12-28. Cerințe funcționale confirmate; detaliile tehnice și criteriile de acceptare sunt propuneri de implementare. Nu constituie aprobare de deployment.

## Configurație
O echipă, un depozit central, două autoutilitare cu gestiuni distincte. Entități extensibile, fără limite hardcodate. Servicii HVAC, ventilații și automatizări; TRN DRILL separat. Română, RON, Europe/Bucharest. Telefon 0722233637. SAGA WEB, nu SmartBill. Magazin online ultimul. Portal tehnicieni web responsive online inițial, aplicații native Android/iOS ulterior. Docker într-un mediu aprobat.

## P0 — flux operațional
- Clienți, adrese, echipe, calendar, solicitări publice și confirmare manuală. Prevenirea suprapunerilor la nivel DB.
- Lucrări cu stări distincte: solicitare, confirmată, alocată, în execuție, finalizată tehnic, verificată administrativ, închisă; anulare/reprogramare cu audit.
- Gestiune centrală și pe vehicul: produse, coduri de bare, serii, unități, furnizori, recepții, transferuri, rezervări, consumuri, retururi, inventar, costuri. Registru tranzacțional, fără stoc negativ sau consum duplicat; corecții prin mișcări auditate.
- Devize estimative, finale și interne; șabloane servicii, cantități, prețuri, TVA configurabil, discount, versiuni, acceptare, PDF. Costurile interne nu apar în documentele clientului.
- Portal tehnicieni: lucrări alocate, date client necesare, checklist, consumuri, serii, fotografii, semnături, pontaj. Acces controlat server-side.
- Parteneri/subcontractare: contracte, tarife, referință comandă, beneficiar distinct de partener, cerințe documentare și fotografice per partener și serviciu.
- Încărcare șabloane individuale DOCX/XLSX/PDF; mapare câmpuri validată de administrator, versiuni imuabile pentru documente emise. PDF scanat necesită mapare pozițională sau conversie validată. Nu executa macrocomenzi sau conținut activ.
- Generare automată procese-verbale montaj, recepție, punere în funcțiune, fișe service/igienizare, bon consum, raport foto, garanție, documente partener. Câmpurile lipsă se semnalează, nu se inventează. Previzualizare înainte de semnare; regenerarea după semnare produce versiune nouă.
- Fotografii obligatorii configurabile per serviciu/partener: înainte/după, unități, traseu, condens, conexiuni, etichete serii, vidare și testare unde aplicabil. Originale private, categorii și autor, copii comprimate pentru PDF. Finalizarea tehnică blocată server-side dacă lipsesc dovezile necesare; excepții autorizate și auditate.
- Dosar digital per lucrare; export ZIP cu lista explicită a documentelor și fotografiilor permise partenerului, fără costuri interne sau date nerelevante.

## P1 — resurse și administrare
- Flotă: două vehicule inițial, documente, kilometraj, alimentări, service, costuri, alocări, alerte.
- Foi de parcurs manuale/digitale: șofer, vehicul, plecare/sosire, traseu, scop, km bord, km GPS separat, opriri, lucrări asociate, aprobare, PDF și export tabelar.
- Scule individuale cu QR/serie, locație, responsabil, verificări, mentenanță și istoric.
- Pontaj individual, ore pe lucrare, aprobări; deviz intern cu materiale, manoperă și transport fără dublarea costurilor.
- Garanții, echipamente client, contracte și mentenanțe recurente.
- SAGA WEB: conector cu idempotency, jurnal și reconciliere. Mecanismul API/import/export trebuie verificat; SAGA rămâne emitent fiscal. Nu modifica direct baza contabilă.

## P2 — mobil și automatizare
- Android/iOS: selectare vehicul, START/STOP foaie de parcurs, GPS numai în sesiunea activă, indicator vizibil, permisiuni explicite, stocare locală și sincronizare idempotentă. O singură sesiune activă per vehicul; tratare întreruperi GPS, eșantioane imprecise și lipsă internet. Nu confunda distanța GPS cu odometrul.
- Detectare opriri și propunere asociere lucrări; șoferul confirmă. Rutare ulterioară; GPS în fundal necesită teste reale pe ambele sisteme. PWA nu garantează GPS în fundal.
- AI/OCR opțional pentru comenzi și identificare câmpuri; validare umană, completare deterministă, fără trimitere date către furnizori neaprobați.
## P3
Magazin online și integrare stoc/comenzi, după stabilizarea operațiunilor.

## Criterii minime de acceptare
1. Două confirmări concurente nu suprapun echipa.
2. Tehnicianul nu poate accesa lucrări nealocate, costuri interne sau fișiere străine.
3. Transferul/consumul repetat nu dublează mișcarea; seriile sunt unice în domeniul definit.
4. Devizul final păstrează prețurile istorice; modificările ulterioare sunt versiuni.
5. Lipsa unei fotografii sau verificări obligatorii blochează finalizarea inclusiv prin API.
6. Șablonul partenerului completează numai câmpuri mapate; lipsurile sunt raportate; exportul exclude documente interne.
7. Documentul semnat nu se suprascrie.
8. Două sesiuni GPS pentru același vehicul sunt respinse; STOP oprește colectarea; sincronizarea repetată nu dublează punctele.
9. Exportul SAGA repetat nu creează facturi duplicate.
10. Restaurarea DB și fișierelor este testată înainte de utilizarea datelor reale.

## Implementare și securitate
Păstrarea bootstrap-ului existent până la verificarea lui. Primul increment de cod următor: autentificare individuală, roluri, autorizare pe resurse și teste; apoi lucrări, gestiune, portal și documente. React/TypeScript și React Native sunt propuneri, nu migrare aprobată. PostgreSQL, FastAPI, migrații versionate, API modular. Date fictive în DEV, secrete în afara Git, fișiere private, audit, backup și restaurare, acces minim. Nu se aprobă implicit porturi, IPAM, DNS, TLS, egress, imagini sau deployment. Respectă aprobările administratorului.

## Decizii deschise
Șabloane reale parteneri, reguli foto per serviciu, documente fiscale validate cu contabilul, interfață SAGA WEB, metodă evaluare stoc și alocare cost transport, retenție GPS/foto, temei și informare angajați, capacitate docker01, configurație DEV aprobată. Testele Docker/PostgreSQL ale bootstrap-ului rămân de executat.
