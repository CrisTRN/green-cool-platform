# Securitate

Autorizarea este aplicată în backend prin permisiuni explicite. Parolele folosesc PBKDF2-SHA256 cu salt și 600.000 de iterații. Tokenurile sunt stocate prin hash, expiră după 8 ore și se pot revoca. Autentificarea are limite persistente. Cookie-urile sunt HttpOnly și SameSite Strict. Secure este implicit activ și este dezactivat explicit doar în Compose DEV pe loopback.

## MFA

MFA TOTP este disponibil după configurarea CRM_MFA_KEY cu o cheie Fernet validă. Secretul TOTP este criptat, codurile de recuperare sunt păstrate numai prin hash și sunt de unică folosință. Codurile TOTP utilizate sunt respinse la repetare. Activarea revocă celelalte sesiuni.

Generați cheia într-un mediu autorizat cu `python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'` și păstrați-o în secret manager. Înrolați administratorii înainte de a seta CRM_REQUIRE_ADMIN_MFA=true. Activarea politicii înainte de înrolare blochează conturile administrative neînrolate. Planificați rotația și recuperarea cheii împreună cu administratorul.

## Date și localizare

Fișierele private sunt stocate în PostgreSQL și accesate prin permisiuni. Uploadurile validează tipul și dimensiunea. Cererile de acces, corectare și ștergere sunt înregistrate pentru verificare administrativă. Exportul de date necesită verificarea conținutului înainte de transmiterea către persoana vizată. Verificarea retenției raportează numere de înregistrări și nu șterge date automat. Politicile legale de retenție și procedura de ștergere necesită aprobare.

GPS este dezactivat implicit. Înainte de activare sunt necesare informarea persoanelor, politica de retenție și aprobarea aplicabilă. TLS, gestionarea secretelor, rolurile DB separate și validarea infrastructurii rămân cerințe pentru PROD.

## Audit dependențe

Lock-ul Python 3.12 din crm/requirements.txt a fost auditat cu pip-audit. Auditul inițial a raportat 143 de înregistrări de vulnerabilitate în cinci pachete. După actualizare a rămas CVE-2026-137940 în Pillow 13.0.0, fără versiune de remediere indicată de serviciul de audit la verificare. Aplicația acceptă numai JPEG și PNG și nu utilizează ImageMath. Această limitare reduce expunerea căii descrise în raport, fără a închide constatarea. Reevaluați la apariția unei versiuni corectate și înainte de acceptanță.

```bash
python -m pip_audit --no-deps --disable-pip -r crm/requirements.txt
```

Scanarea imaginilor Docker, verificarea versiunilor native și auditul extern rămân deschise.
