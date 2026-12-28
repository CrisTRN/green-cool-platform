'use strict';
const CACHE='greencool-portal-shell-v1';
const SHELL=['/tehnician/','/static/style.css','/static/technician.css','/static/technician.js',
 '/static/technician.webmanifest','/static/technician-icon-192.png','/static/technician-icon-512.png',
 '/static/branding/logo-color.svg','/static/branding/montserrat-regular.ttf','/static/branding/montserrat-bold.ttf'];
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(c=>c.addAll(SHELL)).then(()=>self.skipWaiting())));
self.addEventListener('activate',event=>event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith('greencool-portal-shell-')&&k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',event=>{
 const url=new URL(event.request.url);
 // Niciun răspuns API, fișier privat sau token nu este memorat offline.
 if(event.request.method!=='GET'||url.origin!==self.location.origin||!SHELL.includes(url.pathname))return;
 event.respondWith(fetch(event.request).catch(()=>caches.match(event.request)));
});
