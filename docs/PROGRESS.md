# Progres

## Increment 01

- Sursa: branch feature/crm-dev-bootstrap, snapshot recuperat prin conectorul GitHub din PR #1. Clonarea Git locală nu a putut autentifica repository-ul privat.
- Implementate: sesiuni revocabile, administrare utilizatori și roluri, schimbare și resetare parolă, protecția ultimului administrator, limitare autentificare persistentă, UI administrare.
- Migrații: reparată versiunea 2 invalidă sintactic din snapshot și adăugată versiunea 3. Migrația 1 rămâne neschimbată.
- Teste: 18 teste API/unitare trecute. PostgreSQL 18 local izolat cu btree_gist a trecut testele de concurență și identitate. PostgreSQL 16 în Compose și Docker rămân nevalidate.
- Blocaje: infrastructura infrastructura țintă și accesul SAGA nu au fost validate. MFA administrativ și limitarea publică anti-abuz rămân deschise. Nu există aprobare PROD.
- Următoarea activitate: extinderea CRM cu dosare clienți, alocări tehnicieni și fluxuri de lucrări, cu teste PostgreSQL.

## Increment 02

- Implementate: dosare clienți cu adrese și contacte, căutare, identificare duplicate fără unificare, export CSV/Excel, calendar pe interval, alocări tehnicieni, tranziții auditate și reprogramare.
- Portalul web afișează lucrările alocate, datele de contact, navigare și observații. Checklist-ul configurabil blochează finalizarea când lipsesc dovezi. Încărcarea fotografiilor și documentelor rămâne pentru sprinturile 04–06.
- Formularul public include date tehnice și informare, confirmare manuală, limitare persistentă pe sursă. Informarea publică necesită validare înainte de utilizare reală.
- Migrații 4–5 adaugă dosare, lucrări, cerințe și limite publice.
- Verificări: 18 teste API/unitare și sintaxa JS trecute. PostgreSQL 18 izolat a trecut testele de concurență, identitate și flux operațional cu acces între tehnicieni, checklist și export Excel.
- Limitări: UI nu a fost verificat vizual, Docker și PostgreSQL 16 în Compose nu au fost validate. Facturarea și închiderea după facturare sunt încă neimplementate.
- Urmează registrul tranzacțional de stocuri, furnizorii și achizițiile.

## Increment 03

- Implementate: produse și locații, registru imuabil, recepții, transferuri, rezervări, consumuri, retururi, inventariere și ajustări cu motiv. Serii unice per produs și chei de idempotency.
- Furnizori, cataloage, comenzi de achiziție și recepții parțiale. Interfață pentru operații de stoc și achiziții, import CSV de produse și export CSV/Excel de stoc.
- Migrația 6 adaugă registrul și achizițiile. Operațiile pe același produs se serializează prin blocarea rândului produsului.
- Teste PostgreSQL 18 izolat trecute pentru transferuri concurente, consum și retur, repetare, serii, recepții și protejarea registrului. 18 teste API/unitare și sintaxa JS trecute.
- Corecție suplimentară: un deadlock intermitent la confirmări concurente a fost prevenit prin serializarea tranzacțiilor de planificare. Constrângerea GiST rămâne activă.
- Evaluarea contabilă a stocului, costul efectiv al consumului și alocarea autoutilitarelor la lucrări necesită validare și implementări ulterioare.
- Urmează devizele și motorul de documente.

## Increment 04

- Oferte și devize estimative, finale și interne cu versiuni imuabile, prețuri și TVA păstrate în instantaneu, șabloane și acceptare înregistrată.
- PDF-uri cu sigla oficială, fonturi cu diacritice, numerotare configurabilă, hash de integritate și semnătură desenată opțional. Semnătura nu este calificată.
- Documente de lucru generate determinist pentru ordin, montaj, recepție, punere în funcțiune, intervenție, service și igienizare. Modelele sunt marcate DEV și necesită validare juridică înainte de utilizare.
- Migrația 7 adaugă devize, documente și contoare. Teste PDF, versiuni, acceptare și separare costuri interne trecute pe PostgreSQL 18. 20 teste API/unitare trecute.
- Preluarea materialelor din consumuri propune prețurile curente pentru verificare. Manopera și transportul vor fi integrate după sprintul 07.
- Sigla PNG din crm/app/assets/logo.png este o conversie a siglei SVG oficiale pentru PDF.
- Urmează portalul web dedicat tehnicienilor și pontajul operațional.

