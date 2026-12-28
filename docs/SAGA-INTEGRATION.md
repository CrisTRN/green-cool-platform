# SAGA WEB

## Stare

Adaptorul local produce XML de lucru și utilizează exclusiv simulatorul DEV. Nu există client HTTP activ, cheie de acces sau operație fiscală reală. SAGA rămâne sursa documentelor fiscale.

Structurile Facturi, Clienti și Articole au fost comparate cu documentația oficială [SAGA WEB](https://web.sagasoft.ro/DocumentatieAPI). Compatibilitatea efectivă cu versiunea și configurarea societății necesită import de test și validarea contabilului. Exportul de documente acceptă exclusiv referințe DEV. Unitatea se introduce explicit pentru toate pozițiile. Valorile TVA și regimul fiscal trebuie verificate înaintea oricărei utilizări.

## Flux DEV

1. Creează un deviz final și deschide SAGA WEB DEV cu rolul autorizat.
2. Completează datele părților, unitatea, datele și regimul fiscal. Pregătirea salvează XML și hash, cu o singură înregistrare per lucrare.
3. Descarcă XML pentru inspecție. Simulează succesul, eșecul sau răspunsul parțial prin API. Un răspuns parțial necesită verificare manuală.
4. Reconciliază identificatorul simulatorului. Încercările sunt limitate la cinci. Istoricul este disponibil prin /api/v1/saga/transfers/{id}/events.

## Înainte de conectarea reală

Administratorul și contabilul trebuie să confirme versiunea SAGA, accesul, modelul fiscal, nomenclatoarele, unitățile, identificatorii și formatul datelor. Documentația oficială descrie autentificarea Bearer, codul fiscal în antet, rotația cheii prin X-Saga-Refresh-Token, limita de cereri și răspunsurile parțiale. Se va proiecta stocarea securizată a cheii și reconcilierea cu identificatorii reali înainte de activare. Nu se conectează direct baza contabilă. Sincronizarea încasărilor și starea fiscală reală rămân nevalidate.
