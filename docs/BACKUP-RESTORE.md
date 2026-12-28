# Backup și restaurare

Scriptul crm/ops/backup.py creează o arhivă AES-256-GCM cu dump PostgreSQL în format custom, configurații fără secrete și manifest SHA-256. Documentele și fotografiile sunt în baza de date. Cheia CRM_BACKUP_KEY conține 32 de octeți aleatori codificați URL-safe Base64 și se păstrează separat în secret manager.

## Verificare într-un mediu izolat

Configurați DB_HOST, DB_PORT, DB_NAME, DB_USER și DB_PASSWORD prin mecanismul de secrete aprobat. PG_BIN poate indica directorul binarelor PostgreSQL compatibile cu serverul. Folosiți un director privat de backup.

```bash
python crm/ops/backup.py create /cale/privata/backup-001.gcb
python crm/ops/backup.py verify /cale/privata/backup-001.gcb
```

Pentru restaurare creați separat o bază goală cu prefixul greencool_restore_ pe un socket Unix local. Configurați DB_NAME pentru acea bază și confirmați exact numele. Scriptul refuză ținte remote sau baze cu tabele existente.

```bash
python crm/ops/backup.py restore /cale/privata/backup-001.gcb --confirm-database greencool_restore_test
```

Opțiunea --table permite restaurarea selectivă într-o bază goală. PostgreSQL nu include automat indexurile, constrângerile și dependențele la această selecție. Verificați schema înainte de orice utilizare. Pentru o bază completă folosiți restaurarea integrală. Configurațiile din arhivă sunt verificate și nu suprascriu fișierele proiectului.

Restaurarea ignoră variabilele libpq moștenite cu prefixul PG și folosește configurația DB_HOST, DB_PORT, DB_NAME, DB_USER și DB_PASSWORD. Numele bazei trebuie să respecte prefixul permis și să conțină numai litere mici, cifre și underscore.

## Retenție

Comanda de mai jos listează candidații și păstrează cel mai recent backup. Ștergerea necesită confirmarea explicită a căii absolute prin --confirm-directory. Folosiți o politică de retenție aprobată și o copie independentă.

```bash
python crm/ops/backup.py prune /cale/privata --days 30
```

Restaurarea completă și selectivă, verificarea integrității, respingerea unei arhive alterate și retenția cu confirmare sunt testate pe un cluster local dispensabil. Programarea periodică, custodia cheilor și restaurarea infrastructurii necesită aprobare separată.