## Increment 05

- Portal dedicat /tehnician/ cu autentificare, lucrări proprii, calendar personal, apelare și navigare.
- Start deplasare, sosire, start lucrare, pauză, reluare și oprire, cu intervale persistente și chei de idempotency. Finalizarea închide pontajul propriu și verifică pontajele celorlalți.
- Consum de materiale, scanare prin BarcodeDetector când este disponibilă, fotografii private validate și semnături desenate. Originalele și copiile de previzualizare sunt în PostgreSQL.
- PWA cu manifest, pictograme oficiale și cache exclusiv pentru interfața statică. Datele private și API-ul necesită conexiune.
- Migrațiile 8–9 adaugă pontaj, semnături și fotografii. 20 teste API/unitare și suita PostgreSQL 18 au trecut, inclusiv izolare între tehnicieni, blocarea finalizării și verificarea fotografiilor.
- Camera, instalarea PWA și interfața pe dispozitive reale rămân de validat.
- Urmează partenerii, cerințele specifice și maparea șabloanelor.

## Increment 06

- Parteneri contractuali separați de beneficiari, contracte, tarife și cerințe pe serviciu. Cerințele partenerului sunt verificate la finalizarea lucrării.
- Încărcare și mapare administrativă versionată DOCX, XLSX și PDF. Sunt acceptate marcaje DOCX, celule XLSX, câmpuri PDF text și poziții PDF. Conținutul activ și referințele externe sunt refuzate.
- Export ZIP cu selecție explicită și reguli ale partenerului. Devizele interne și documentele de ofertă sunt excluse. Fotografiile exportate sunt copii fără metadate.
- Formularul public acceptă fotografii opționale prin token temporar, cu limitare și verificarea conținutului.
- Migrațiile 10–11 sunt verificate pe PostgreSQL 18. 23 teste API/unitare și suita de integrare au trecut. Maparea cu șabloane reale ale partenerilor și validarea aspectului lor rămân deschise.
- Urmează flota, foile de parcurs și sculele. Pontajul de teren există și necesită rapoarte și corecții administrative.

## Increment 07

- Flotă cu fișe RCA, CASCO, ITP, rovinietă, carburant, service și costuri, alocare la lucrări și verificarea suprapunerilor în PostgreSQL.
- Foi de parcurs pornite din portal sau introduse manual, închidere, aprobare și PDF arhivat cu hash. Alertele de expirare acoperă următoarele 30 de zile.
- Scule, predări, returnări și evenimente. Profiluri angajați, echipe, absențe, corecții de pontaj păstrate în istoric și export CSV/Excel cu acces separat la costuri.
- Migrația 12 și suita de integrare PostgreSQL 18 au trecut. Interfețele JS au trecut verificarea sintactică. Validarea pe dispozitive și în Docker rămâne deschisă.
- GPS și sincronizarea mobilă sunt programate pentru sprintul 10. Urmează echipamentele clienților, garanțiile, contractele și profitabilitatea.

## Increment 08

- Registru echipamente cu adresă verificată, QR protejat prin autentificare, istoricul lucrărilor și atașamente private validate.
- Garanții cu date explicite, reclamații, certificate PDF arhivate, contracte de mentenanță și planuri individuale. Generatorul creează solicitări în așteptare și evită dublarea unei solicitări deschise.
- Indicatori operaționali pe lucrare, client, serviciu, partener, echipă și lună. Costuri de materiale din registru, manoperă la tariful fixat la pornire și transport din foile aprobate. Costul manual de transport înlocuiește calculul din parcurs.
- Migrația 13 și suita PostgreSQL 18 au trecut, inclusiv QR, certificat și repetarea generatorului. Costurile istorice necunoscute rămân necalculate.
- Generatorul periodic este disponibil prin crm/maintenance_tick.py. Programarea sa în mediul țintă necesită configurare de infrastructură. Interfața și indicatorii necesită validare operațională cu date reale.
- Urmează adaptorul SAGA WEB și simulatorul DEV.

## Increment 09

