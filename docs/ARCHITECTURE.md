# Arhitectură GREEN COOL

Site-ul public este gestionat separat. Aplicația operațională este în crm/ și folosește un monolit modular FastAPI, SQL parametrizat prin psycopg și PostgreSQL. Interfața HTML/CSS/JavaScript existentă este păstrată pentru a evita o migrare de framework fără beneficiu demonstrat. API-ul este versionat în /api/v1. Migrațiile SQL sunt tranzacționale și serializate prin advisory lock.

Browserul folosește cookie de sesiune HttpOnly, SameSite Strict și Secure implicit. Compose DEV permite HTTP exclusiv pe loopback prin configurare explicită. Modulele de domeniu folosesc tranzacții și audit în PostgreSQL. Documentele și fotografiile sunt stocate privat, iar portalul de teren include o interfață PWA. Clienții nativi sincronizează operațiunile offline cu API-ul versionat.

MFA folosește o cheie de criptare configurată separat. Exporturile verifică permisiunile pe domeniu. Backupul criptat și restaurarea sunt gestionate prin instrumentele din crm/.

Nu se modifică infrastructura comună infrastructura țintă. Configurația Compose din crm/ este separată de site. Migrațiile sunt executate la pornire în DEV, cu contul DB DEV. Separarea rolurilor DB și un job de migrare sunt necesare înainte de PROD.
