# Decizii tehnice

- D01. Păstrăm FastAPI, PostgreSQL și UI fără build pentru compatibilitate cu bootstrap-ul existent.
- D02. Sesiunile sunt opace, revocabile, stocate prin hash în PostgreSQL. Autorizarea este explicită în backend.
- D03. Migrațiile folosesc registrul SQL existent și tranzacții. Versiunea 2 deteriorată sintactic a fost reparată înainte de validarea pe bază nouă.
- D04. Platforma este independentă de site-ul public și de infrastructura comună. Funcțiile comerciale e-commerce și SmartBill sunt excluse.
- D05. Testele PostgreSQL izolate folosesc un server temporar local. Versiunea testată se consemnează în PROGRESS.md, separat de validarea Docker.

D06. Șabloanele încărcate sunt verificate pentru conținut activ. DOCX necesită marcaje în același fragment de text, XLSX necesită celule fără formule, iar PDF permite câmpuri text sau poziții explicite. Aspectul fiecărui șablon real trebuie validat de administrator.

D07. Costurile operaționale folosesc instantanee la consum, pornirea pontajului și aprobarea parcursului. Valoarea materialelor folosește media ponderată a registrului pe produs. Când există mișcări fără cost, rezultatul rămâne incomplet. Costul manual de transport înlocuiește costul repartizat din parcurs. Nu reprezintă profit contabil net.

D08. Planificarea folosește durate introduse explicit și necesită confirmare. Nu transmite adrese către servicii externe. GPS este opțional și dezactivat implicit.
