# Aplicații mobile

Proiectele native se află în mobile/ios/GreenCool.xcodeproj și mobile/android. Ambele folosesc HTTPS, sesiuni păstrate în Keychain sau Android Keystore și cache local protejat. Nu păstrează parola. Pontajele offline au identificator, oră și referință la ultima acțiune cunoscută. Serverul respinge conflictele pentru verificare manuală.

GPS pornește după alegerea explicită a utilizatorului, permisiunea sistemului și deschiderea unei foi proprii. CRM_GPS_ENABLED este implicit false. Activarea necesită informare și o politică de retenție aprobate. Punctele au limită de precizie și sunt acceptate numai în intervalul sesiunii. Aplicațiile opresc colectarea la închiderea foii. Punctele nesincronizate rămân local până la sincronizare.

## Verificare

- iOS necesită Xcode complet, SDK iOS și un simulator sau dispozitiv. Deschide proiectul și selectează echipa de semnare pentru dispozitiv.
- Android necesită JDK 17, Android SDK 35 și Gradle compatibil cu Android Gradle Plugin 8.7.3. Din mobile/android rulează `gradle :app:assembleDebug`.
- Configurează un endpoint HTTPS DEV autorizat. Nu utiliza date reale.
- Verifică permisiunile refuzate, pierderea rețelei, reluarea, conflictele, ecranul blocat și consumul bateriei pe dispozitive.

Apple descrie [actualizările în fundal](https://developer.apple.com/documentation/corelocation/handling-location-updates-in-the-background). Android descrie [serviciile de localizare în prim-plan](https://developer.android.com/develop/background-work/services/fgs/service-types).

Build-urile native și comportamentul pe dispozitive sunt nevalidate. Clienții includ lucrări, pontaj, foi de parcurs, GPS, checklist, consumuri cu serii, fotografii, semnături, scanare și consultare PDF online. Acțiunile de teren sunt puse într-o coadă locală ordonată. Conflictele blochează sincronizarea până la verificare. Documentele PDF și pornirea foilor necesită conexiune. Notificările sunt interne și se actualizează la sincronizare.