- Adaptor local SAGA WEB cu XML Facturi, Clienti și Articole bazat pe structurile publicate oficial. Pregătirea documentelor folosește exclusiv referințe DEV și date fiscale introduse explicit.
- Coada deduplică pe lucrare, păstrează hash și jurnal. Simulatorul permite eșec, succes, răspuns parțial și reconciliere. Reîncercările sunt limitate.
- Migrația 14 adaugă transferuri și jurnal. Integrarea reală și importul de probă rămân blocate de accesul SAGA și validarea contabilă.
- Urmează protocolul mobil, GPS și sincronizarea offline.

## Increment 10

- Proiecte native SwiftUI și Android Kotlin cu autentificare, lucrări, pontaj offline, foi de parcurs și GPS cu acord explicit. Datele locale sunt protejate de mecanismele sistemului.
- Migrația 15 adaugă sesiuni și puncte GPS. Sincronizarea pontajului verifică cheia precedentă și respinge conflictele. GPS este dezactivat implicit.
- Testele backend PostgreSQL au trecut. Sintaxa Swift și fișierele plist au fost verificate. Xcode complet și SDK Android lipsesc, deci build-urile și testele pe dispozitive rămân deschise.
- Interfețele native pentru fotografii, semnături, checklist, materiale, scanare și documente rămân de completat. Publicarea nu a fost efectuată.

## Increment 11

- Propuneri de traseu pe baza duratelor introduse de dispecer, ferestrelor, competențelor și disponibilității echipelor. Aplicarea necesită confirmare și reverifică starea.
- Notificări interne pentru solicitări, programări, alocări, verificări și erori SAGA. Scanare periodică pentru expirări și stoc minim. Canalele externe au exclusiv simulări.
- Migrația 16 și testele PostgreSQL pentru propuneri, aplicare și notificări au trecut. Motorul este euristic, fără geocodare sau servicii externe.

## Increment 12

- MFA TOTP cu criptare, coduri de recuperare și politică administrativă configurabilă. Migrația 17.
- Exporturi autorizate PDF, Excel și CSV pentru rapoarte operaționale. Flux de înregistrare și verificare a cererilor privind datele personale, plus evaluare de retenție fără ștergere automată. Migrația 18.
- Backup AES-GCM cu manifest, verificare, restaurare izolată și selecție de tabel. Testele au verificat restaurarea completă și respingerea unei arhive alterate.
- Auditul inițial a raportat 143 de înregistrări în cinci pachete. După actualizarea lock-ului Python 3.12 a rămas CVE-2026-137940 în Pillow, fără versiune de remediere indicată. Uploadul acceptă doar JPEG și PNG și nu utilizează ImageMath. Constatarea rămâne deschisă.
- Testele locale au trecut cu Python 3.12 și PostgreSQL 18. Testarea macOS x86 a folosit cryptography 48.0.1 din cauza lipsei distribuției binare locale pentru versiunea 51.0.1 din lock. Auditul a verificat lock-ul de producție.
- Clienții nativi au primit coadă pentru materiale, checklist, fotografii și semnături, scanare și vizualizare PDF. Build-urile native și testele pe dispozitive rămân deschise.
- Acceptanța DEV nu este declarată. Lipsesc build-ul Docker, validarea PostgreSQL 16 în Compose, testele vizuale și native, importul SAGA de probă și închiderea constatărilor de securitate.
- Următoarea activitate concretă este rularea build-urilor în medii aprobate și verificarea CVE Pillow, urmată de acceptanța operațională cu date fictive.

## Increment 13

- Restaurarea verifică baza goală folosind configurația izolată. Variabilele libpq moștenite sunt eliminate din procesul de restaurare, iar numele bazei este validat strict.
- Testele acoperă restaurarea selectivă, respingerea unei configurații de conectare moștenite și retenția cu confirmare. Se păstrează ultimul backup și fișierele care nu sunt arhive.
- Restaurarea selectivă necesită verificarea manuală a indexurilor și constrângerilor. Nu s-au adăugat migrații.
- Validarea Docker, build-urile native, integrarea SAGA reală și constatarea Pillow rămân deschise.

## Programări interne

- Formular CRM pentru solicitări noi, programare directă și confirmarea solicitărilor existente.
- Alegerea echipei și a intervalului, sugestii de disponibilitate și creare de echipă din formular pentru administrator.
- Ora este interpretată în Europe/Bucharest. Intervalele ambigue la schimbarea orei sunt respinse.
- Migrația 19 permite asocierea clientului existent. Crearea și programarea directă sunt atomice.
- Testele PostgreSQL și Chrome au verificat fluxul, conflictele și calendarul pe date fictive.
