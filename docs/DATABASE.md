# Baza de date

Migrațiile sunt în crm/app/migrations.py. Versiunile aplicate sunt înscrise în schema_migrations. Versiunea 1 definește servicii, echipe, clienți, solicitări, programări și audit. Constrângerea GiST cu btree_gist împiedică suprapunerea intervalelor aceleiași echipe. Confirmarea blochează solicitarea și creează clientul și programarea în aceeași tranzacție.

Versiunea 2 definește utilizatori, roluri, sesiuni și alocări de tehnicieni. Versiunea 3 adaugă rolul manager și limite persistente pentru autentificare. SQL-ul invalid al versiunii 2 din snapshot a fost reparat înainte de validarea pe o bază nouă. Nu se modifică migrații deja aplicate. Verificați istoricul efectiv al oricărei baze existente înainte de upgrade.

Sumele monetare folosesc numeric. Datele de timp sunt timestamptz, afișate în Europe/Bucharest. Nu există unificare automată a clienților pe baza telefonului.

Versiunea 4 adaugă dosare de clienți, lucrări și cerințe de finalizare. Versiunea 5 extinde solicitările publice și limitează frecvența acestora.

Versiunea 6 adaugă registrul de stoc și achizițiile. Evenimentele și pozițiile registrului sunt imuabile prin trigger. Blocarea produsului serializează mișcările sale. Planificarea utilizează o blocare tranzacțională comună înainte de confirmare, reprogramare și tranziții.

Versiunea 7 adaugă devize, poziții, acceptări și PDF-uri cu hash. Devizele și documentele emise sunt imuabile. PDF-urile sunt păstrate privat în PostgreSQL și sunt incluse în backup-ul bazei.

Versiunile 8–9 adaugă intervale de lucru, evenimente de pontaj, semnături și fotografii private. Originalele fotografiilor sunt păstrate în baza de date, iar previzualizările nu includ metadate EXIF.

Versiunile 10–11 adaugă parteneri, reguli, șabloane și rezultate imuabile, precum și fotografii publice cu token de încărcare temporar.

## Migrația 12

Adaugă flota, fișele auto, foi de parcurs, documente aprobate, scule, profiluri și absențe. Constrângerile GiST previn suprapunerile. Corecțiile de pontaj sunt înregistrări imuabile.

## Migrația 13

Adaugă registrul de echipamente, garanții, contracte, planuri de mentenanță, fișiere și costuri directe.

## Migrația 14

Transferuri SAGA DEV cu unicitate pe lucrare și jurnal imuabil.

## Migrațiile 15–16

Sesiuni GPS, puncte, propuneri de traseu, notificări și simulări.

## Migrațiile 17–18

Adaugă MFA și cereri de confidențialitate.

## Migrația 19

Asociază opțional solicitarea cu un client existent. Confirmarea reutilizează clientul și adresa identică, dacă există.
