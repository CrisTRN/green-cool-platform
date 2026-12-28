// Testează exclusiv o instanță DEV dispensabilă, cu Chrome și Node 22+.
import {spawn} from 'node:child_process';
import {mkdtemp, readFile, rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';

const base = new URL(process.env.CRM_TEST_URL || 'http://127.0.0.1');
if (!['127.0.0.1','localhost','[::1]'].includes(base.hostname) || base.protocol !== 'http:')
  throw Error('Este permis exclusiv HTTP pe loopback.');
const username = process.env.CRM_TEST_USER;
const password = process.env.CRM_TEST_PASSWORD;
if (!username || !password || !process.env.CHROME_BIN) throw Error('Lipsesc variabilele de test.');
const profile = await mkdtemp(join(tmpdir(), 'gc-chrome-'));
const chrome = spawn(process.env.CHROME_BIN, [
  '--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check',
  '--remote-debugging-address=127.0.0.1','--remote-debugging-port=0',
  '--user-data-dir='+profile,'about:blank'
], {stdio:'ignore'});
let socket;
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
async function until(fn, description) {
  for (let i=0;i<150;i++) {
    try {const value=await fn();if(value)return value;} catch {}
    await sleep(100);
  }
  throw Error('Timeout: '+description);
}
try {
  const port=await until(async()=>Number((await readFile(join(profile,'DevToolsActivePort'),'utf8')).split('\n')[0]),'Chrome');
  const pages=await (await fetch('http://127.0.0.1:'+port+'/json/list')).json();
  socket=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{socket.onopen=resolve;socket.onerror=reject;});
  let id=0;const pending=new Map();
  socket.onmessage=event=>{const msg=JSON.parse(event.data);if(msg.id&&pending.has(msg.id)){
    const [resolve,reject]=pending.get(msg.id);pending.delete(msg.id);
    if(msg.error)reject(Error(msg.error.message));else resolve(msg.result);
  }};
  const send=(method,params={})=>new Promise((resolve,reject)=>{
    const n=++id;pending.set(n,[resolve,reject]);socket.send(JSON.stringify({id:n,method,params}));
  });
  const evaluate=async expression=>{
    const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
    if(r.exceptionDetails)throw Error(r.exceptionDetails.text);
    return r.result.value;
  };
  await send('Page.enable');await send('Runtime.enable');
  await send('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
  await send('Page.navigate',{url:base.href});
  await until(()=>evaluate("document.readyState==='complete' && typeof openSession==='function' && !!document.querySelector('#login-form')"),'formular login');
  await evaluate(`(()=>{const f=document.querySelector('#login-form');f.elements.username.value=${JSON.stringify(username)};
    f.elements.password.value=${JSON.stringify(password)};f.requestSubmit();return true;})()`);
  await until(()=>evaluate("!document.querySelector('#workspace').hidden"),'autentificare');
  if(!await evaluate("document.querySelector('.sidebar').getBoundingClientRect().left < document.querySelector('.workspace-content').getBoundingClientRect().left"))
    throw Error('Meniul nu este în stânga.');
  await evaluate("document.querySelector('[data-tab=users]').click(); true");
  const testUser='uitest'+Date.now();
  await evaluate(`(()=>{const f=document.querySelector('#user-form');f.elements.username.value=${JSON.stringify(testUser)};
    f.elements.display_name.value='Operator test';f.elements.password.value='Fictitious-browser-password-2026';
    f.requestSubmit();return true;})()`);
  await until(()=>evaluate(`document.querySelector('#users-list').textContent.includes(${JSON.stringify(testUser)})`),'creare utilizator');
  await evaluate(`(()=>{const card=[...document.querySelectorAll('#users-list article')].find(x=>x.textContent.includes(${JSON.stringify(testUser)}));
    const f=card.querySelector('form');f.querySelector('input').value='Operator modificat';f.requestSubmit();return true;})()`);
  await until(()=>evaluate("document.querySelector('#users-list').textContent.includes('Operator modificat')"),'editare utilizator');
  await evaluate(`(()=>{const card=[...document.querySelectorAll('#users-list article')].find(x=>x.textContent.includes(' · '+${JSON.stringify(username)}));
    const f=card.querySelector('form');f.querySelector('input').value='Administrator modificat';f.requestSubmit();return true;})()`);
  await until(()=>evaluate("document.querySelector('#users-list').textContent.includes('Administrator modificat')"),'editare cont propriu');
  if(!await evaluate("fetch('/api/v1/session').then(r=>r.ok)"))throw Error('Sesiunea proprie a fost revocată.');
  // Creare și programare directă prin interfață, inclusiv echipă nouă.
  await evaluate("document.querySelector('[data-tab=dashboard]').click();document.querySelector('#new-request').click();true");
  await until(()=>evaluate("document.querySelector('#booking-dialog').open"),'formular programare');
  const teamName='Echipa UI '+testUser, clientName='Client UI '+testUser;
  await evaluate(`(()=>{document.querySelector('#booking-add-team').click();
    const f=document.querySelector('#booking-team-form');f.elements.name.value=${JSON.stringify(teamName)};f.requestSubmit();return true;})()`);
  await until(()=>evaluate(`document.querySelector('[name=team_id]').selectedOptions[0]?.textContent===${JSON.stringify(teamName)}`),'creare echipă');
  await evaluate(`(()=>{const f=document.querySelector('#internal-booking-form'),e=f.elements;
    e.name.value=${JSON.stringify(clientName)};e.phone.value='0700000000';e.city.value='Oradea';
    e.address.value='Adresă fictivă 10';e.service_code.value='SERVICE';
    e.starts_local.value=bucharestTestDay()+'T10:00';e.service_code.dispatchEvent(new Event('change'));
    function bucharestTestDay(){return bucharestLocal(new Date(Date.now()+3*86400000)).slice(0,10);}
    f.requestSubmit(document.querySelector('#booking-confirm'));return true;})()`);
  await until(()=>evaluate("!document.querySelector('#booking-dialog').open && document.querySelector('#calendar').hidden===false"),'confirmare programare');
  await until(()=>evaluate(`document.querySelector('#calendar-list').textContent.includes(${JSON.stringify(clientName)})`),'programare în calendar');
  // Solicitarea în așteptare poate fi confirmată ulterior.
  await evaluate("document.querySelector('[data-tab=requests]').click();document.querySelector('#new-request').click();true");
  await until(()=>evaluate("document.querySelector('#booking-dialog').open"),'solicitare nouă');
  const pendingName='Solicitare UI '+testUser;
  await evaluate(`(()=>{const f=document.querySelector('#internal-booking-form'),e=f.elements;
    e.name.value=${JSON.stringify(pendingName)};e.phone.value='0700000001';e.city.value='Oradea';
    e.address.value='Adresă fictivă 11';e.service_code.value='SERVICE';
    e.team_id.value='';e.starts_local.value='';f.requestSubmit(document.querySelector('#booking-pending'));return true;})()`);
  await until(()=>evaluate(`!document.querySelector('#booking-dialog').open && document.querySelector('#requests-list').textContent.includes(${JSON.stringify(pendingName)})`),'salvare solicitare');
  await evaluate(`(()=>{const card=[...document.querySelectorAll('#requests-list article')].find(x=>x.textContent.includes(${JSON.stringify(pendingName)}));
    card.querySelector('button:not(.secondary)').click();return true;})()`);
  await until(()=>evaluate("document.querySelector('#booking-dialog').open"),'programare solicitare existentă');
  await evaluate(`(()=>{const f=document.querySelector('#internal-booking-form'),e=f.elements;
    e.team_id.value=[...e.team_id.options].find(o=>o.textContent===${JSON.stringify(teamName)}).value;
    e.starts_local.value=bucharestLocal(new Date(Date.now()+3*86400000)).slice(0,10)+'T11:00';
    f.requestSubmit(document.querySelector('#booking-confirm'));return true;})()`);
  await until(()=>evaluate("!document.querySelector('#booking-dialog').open && document.querySelector('#calendar').hidden===false"),'confirmare solicitare existentă');
  await send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:false});
  if(!await evaluate("getComputedStyle(document.querySelector('.sidebar')).display==='none'"))throw Error('Meniu mobil vizibil implicit.');
  await evaluate("document.querySelector('#menu-toggle').click();true");
  if(!await evaluate("getComputedStyle(document.querySelector('.sidebar')).display!=='none'"))throw Error('Meniu mobil inaccesibil.');
  await evaluate("document.querySelector('[data-tab=dashboard]').click();true");
  if(!await evaluate("getComputedStyle(document.querySelector('.sidebar')).display==='none'"))throw Error('Meniu mobil nu s-a închis.');
  console.log('OK: utilizatori, programare directă și existentă, calendar și navigare desktop/mobil.');
} finally {
  socket?.close();chrome.kill();
  await sleep(300);await rm(profile,{recursive:true,force:true,maxRetries:5,retryDelay:200});
}
