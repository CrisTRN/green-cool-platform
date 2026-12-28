'use strict';
const $=id=>document.getElementById(id);
let currentUser=null, permissions=new Set(), data={bookings:[],appointments:[],teams:[],customers:[],jobs:[]};
const roDate=new Intl.DateTimeFormat('ro-RO',{timeZone:'Europe/Bucharest',dateStyle:'medium',timeStyle:'short'});
const isoDate=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Bucharest',year:'numeric',month:'2-digit',day:'2-digit'});
const el=(tag,txt,cls)=>{const n=document.createElement(tag);if(txt!==undefined)n.textContent=txt;if(cls)n.className=cls;return n;};
function feedback(message,error=false){$('status').textContent=message;$('status').classList.toggle('error',error);}
async function api(path,method='GET',body){
  const headers={'X-GC-Dev':'1'};
  if(body){headers['Content-Type']='application/json';headers['X-GC-Dev']='1';}
  const response=await fetch('/api/v1/'+path,{method,headers,body:body?JSON.stringify(body):undefined,cache:'no-store'});
  if(!response.ok){
    const result=await response.json().catch(()=>({}));
    if(response.status===401&&currentUser&&path!=='auth/login'){signOut();$('login-error').textContent='Sesiunea a expirat. Autentifică-te din nou.';}
    const detail=typeof result.detail==='string'?result.detail:Array.isArray(result.detail)?'Verifică datele completate.':'Cererea a eșuat ('+response.status+').';
    throw Error(detail);
  }
  return response.json();
}
function signOut(){currentUser=null;permissions.clear();data={bookings:[],appointments:[],teams:[],customers:[],jobs:[]};$('workspace').hidden=true;$('login').hidden=false;$('logout').hidden=true;$('login-form').reset();$('login-error').textContent='';['requests-list','calendar-list','customers-list','teams-list','jobs-list','job-detail','users-list','overview-list','dashboard-requests'].forEach(id=>$(id).replaceChildren());}
$('login-form').addEventListener('submit',async e=>{e.preventDefault();const d=new FormData(e.target);try{await api('auth/login','POST',{username:d.get('username'),password:d.get('password'),otp:d.get('otp')||''});await openSession();e.target.reset();}catch(err){signOut();$('login-error').textContent=err.message;}});
$('logout').addEventListener('click',async()=>{try{await api('auth/logout','POST',{});signOut();}catch(err){feedback(err.message,true);}});
$('refresh').addEventListener('click',()=>refresh().catch(e=>feedback(e.message,true)));
$('calendar-date').value=isoDate.format(new Date());
$('calendar-date').addEventListener('change',renderCalendar);
$('calendar-mode').addEventListener('change',renderCalendar);
function closeMenu(){$('workspace').classList.remove('nav-open');$('menu-toggle').setAttribute('aria-expanded','false');}
function selectTab(tab){
 document.querySelectorAll('.view').forEach(v=>v.hidden=v.id!==tab.dataset.tab);
 document.querySelectorAll('nav [data-tab]').forEach(t=>t.removeAttribute('aria-current'));
 tab.setAttribute('aria-current','page');$('page-title').textContent=tab.textContent.trim();
 $('new-request').hidden=!(permissions.has('bookings.create')&&['dashboard','requests','calendar'].includes(tab.dataset.tab));
 feedback('');closeMenu();
}
for(const tab of document.querySelectorAll('nav [data-tab]'))tab.addEventListener('click',()=>selectTab(tab));
$('menu-toggle').addEventListener('click',()=>{const open=$('workspace').classList.toggle('nav-open');$('menu-toggle').setAttribute('aria-expanded',String(open));});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&$('workspace').classList.contains('nav-open')){closeMenu();$('menu-toggle').focus();}});
async function refresh(){
 const [bookings,appointments,teams,customers,jobs]=await Promise.all([['bookings','bookings.read'],['appointments','appointments.read'],['teams','teams.read'],['customers','customers.read'],['jobs',permissions.has('jobs.read')?'jobs.read':'jobs.assigned']].map(([p,permission])=>permissions.has(permission)?api(p):Promise.resolve([])));
 data={bookings,appointments,teams,customers,jobs};
 $('stat-pending').textContent=bookings.filter(b=>b.status==='pending').length;
 $('stat-confirmed').textContent=appointments.filter(a=>a.status==='confirmed').length;
 $('stat-teams').textContent=teams.filter(t=>t.active).length;
 $('stat-customers').textContent=customers.length;
 renderDashboard();renderRequests();if(permissions.has('appointments.read')||permissions.has('jobs.assigned'))renderCalendar();renderCustomers();renderTeams();renderJobs();if(permissions.has('partners.read'))await loadPartners();if(permissions.has('documents.read')||permissions.has('documents.assigned'))await loadDocuments();if(permissions.has('users.manage')) await loadUsers();if(permissions.has('stock.read')||permissions.has('stock.consume'))await loadStock();if(permissions.has('purchases.read'))await loadPurchases();if(permissions.has('fleet.read')||permissions.has('tools.read')||permissions.has('times.read'))await loadResources();if(permissions.has('equipment.read'))await loadAssets();if(permissions.has('billing.manage'))await loadSaga();await loadMfa();await loadExports();if(permissions.has('privacy.manage'))await loadPrivacy();await loadNotifications();if(permissions.has('routes.manage'))await loadRoutes();feedback('');
}
function renderDashboard(){
 const cards=[['stat-pending-card','bookings.read'],['stat-confirmed-card','appointments.read'],['stat-teams-card','teams.read'],['stat-customers-card','customers.read']];
 for(const [id,p] of cards)$(id).hidden=!permissions.has(p);
 $('dashboard-requests').parentElement.hidden=!permissions.has('bookings.read');
 const cardsRecent=[...data.bookings].slice(0,5).map(b=>{const c=el('article',undefined,'item');c.append(el('h3',b.name+' · '+b.service_name),el('p',b.city+' · '+b.preferred_date,'meta'));
  if(b.status==='pending'&&permissions.has('bookings.confirm')){const btn=el('button','Programează');btn.onclick=()=>openBooking(b).catch(err=>feedback(err.message,true));c.append(btn);}return c;});
 fill('dashboard-requests',cardsRecent,'Nu există solicitări recente.');
}
function fill(id,entries,empty){const list=$(id);list.replaceChildren(...(entries.length?entries:[el('p',empty,'muted')]));}
function renderRequests(){fill('requests-list',data.bookings.map(b=>{
 const card=el('article',undefined,'item');card.append(el('span',b.status==='pending'?'În așteptare':b.status==='confirmed'?'Confirmată':'Respinsă','pill'),el('h3',`${b.name} · ${b.service_name} × ${b.quantity}`),el('p',`${b.city}, ${b.address} · ${b.phone}`,'meta'),el('p',`Data preferată: ${b.preferred_date} · Durată estimată: ${b.quantity*b.duration_minutes} min`,'meta'));
 if(b.notes)card.append(el('p',b.notes,'meta'));
 const photosButton=el('button','Fotografii solicitare','secondary');photosButton.addEventListener('click',async()=>{try{const photos=await api('bookings/'+b.id+'/photos');const list=el('div');for(const p of photos){const a=el('a','Deschide fotografie');a.href='/api/v1/booking-photos/'+p.id;a.target='_blank';a.rel='noopener';list.append(a);}if(!photos.length)list.append(el('p','Nu există fotografii.'));photosButton.replaceWith(list);}catch(err){feedback(err.message,true);}});card.append(photosButton);
 if(b.status==='pending'&&permissions.has('bookings.confirm')){
  const btn=el('button','Programează');btn.type='button';
  btn.addEventListener('click',()=>openBooking(b).catch(err=>feedback(err.message,true)));card.append(btn);
 }
 return card;}),'Nu există solicitări. Folosește „Solicitare nouă” pentru un test.');}
function shiftDate(value,days){const d=new Date(value+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+days);return d.toISOString().slice(0,10);}
async function renderCalendar(){
 const date=$('calendar-date').value,mode=$('calendar-mode').value;
 if(!date)return;
 let from=date,to=date;
 if(mode==='week'){const weekday=(new Date(date+'T12:00:00Z').getUTCDay()+6)%7;from=shiftDate(date,-weekday);to=shiftDate(from,6);}
 if(mode==='month'){from=date.slice(0,7)+'-01';const d=new Date(from+'T12:00:00Z');d.setUTCMonth(d.getUTCMonth()+1);to=shiftDate(d.toISOString().slice(0,10),-1);}
 try{const rows=await api('calendar?start='+from+'&end='+to);
 fill('calendar-list',rows.map(a=>{const c=el('article',undefined,'item');c.append(el('span',a.team_name,'pill'),el('h3',a.service_name+' · '+a.customer_name),el('p',roDate.format(new Date(a.starts_at))+' – '+roDate.format(new Date(a.ends_at)),'meta'),el('p',a.city+', '+a.address+' · '+a.phone,'meta'));return c;}),'Nu există programări în interval.');
 }catch(err){feedback(err.message,true);}
}
function renderCustomers(){fill('customers-list',data.customers.map(c=>{const n=el('article',undefined,'item');n.append(el('h3',c.name),el('p',c.phone,'meta'));const b=el('button','Deschide dosarul');b.addEventListener('click',()=>showCustomer(c.id,n));n.append(b);return n;}),'Clienții sunt creați la confirmarea solicitării.');}
function renderTeams(){fill('teams-list',data.teams.map(t=>{const n=el('article',undefined,'item');n.append(el('h3',t.name),el('span',t.active?'Activă':'Inactivă','pill'));return n;}),'Nu ai încă echipe.');}
$('team-form').addEventListener('submit',async e=>{e.preventDefault();const btn=e.target.querySelector('button');btn.disabled=true;try{await api('teams','POST',{name:new FormData(e.target).get('name')});e.target.reset();await refresh();feedback('Echipă adăugată.');}catch(err){feedback(err.message,true);}finally{btn.disabled=false;}});

const roles={admin:'Administrator',manager:'Manager',dispatcher:'Dispecer',technician:'Tehnician',warehouse:'Gestionar',accountant:'Contabil'};
function roleInputs(selected=[]){
 const box=el('div',undefined,'role-options');
 for(const [value,name] of Object.entries(roles)){
  const label=el('label');const input=el('input');input.type='checkbox';input.name='roles';input.value=value;input.checked=selected.includes(value);input.defaultChecked=input.checked;label.append(input,document.createTextNode(name));box.append(label);
 }return box;
}
async function openSession(session){
 session=session||await api('session');currentUser=session.user_id;permissions=new Set(session.permissions);
 if(permissions.has('jobs.assigned')&&!permissions.has('jobs.read')){location.assign('/tehnician/');return;}
 $('login').hidden=true;$('workspace').hidden=false;$('logout').hidden=false;
 $('users-tab').hidden=!permissions.has('users.manage');
 $('team-form').hidden=!permissions.has('teams.manage');
 for(const [tab,permission] of [['requests','bookings.read'],['calendar','appointments.read'],['customers','customers.read'],['teams','teams.read']]){
  document.querySelector('[data-tab="'+tab+'"]').hidden=!(permissions.has(permission)||(tab==='calendar'&&permissions.has('jobs.assigned')));
 }
 $('privacy-tab').hidden=!permissions.has('privacy.manage');
 $('routes-tab').hidden=!permissions.has('routes.manage');
 $('saga-tab').hidden=!permissions.has('billing.manage');
 $('assets-tab').hidden=!permissions.has('equipment.read');$('profit-tab').hidden=!permissions.has('profit.read');
 $('resources-tab').hidden=!(permissions.has('fleet.read')||permissions.has('tools.read')||permissions.has('times.read'));
 $('partners-tab').hidden=!permissions.has('partners.read');
 $('documents-tab').hidden=!(permissions.has('documents.read')||permissions.has('documents.assigned'));
 $('quote-area').hidden=!permissions.has('quotes.manage');
 $('prefix-area').hidden=!permissions.has('documents.configure');
 $('stock-tab').hidden=!(permissions.has('stock.read')||permissions.has('stock.consume'));
 $('purchases-tab').hidden=!permissions.has('purchases.read');
 $('jobs-tab').hidden=!(permissions.has('jobs.read')||permissions.has('jobs.assigned'));
 $('overview-tab').hidden=!permissions.has('jobs.read');
 $('rules-tab').hidden=!permissions.has('requirements.manage');
 $('customer-form').hidden=!permissions.has('customers.manage');
 $('customer-export').hidden=!permissions.has('customers.export');
 for(const group of document.querySelectorAll('.nav-group'))group.hidden=![...group.querySelectorAll('[data-tab]')].some(t=>!t.hidden);
 const first=[...document.querySelectorAll('nav [data-tab]')].find(t=>!t.hidden);
 if(first)first.click();
 if(permissions.has('requirements.manage')) await loadRuleServices();
 await refresh();
 const equipment=new URLSearchParams(location.search).get('equipment');if(equipment&&permissions.has('equipment.read')){document.querySelector('[data-tab=assets]').click();await showEquipment(equipment);}
}
$('role-options').replaceChildren(roleInputs(['dispatcher']));
async function loadUsers(){
 const users=await api('users');const cards=users.map(u=>{
  const card=el('article',undefined,'item');card.append(el('h3',u.display_name+' · '+u.username));
  const form=el('form');const label=el('label','Nume afișat');const name=el('input');name.value=u.display_name;name.required=true;label.append(name);
  const activeLabel=el('label','Activ');const active=el('input');active.type='checkbox';active.checked=u.active;activeLabel.append(active);
  const opts=roleInputs(u.roles);const save=el('button','Salvează');form.append(label,activeLabel,opts,save);
  form.addEventListener('submit',async e=>{e.preventDefault();try{await api('users/'+u.id,'PUT',{display_name:name.value,active:active.checked,roles:[...opts.querySelectorAll('input:checked')].map(i=>i.value)});if(u.id===currentUser){await openSession();if(permissions.has('users.manage'))document.querySelector('[data-tab=users]').click();}else await loadUsers();feedback('Utilizator actualizat.');}catch(err){feedback(err.message,true);}});
  const reset=el('form');const passLabel=el('label','Parolă nouă');const pass=el('input');pass.type='password';pass.minLength=16;pass.required=true;pass.autocomplete='new-password';passLabel.append(pass);reset.append(passLabel,el('button','Resetează parola'));
  reset.addEventListener('submit',async e=>{e.preventDefault();try{await api('users/'+u.id+'/reset-password','POST',{password:pass.value});pass.value='';if(u.id===currentUser){signOut();$('login-error').textContent='Parola a fost resetată. Conectează-te din nou.';}else feedback('Parola a fost resetată. Sesiunile au fost revocate.');}catch(err){feedback(err.message,true);}});
  card.append(form,reset);return card;
 });fill('users-list',cards,'Nu există utilizatori.');
}
$('user-form').addEventListener('submit',async e=>{e.preventDefault();const d=new FormData(e.target);if(!d.getAll('roles').length){feedback('Selectează cel puțin un rol.',true);return;}try{await api('users','POST',{username:d.get('username'),display_name:d.get('display_name'),password:d.get('password'),roles:d.getAll('roles')});e.target.reset();await loadUsers();feedback('Utilizator creat.');}catch(err){feedback(err.message,true);}});
$('password-form').addEventListener('submit',async e=>{e.preventDefault();const d=new FormData(e.target);try{await api('auth/password','POST',{current_password:d.get('current_password'),password:d.get('password')});e.target.reset();signOut();}catch(err){feedback(err.message,true);}});
api('session').then(openSession).catch(()=>{});

$('customer-search').addEventListener('submit',async e=>{e.preventDefault();try{data.customers=await api('customer-records?q='+encodeURIComponent(new FormData(e.target).get('q')));renderCustomers();}catch(err){feedback(err.message,true);}});
$('customer-form').addEventListener('submit',async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));d.email=d.email||null;try{const duplicates=await api('customer-records/duplicates?phone='+encodeURIComponent(d.phone));if(duplicates.length&&!confirm('Există clienți cu același telefon. Creezi o fișă separată?'))return;await api('customer-records','POST',d);e.target.reset();await refresh();feedback('Client adăugat.');}catch(err){feedback(err.message,true);}});
async function showCustomer(id,card){
 try{
  const c=await api('customer-records/'+id);const detail=el('div');
  detail.append(el('p','Adrese: '+c.addresses.map(a=>a.label+' · '+a.city+', '+a.address).join(' | ')),el('p','Contacte: '+c.contacts.map(a=>a.name+' · '+a.phone).join(' | ')),el('p','Lucrări: '+c.jobs.length));
  if(permissions.has('customers.manage')){
   const edit=el('form');const fields={name:c.name,phone:c.phone,email:c.email||'',internal_notes:c.internal_notes||''};
   const inputs={};for(const [key,value] of Object.entries(fields)){const l=el('label',({name:'Nume',phone:'Telefon',email:'Email',internal_notes:'Note interne'})[key]);const i=el('input');i.value=value;l.append(i);edit.append(l);inputs[key]=i;}
   const kind=el('select');for(const v of ['unknown','person','company'])kind.append(new Option(({unknown:'Nespecificat',person:'Persoană fizică',company:'Persoană juridică'})[v],v));kind.value=c.kind;edit.append(kind,el('button','Salvează fișa'));
   edit.addEventListener('submit',async e=>{e.preventDefault();const body=Object.fromEntries(Object.entries(inputs).map(([k,v])=>[k,v.value]));body.email=body.email||null;body.kind=kind.value;try{await api('customer-records/'+id,'PUT',body);await refresh();feedback('Fișă actualizată.');}catch(err){feedback(err.message,true);}});
   detail.append(edit);
   for(const [suffix,fields] of [['addresses',['label','city','address']],['contacts',['name','phone','email']]]){
    const f=el('form');const inputs={};for(const key of fields){const l=el('label',({label:'Etichetă',city:'Localitate',address:'Adresă',name:'Nume',phone:'Telefon',email:'Email'})[key]);const i=el('input');i.required=key!=='email';l.append(i);f.append(l);inputs[key]=i;}
    f.append(el('button',suffix==='addresses'?'Adaugă adresă':'Adaugă contact'));f.addEventListener('submit',async e=>{e.preventDefault();const body=Object.fromEntries(Object.entries(inputs).map(([k,v])=>[k,v.value]));if('email' in body&&!body.email)body.email=null;try{await api('customer-records/'+id+'/'+suffix,'POST',body);detail.remove();await showCustomer(id,card);}catch(err){feedback(err.message,true);}});detail.append(f);
   }
  }
  card.querySelectorAll('.customer-detail').forEach(n=>n.remove());detail.className='customer-detail';card.append(detail);
 }catch(err){feedback(err.message,true);}
}
const statusNames={confirmed:'Confirmată',assigned:'Alocată',in_progress:'În execuție',technical_complete:'Finalizată tehnic',admin_verified:'Verificată administrativ',billed:'Facturată',closed:'Închisă',cancelled:'Anulată'};
function renderJobs(){
 fill('jobs-list',data.jobs.map(j=>{const card=el('article',undefined,'item');card.append(el('span',statusNames[j.status]||j.status,'pill'),el('h3',j.service_name+' · '+j.customer_name),el('p',roDate.format(new Date(j.starts_at))+' · '+j.team_name,'meta'));const b=el('button','Deschide lucrarea');b.addEventListener('click',()=>showJob(j.id));card.append(b);return card;}),'Nu există lucrări alocate.');
}
async function showJob(id){
 try{
  const j=await api('jobs/'+id);const box=$('job-detail');box.replaceChildren(el('h2',j.service_name+' · '+j.customer_name),el('p',statusNames[j.status]+' · '+j.city+', '+j.address),el('a','Sună clientul'));
  box.querySelector('a').href='tel:'+j.phone;
  const nav=el('a','Navigare');nav.href='https://maps.google.com/?q='+encodeURIComponent(j.city+', '+j.address);nav.target='_blank';nav.rel='noopener noreferrer';box.append(nav);
  const transition=async status=>{try{await api('jobs/'+id+'/transition','POST',{status});await refresh();await showJob(id);feedback('Stare actualizată.');}catch(err){feedback(err.message,true);}};
  const targets=[];
  if(j.status==='in_progress'&&permissions.has('jobs.execute'))targets.push(['Finalizează tehnic','technical_complete']);
  if(j.status==='technical_complete'&&permissions.has('jobs.verify'))targets.push(['Verifică administrativ','admin_verified']);
  if(['confirmed','assigned'].includes(j.status)&&permissions.has('jobs.manage'))targets.push(['Anulează','cancelled']);
  for(const [label,status] of targets){const b=el('button',label);b.addEventListener('click',()=>transition(status));box.append(b);}
  if(['confirmed','assigned'].includes(j.status)&&permissions.has('jobs.manage')){
   const techs=await api('technicians');const f=el('form');const select=el('select');select.multiple=true;select.required=true;for(const t of techs)select.append(new Option(t.display_name,t.id));const l=el('label','Tehnicieni');l.append(select);f.append(l,el('button','Alocă tehnicieni'));f.addEventListener('submit',async e=>{e.preventDefault();try{await api('jobs/'+id+'/assignees','PUT',{users:[...select.selectedOptions].map(o=>o.value)});await refresh();await showJob(id);}catch(err){feedback(err.message,true);}});box.append(f);
   const res=el('form');const team=el('select');team.required=true;for(const t of data.teams)team.append(new Option(t.name,t.id));const tl=el('label','Echipă');tl.append(team);const dt=el('input');dt.type='datetime-local';dt.required=true;const dl=el('label','Data și ora dispozitivului');dl.append(dt);res.append(tl,dl,el('button','Reprogramează'));res.addEventListener('submit',async e=>{e.preventDefault();try{await api('jobs/'+id+'/reschedule','POST',{team_id:team.value,starts_at:new Date(dt.value).toISOString()});await refresh();await showJob(id);}catch(err){feedback(err.message,true);}});box.append(res);
  }
  if(j.status==='in_progress'&&permissions.has('jobs.execute')){
   const f=el('form');const l=el('label','Observații tehnice');const note=el('textarea');note.maxLength=4000;note.value=j.technical_notes;l.append(note);f.append(l,el('button','Salvează observațiile'));f.addEventListener('submit',async e=>{e.preventDefault();try{await api('jobs/'+id+'/notes','PUT',{notes:note.value});feedback('Observații salvate.');}catch(err){feedback(err.message,true);}});box.append(f);
  }
  await partnerJobTools(box,id);
  for(const r of j.requirements){const done=j.evidence.some(e=>e.code===r.code&&e.kind===r.kind);const line=el('p',r.kind+' · '+r.code+(done?' ✓':''));box.append(line);if(!done&&r.kind==='checklist'&&j.status==='in_progress'&&permissions.has('jobs.execute')){const b=el('button','Confirmă '+r.code);b.addEventListener('click',async()=>{try{await api('jobs/'+id+'/checklist','POST',{code:r.code});await showJob(id);}catch(err){feedback(err.message,true);}});box.append(b);}}
 }catch(err){feedback(err.message,true);}
}
$('overview-form').elements.start.value=isoDate.format(new Date());$('overview-form').elements.end.value=isoDate.format(new Date());
$('overview-form').addEventListener('submit',async e=>{e.preventDefault();try{const d=new FormData(e.target);const stats=await api('dashboard?start='+d.get('start')+'&end='+d.get('end'));const labels={pending:'Solicitări noi',confirmed:'Confirmate',in_progress:'În execuție',technical_complete:'Finalizate tehnic',unbilled:'Verificate nefacturate',overdue:'Întârziate'};$('overview-list').replaceChildren(...Object.entries(stats).map(([k,v])=>{const c=el('article');c.append(el('span',labels[k]),el('strong',v));return c;}));}catch(err){feedback(err.message,true);}});
let rules=[];
async function loadRuleServices(){const services=await api('public/services');$('rule-service').replaceChildren(...services.map(s=>new Option(s.name,s.code)));if(services.length)await loadRules();}
async function loadRules(){rules=await api('services/'+$('rule-service').value+'/requirements');renderRules();}
function renderRules(){$('rule-list').replaceChildren(...rules.map((r,i)=>{const n=el('p',r.kind+' · '+r.code+' ');const b=el('button','Elimină');b.addEventListener('click',()=>{rules.splice(i,1);renderRules();});n.append(b);return n;}));}
$('rule-service').addEventListener('change',()=>loadRules().catch(e=>feedback(e.message,true)));
$('rule-form').addEventListener('submit',e=>{e.preventDefault();const r=Object.fromEntries(new FormData(e.target));if(!rules.some(x=>x.code===r.code&&x.kind===r.kind))rules.push(r);renderRules();e.target.reset();});
$('save-rules').addEventListener('click',async()=>{try{await api('services/'+$('rule-service').value+'/requirements','PUT',rules);feedback('Cerințe salvate.');}catch(err){feedback(err.message,true);}});
let stockProducts=[],stockLocations=[],orderSuppliers=[];
const movementNames={receive:'Recepție',transfer:'Transfer',reserve:'Rezervare',release:'Eliberare rezervare',consume:'Consum',return:'Retur',adjust_in:'Ajustare plus',adjust_out:'Ajustare minus',count:'Inventariere',supplier_return:'Retur furnizor'};
function options(select,values,placeholder){select.replaceChildren(...(placeholder?[new Option(placeholder,'')]:[]),...values.map(([label,value])=>new Option(label,value)));}
async function loadStock(){
 const manage=permissions.has('stock.manage'),read=permissions.has('stock.read');
 const [products,locations]=await Promise.all([api('stock/products'),api('stock/locations')]);stockProducts=products;stockLocations=locations;
 $('product-form').hidden=!manage;$('location-form').hidden=!manage;$('stock-reports').hidden=!read;$('stock-balances').hidden=!read;$('stock-history').hidden=!read;
 $('movement-form').hidden=!(manage||permissions.has('stock.consume'));
 const f=$('movement-form').elements;
 options(f.kind,Object.entries(movementNames).filter(([k])=>manage||['consume','return'].includes(k)).map(([k,v])=>[v,k]));
 options(f.product_id,products.map(p=>[p.sku+' · '+p.name,p.id]));
 options(f.location,locations.map(l=>[l.code+' · '+l.name,l.code]));
 options(f.destination,locations.map(l=>[l.code+' · '+l.name,l.code]),'Fără destinație');
 const choices=manage?await api('stock/jobs'):data.jobs;
 options(f.job_id,choices.map(j=>[j.service_name+' · '+(j.customer_name||j.id),j.id]),'Fără lucrare');
 if(read){
  const [balances,history]=await Promise.all([api('stock/balances'),api('stock/history')]);
  fill('stock-balances',balances.map(b=>{const c=el('article',undefined,'item');c.append(el('h3',b.sku+' · '+b.name+' · '+b.location),el('p',`Fizic ${b.physical} · Rezervat ${b.reserved} · Disponibil ${b.available} ${b.unit}`+(b.critical?' · Stoc critic':'')));return c;}),'Nu există mișcări de stoc.');
  fill('stock-history',history.map(h=>{const c=el('article',undefined,'item');c.append(el('h3',movementNames[h.kind]+' · '+h.sku+' · '+h.location),el('p',h.physical+' fizic / '+h.reserved+' rezervat · '+roDate.format(new Date(h.created_at)),'meta'));return c;}),'Nu există istoric.');
 }
}
$('product-form').addEventListener('submit',async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));d.barcode=d.barcode||null;d.sale_price=d.sale_price||null;d.vat=d.vat||null;d.serialized=e.target.elements.serialized.checked;try{await api('stock/products','POST',d);e.target.reset();await loadStock();feedback('Produs adăugat.');}catch(err){feedback(err.message,true);}});
$('location-form').addEventListener('submit',async e=>{e.preventDefault();try{await api('stock/locations','POST',Object.fromEntries(new FormData(e.target)));e.target.reset();await loadStock();feedback('Locație adăugată.');}catch(err){feedback(err.message,true);}});
let movementKey=null;
$('movement-form').addEventListener('input',()=>{movementKey=null;});
$('movement-form').addEventListener('submit',async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));for(const k of ['destination','job_id','serial','unit_cost','purchase_line_id'])d[k]=d[k]||null;if(d.kind!=='transfer')d.destination=null;if(!['reserve','release','consume','return'].includes(d.kind))d.job_id=null;if(d.kind!=='receive'){d.unit_cost=null;if(d.kind!=='supplier_return')d.purchase_line_id=null;}movementKey=movementKey||crypto.randomUUID();d.request_key=movementKey;try{await api('stock/movements','POST',d);movementKey=null;await loadStock();feedback('Mișcare înregistrată.');}catch(err){feedback(err.message,true);}});
async function loadPurchases(){
 const [suppliers,orders]=await Promise.all([api('purchases/suppliers'),api('purchases/orders')]);orderSuppliers=suppliers;
 const manage=permissions.has('purchases.manage');$('supplier-form').hidden=!manage;$('order-form').hidden=!manage;
 options($('order-form').elements.supplier_id,suppliers.map(s=>[s.name,s.id]));
 fill('orders-list',orders.map(o=>{const c=el('article',undefined,'item');c.append(el('h3',o.reference+' · '+o.supplier_name),el('p',o.status));for(const l of o.lines)c.append(el('p',l.sku+' · '+l.received+'/'+l.quantity+' · Linie '+l.id,'meta'));return c;}),'Nu există comenzi.');
 if(!$('order-lines').children.length)addOrderLine();
}
function addOrderLine(){const c=el('div',undefined,'form-grid');c.className='form-grid order-line';const pl=el('label','Produs');const p=el('select');p.name='product_id';p.required=true;options(p,stockProducts.map(x=>[x.sku+' · '+x.name,x.id]));pl.append(p);const ql=el('label','Cantitate');const q=el('input');q.name='quantity';q.type='number';q.min='0.001';q.step='0.001';q.required=true;ql.append(q);const cl=el('label','Cost unitar');const cost=el('input');cost.name='unit_cost';cost.type='number';cost.min='0';cost.step='0.01';cl.append(cost);const del=el('button','Elimină','secondary');del.type='button';del.addEventListener('click',()=>c.remove());c.append(pl,ql,cl,del);$('order-lines').append(c);}
$('add-order-line').addEventListener('click',addOrderLine);
$('supplier-form').addEventListener('submit',async e=>{e.preventDefault();try{await api('purchases/suppliers','POST',Object.fromEntries(new FormData(e.target)));e.target.reset();await loadPurchases();feedback('Furnizor adăugat.');}catch(err){feedback(err.message,true);}});
$('order-form').addEventListener('submit',async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));d.expected_date=d.expected_date||null;d.lines=[...$('order-lines').children].map(c=>Object.fromEntries([...c.querySelectorAll('input,select')].map(i=>[i.name,i.value])));d.lines.forEach(l=>l.unit_cost=l.unit_cost||null);try{await api('purchases/orders','POST',d);e.target.reset();$('order-lines').replaceChildren();await loadPurchases();feedback('Comandă creată.');}catch(err){feedback(err.message,true);}});
const themeButton=$('theme');
function setTheme(dark){document.documentElement.dataset.theme=dark?'dark':'light';themeButton.textContent=dark?'Mod luminos':'Mod întunecat';}
setTheme(localStorage.getItem('gc-theme')?localStorage.getItem('gc-theme')==='dark':matchMedia('(prefers-color-scheme: dark)').matches);
themeButton.addEventListener('click',()=>{const dark=document.documentElement.dataset.theme!=='dark';setTheme(dark);localStorage.setItem('gc-theme',dark?'dark':'light');});
let quoteRows=[],templates=[],selectedQuote=null;
const documentTitles={offer:'Ofertă',estimate:'Deviz estimativ',final:'Deviz final',internal:'Deviz intern',work_order:'Ordin de lucru',installation:'Montaj',reception:'Recepție',commissioning:'Punere în funcțiune',intervention:'Intervenție',service:'Service',cleaning:'Igienizare'};
async function loadDocuments(){
 const jobs=data.jobs.map(j=>[j.service_name+' · '+j.customer_name,j.id]);
 for(const f of [$('document-form'),$('quote-form')]){const select=f.elements.job_id;const old=select.value;options(select,jobs);if(jobs.some(j=>j[1]===old))select.value=old;}
 const docs=await api('documents');fill('documents-list',docs.map(d=>{const c=el('article',undefined,'item');c.append(el('h3',documentTitles[d.kind]+' · '+d.number),el('p',d.signed?'Cu semnătură desenată':'Fără semnătură','meta'));const a=el('a','Deschide PDF');a.href='/api/v1/documents/'+d.id+'/pdf';a.target='_blank';a.rel='noopener';c.append(a);return c;}),'Nu există documente.');
 if(permissions.has('quotes.manage')){
  if(!$('quote-lines').children.length)addQuoteLine();
  const internal=$('quote-form').elements.kind.querySelector('[value=internal]');internal.hidden=!permissions.has('quotes.internal');internal.disabled=internal.hidden;
  const [quotes,t]=await Promise.all([api('quotes'),api('quote-templates')]);quoteRows=quotes;templates=t;
  options($('template-select'),t.map(x=>[x.name,x.id]),'Alege șablon');
  fill('quotes-list',quotes.map(q=>{const c=el('article',undefined,'item');c.append(el('h3',documentTitles[q.kind]+' · '+q.number+' · V'+q.version),el('p',q.accepted?'Acceptat':'În așteptare','meta'));
   const revise=el('button','Versiune nouă','secondary');revise.addEventListener('click',async()=>{try{const row=await api('quotes/'+q.id);const s=row.snapshot;const f=$('quote-form').elements;f.job_id.value=q.job_id;f.kind.value=q.kind;f.previous_id.value=q.id;f.notes.value=s.notes||'';f.valid_until.value=q.valid_until||'';setQuoteLines(s.lines);feedback('Versiune pregătită pentru editare.');}catch(err){feedback(err.message,true);}});c.append(revise);
   if(q.kind!=='internal'&&!q.accepted){const a=el('button','Înregistrează acceptarea');a.addEventListener('click',()=>{selectedQuote=q.id;clearSignature();$('accept-area').hidden=false;});c.append(a);}return c;}),'Nu există devize.');
   const prev=$('quote-form').elements.previous_id;const old=prev.value;options(prev,quotes.map(q=>[q.number+' · V'+q.version,q.id]),'Deviz nou');if([...prev.options].some(o=>o.value===old))prev.value=old;
 }
 if(permissions.has('documents.configure')){
  const settings=await api('document-settings');$('prefix-list').replaceChildren(...settings.map(s=>{const f=el('form',undefined,'inline');const l=el('label',documentTitles[s.kind]);const i=el('input');i.value=s.prefix;i.required=true;l.append(i);f.append(l,el('button','Salvează'));f.addEventListener('submit',async e=>{e.preventDefault();try{await api('document-settings/'+s.kind,'PUT',{prefix:i.value});feedback('Prefix actualizat.');}catch(err){feedback(err.message,true);}});return f;}));
 }
}
function addQuoteLine(row={}){
 const c=el('div',undefined,'quote-line form-grid');const fields={description:'Descriere',quantity:'Cantitate',unit_price:'Preț unitar RON',vat:'TVA %',discount:'Discount %'};
 if(permissions.has('quotes.internal')&&$('quote-form').elements.kind.value==='internal')fields.unit_cost='Cost intern RON';
 for(const [key,label] of Object.entries(fields)){const l=el('label',label);const i=el('input');i.name=key;i.value=row[key]??(key==='discount'?'0':'');i.required=key!=='unit_cost';if(key!=='description'){i.type='number';i.min=key==='quantity'?'0.001':'0';i.step=key==='quantity'?'0.001':'0.01';if(['vat','discount'].includes(key))i.max='100';}l.append(i);c.append(l);}
 const del=el('button','Elimină','secondary');del.type='button';del.addEventListener('click',()=>c.remove());c.append(del);$('quote-lines').append(c);
}
function setQuoteLines(rows){$('quote-lines').replaceChildren();for(const r of rows)addQuoteLine(r);}
function readQuoteLines(){const kind=$('quote-form').elements.kind.value;return [...$('quote-lines').children].map(c=>{const r=Object.fromEntries([...c.querySelectorAll('input')].map(i=>[i.name,i.value]));if(!r.unit_cost||kind!=='internal')delete r.unit_cost;return r;});}
$('add-quote-line').addEventListener('click',()=>addQuoteLine());
$('quote-form').elements.kind.addEventListener('change',()=>{const rows=readQuoteLines();setQuoteLines(rows.length?rows:[{}]);});
$('quote-form').addEventListener('submit',async e=>{e.preventDefault();const f=e.target.elements;const body={job_id:f.job_id.value,kind:f.kind.value,previous_id:f.previous_id.value||null,valid_until:f.valid_until.value||null,notes:f.notes.value,lines:readQuoteLines()};try{await api('quotes','POST',body);setQuoteLines([]);f.previous_id.value='';await loadDocuments();feedback('Deviz salvat. PDF disponibil în arhivă.');}catch(err){feedback(err.message,true);}});
$('document-form').addEventListener('submit',async e=>{e.preventDefault();try{await api('documents','POST',Object.fromEntries(new FormData(e.target)));await loadDocuments();feedback('Document generat.');}catch(err){feedback(err.message,true);}});
$('material-suggestions').addEventListener('click',async()=>{try{const job=$('quote-form').elements.job_id.value;if(!job)throw Error('Alege lucrarea.');const rows=await api('quotes-materials/'+job);setQuoteLines(rows.map(r=>({description:r.name,quantity:r.quantity,unit_price:r.sale_price,vat:r.vat,discount:0})));feedback('Verifică prețurile și TVA înainte de salvare.');}catch(err){feedback(err.message,true);}});
$('use-template').addEventListener('click',()=>{const t=templates.find(x=>x.id===$('template-select').value);if(t){$('quote-form').elements.kind.value=t.kind;setQuoteLines(t.lines);}});
$('save-template').addEventListener('click',async()=>{try{await api('quote-templates','POST',{name:$('template-name').value,kind:$('quote-form').elements.kind.value,lines:readQuoteLines()});await loadDocuments();feedback('Șablon salvat.');}catch(err){feedback(err.message,true);}});
const canvas=$('signature'),ctx=canvas.getContext('2d');let strokes=[],drawing=false;
function clearSignature(){strokes=[];drawing=false;ctx.clearRect(0,0,canvas.width,canvas.height);}
function point(e){const r=canvas.getBoundingClientRect();return [Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))];}
canvas.addEventListener('pointerdown',e=>{if(strokes.length>=10)return;canvas.setPointerCapture(e.pointerId);drawing=true;const p=point(e);strokes.push([p]);ctx.beginPath();ctx.moveTo(p[0]*canvas.width,p[1]*canvas.height);});
canvas.addEventListener('pointermove',e=>{if(!drawing)return;const s=strokes[strokes.length-1];if(s.length>=150)return;const p=point(e);s.push(p);ctx.lineTo(p[0]*canvas.width,p[1]*canvas.height);ctx.stroke();});
for(const event of ['pointerup','pointercancel'])canvas.addEventListener(event,()=>{drawing=false;if(strokes.length&&strokes[strokes.length-1].length<2)strokes.pop();});
$('clear-signature').addEventListener('click',clearSignature);
$('accept-quote').addEventListener('click',async()=>{if(!selectedQuote||!confirm('Confirmi înregistrarea acceptării clientului?'))return;try{await api('quotes/'+selectedQuote+'/accept','POST',{signature:strokes.length?strokes:null});$('accept-area').hidden=true;selectedQuote=null;await loadDocuments();feedback('Acceptare înregistrată.');}catch(err){feedback(err.message,true);}});
let partnerRows=[],partnerRules=[],partnerDetail=null,partnerServices=[];
const sources=[['Lucrare','job_id'],['Beneficiar','customer'],['Adresă','address'],['Serviciu','service'],['Echipă','team'],['Programare','scheduled'],['Observații','notes'],['Partener','partner'],['Referință comandă','order_reference']];
async function loadPartners(){
 partnerRows=await api('partners');const select=$('partner-select'),old=select.value;
 options(select,partnerRows.map(p=>[p.name,p.id]),'Alege partenerul');if(partnerRows.some(p=>p.id===old))select.value=old;
 $('partner-form').hidden=!permissions.has('partners.manage');$('partner-admin').hidden=!permissions.has('partners.manage');
 $('template-upload').hidden=!permissions.has('partners.templates');$('mapping-form').hidden=!permissions.has('partners.templates');
 $('partner-job-form').hidden=!permissions.has('jobs.manage');
 options($('partner-job-form').elements.job,data.jobs.map(j=>[j.service_name+' · '+j.customer_name,j.id]));
 if(!partnerServices.length)partnerServices=await api('public/services');
 for(const s of [$('rate-form').elements.service_code,$('partner-rule-form').elements.service]){const v=s.value;options(s,partnerServices.map(x=>[x.name,x.code]));if(partnerServices.some(x=>x.code===v))s.value=v;}
 await showPartner();
}
async function showPartner(){
 const id=$('partner-select').value;if(!id){partnerDetail=null;$('partner-detail').replaceChildren();return;}
 partnerDetail=await api('partners/'+id);
 $('partner-detail').replaceChildren(el('h3',partnerDetail.name),el('p',partnerDetail.contact||''),
 el('p',partnerDetail.technical_terms||''),el('p','Contracte: '+partnerDetail.contracts.map(c=>c.reference).join(', ')),
 el('p','Șabloane: '+partnerDetail.templates.map(t=>t.name+' V'+t.version).join(', ')));
 $('export-kinds-form').elements.kinds.value=partnerDetail.export_kinds.join(',');
 await loadPartnerRules();
 if(permissions.has('partners.templates')){const files=await api('partners/'+id+'/template-files');options($('mapping-form').elements.file_id,files.map(f=>[f.format+' · '+f.id,f.id]));options($('mapping-form').elements.previous_id,partnerDetail.templates.map(t=>[t.name+' V'+t.version,t.id]),'Șablon nou');}
}
async function loadPartnerRules(){
 const service=$('partner-rule-form').elements.service.value;
 partnerRules=(partnerDetail?.requirements||[]).filter(r=>r.service_code===service).map(r=>({kind:r.kind,code:r.code}));renderPartnerRules();
}
function renderPartnerRules(){$('partner-rules').replaceChildren(...partnerRules.map((r,i)=>{const p=el('p',r.kind+' · '+r.code+' ');const b=el('button','Elimină','secondary');b.addEventListener('click',()=>{partnerRules.splice(i,1);renderPartnerRules();});p.append(b);return p;}));}
$('partner-select').addEventListener('change',()=>showPartner().catch(e=>feedback(e.message,true)));
$('partner-rule-form').elements.service.addEventListener('change',loadPartnerRules);
$('partner-form').addEventListener('submit',async e=>{e.preventDefault();try{const p=await api('partners','POST',Object.fromEntries(new FormData(e.target)));e.target.reset();await loadPartners();$('partner-select').value=p.id;await showPartner();feedback('Partener salvat.');}catch(err){feedback(err.message,true);}});
$('partner-job-form').addEventListener('submit',async e=>{e.preventDefault();try{const f=e.target.elements;await api('jobs/'+f.job.value+'/partner','PUT',{partner_id:$('partner-select').value,order_reference:f.reference.value});feedback('Partener asociat lucrării.');}catch(err){feedback(err.message,true);}});
$('contract-form').addEventListener('submit',async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));d.starts_on=d.starts_on||null;d.ends_on=d.ends_on||null;try{await api('partners/'+$('partner-select').value+'/contracts','POST',d);e.target.reset();await showPartner();feedback('Contract adăugat.');}catch(err){feedback(err.message,true);}});
$('rate-form').addEventListener('submit',async e=>{e.preventDefault();try{await api('partners/'+$('partner-select').value+'/rates','PUT',Object.fromEntries(new FormData(e.target)));feedback('Tarif salvat.');}catch(err){feedback(err.message,true);}});
$('partner-rule-form').addEventListener('submit',e=>{e.preventDefault();const f=e.target.elements;partnerRules.push({kind:f.kind.value,code:f.code.value});f.code.value='';renderPartnerRules();});
$('save-partner-rules').addEventListener('click',async()=>{try{await api('partners/'+$('partner-select').value+'/requirements/'+$('partner-rule-form').elements.service.value,'PUT',partnerRules);await showPartner();feedback('Cerințe salvate.');}catch(err){feedback(err.message,true);}});
$('export-kinds-form').addEventListener('submit',async e=>{e.preventDefault();try{await api('partners/'+$('partner-select').value+'/export-kinds','PUT',{kinds:e.target.elements.kinds.value.split(',').map(s=>s.trim()).filter(Boolean)});feedback('Lista de export salvată.');}catch(err){feedback(err.message,true);}});
$('template-upload').addEventListener('submit',async e=>{e.preventDefault();try{const file=e.target.elements.file.files[0],format=file.name.split('.').pop().toLowerCase();const r=await fetch('/api/v1/partners/'+$('partner-select').value+'/template-files?format='+format,{method:'POST',headers:{'X-GC-Dev':'1','Content-Type':'application/octet-stream'},body:file});if(!r.ok){const d=await r.json();throw Error(d.detail||'Încărcare eșuată.');}e.target.reset();await showPartner();feedback('Șablon încărcat.');}catch(err){feedback(err.message,true);}});
function addMapping(){
 const c=el('div',undefined,'quote-line form-grid');const sl=el('label','Câmp CRM'),source=el('select');source.name='source';for(const [n,v] of sources)source.append(new Option(n,v));sl.append(source);c.append(sl);
 for(const [key,label,type] of [['target','Țintă sau celulă','text'],['page','Pagină de la 0','number'],['x','X PDF','number'],['y','Y PDF','number'],['size','Font PDF','number']]){
  const l=el('label',label),i=el('input');i.name=key;i.type=type;if(type==='number'){i.min='0';i.step='any';}if(key==='size')i.value='10';l.append(i);c.append(l);
 }
 const b=el('button','Elimină','secondary');b.type='button';b.addEventListener('click',()=>c.remove());c.append(b);$('mapping-rows').append(c);
}
$('add-mapping').addEventListener('click',addMapping);addMapping();
$('mapping-form').addEventListener('submit',async e=>{e.preventDefault();const f=e.target.elements;
 const mapping=[...$('mapping-rows').children].map(c=>{const d=Object.fromEntries([...c.querySelectorAll('input,select')].map(i=>[i.name,i.value]));for(const k of ['page','x','y'])d[k]=d[k]===''?null:Number(d[k]);d.size=Number(d.size||10);return d;});
 try{await api('partners/'+$('partner-select').value+'/templates','POST',{file_id:f.file_id.value,previous_id:f.previous_id.value||null,name:f.name.value,code:f.code.value,mode:f.mode.value,mapping});await showPartner();feedback('Versiune de șablon salvată.');}catch(err){feedback(err.message,true);}});

async function partnerJobTools(box,id){
 const info=await api('jobs/'+id+'/partner');if(!info)return;
 box.append(el('h3','Partener · '+info.name),el('p',info.order_reference||'Referință necompletată'));
 const [templates,outputs]=await Promise.all([api('jobs/'+id+'/partner-templates'),api('jobs/'+id+'/partner-documents')]);
 const f=el('form'),l=el('label','Șablon partener'),select=el('select');options(select,templates.map(t=>[t.name+' V'+t.version,t.id]));l.append(select);
 if(templates.length){f.append(l,el('button','Completează șablonul'));f.addEventListener('submit',async e=>{e.preventDefault();try{await api('jobs/'+id+'/partner-documents','POST',{template_id:select.value});await showJob(id);feedback('Șablon completat.');}catch(err){feedback(err.message,true);}});box.append(f);}
 for(const o of outputs){const a=el('a','Document partener · '+o.format);a.href='/api/v1/partner-documents/'+o.id;box.append(a);}
 if(!permissions.has('partners.export'))return;
 const [docs,photos]=await Promise.all([api('documents?job='+id),api('jobs/'+id+'/photos')]);
 const exportForm=el('form'),selected={documents:[],photos:[],templates:[]};exportForm.append(el('h3','Dosar pentru partener'));
 const add=(label,type,uid)=>{const l=el('label',undefined,'consent'),c=el('input');c.type='checkbox';l.append(c,document.createTextNode(label));exportForm.append(l);selected[type].push([uid,c]);};
 for(const d of docs)if(!d.internal&&info.export_kinds.includes(d.kind)&&!['offer','estimate','final','internal'].includes(d.kind))add(d.number,'documents',d.id);
 for(const p of photos)if(info.export_kinds.includes('photo:'+p.category))add('Foto '+p.category,'photos',p.id);
 for(const o of outputs)add('Șablon '+o.id,'templates',o.id);
 exportForm.append(el('button','Descarcă ZIP'));exportForm.addEventListener('submit',async e=>{e.preventDefault();const body=Object.fromEntries(Object.entries(selected).map(([k,arr])=>[k,arr.filter(x=>x[1].checked).map(x=>x[0])]));
 try{const r=await fetch('/api/v1/jobs/'+id+'/partner-export',{method:'POST',headers:{'Content-Type':'application/json','X-GC-Dev':'1'},body:JSON.stringify(body)});if(!r.ok){const d=await r.json();throw Error(d.detail||'Export eșuat.');}const url=URL.createObjectURL(await r.blob());const a=el('a');a.href=url;a.download='dosar-'+id+'.zip';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(err){feedback(err.message,true);}});box.append(exportForm);
}

let fleetVehicles=[],resourceTools=[];
async function loadResources(){
 const fleet=permissions.has('fleet.read'),tools=permissions.has('tools.read'),manage=permissions.has('fleet.manage');
 for(const id of ['vehicle-form','vehicle-record-form','manual-journey'])$(id).hidden=!manage;
 $('vehicle-assignment').hidden=!permissions.has('jobs.manage')||!fleet;
 for(const id of ['tool-form','tool-event-form'])$(id).hidden=!permissions.has('tools.manage');
 $('times-area').hidden=!permissions.has('times.read');
 if(fleet){
  const [v,s,j]=await Promise.all([api('fleet/vehicles'),api('fleet/summary'),api('fleet/journeys')]);fleetVehicles=v;
  fill('fleet-summary',s.map(x=>el('p',x.code+' · '+(x.expiring.join(', ')||'Fără expirări în 30 zile'),'item')),'Fără autoutilitare.');
  for(const select of [$('vehicle-record-form').elements.vehicle,$('vehicle-assignment').elements.vehicle,$('tool-event-form').elements.vehicle_code,$('manual-journey').elements.vehicle_code])options(select,v.map(x=>[x.code+' · '+(x.plate||''),x.code]),'Alege');
  options($('vehicle-assignment').elements.job,data.jobs.filter(x=>['confirmed','assigned'].includes(x.status)).map(x=>[x.service_name+' · '+x.customer_name,x.id]));
  fill('journeys-list',j.map(x=>{const c=el('article',undefined,'item');c.append(el('h3',x.number+' · '+x.vehicle_code),el('p',x.driver_name+' · '+roDate.format(new Date(x.starts_at))));
   if(x.approved_at){const a=el('a','PDF');a.href='/api/v1/fleet/journeys/'+x.id+'/pdf';c.append(a);}
   else if(x.ends_at&&manage){const b=el('button','Aprobă PDF');b.onclick=async()=>{try{await api('fleet/journeys/'+x.id+'/approve','POST',{});await loadResources();}catch(e){feedback(e.message,true);}};c.append(b);}return c;}),'Nu există foi de parcurs.');
 }
 if(tools){resourceTools=await api('tools');fill('tools-list',resourceTools.map(t=>el('p',t.inventory_code+' · '+t.make+' '+t.model+' · '+(t.last_location||t.location),'item')),'Nu există scule.');
 options($('tool-event-form').elements.tool,resourceTools.map(t=>[t.inventory_code,t.id]));}
 for(const id of ['employee-form','absence-form','correction-form'])$(id).hidden=!permissions.has('times.manage');
 if(permissions.has('times.manage')){const employees=await api('employees');for(const select of [$('tool-event-form').elements.user_id,$('manual-journey').elements.driver_id,$('employee-form').elements.user,$('absence-form').elements.user])options(select,employees.map(u=>[u.display_name,u.id]),'Alege');
 const teamSelect=$('employee-form').elements.teams;teamSelect.replaceChildren(...data.teams.map(t=>new Option(t.name,t.id)));}
 const f=$('time-filter');if(!f.elements.start.value){f.elements.start.value=isoDate.format(new Date()).slice(0,7)+'-01';f.elements.end.value=shiftDate(isoDate.format(new Date()),1);}
}
function formAction(id,fn){$(id).addEventListener('submit',async e=>{e.preventDefault();try{await fn(Object.fromEntries(new FormData(e.target)),e.target);await loadResources();feedback('Date salvate.');}catch(err){feedback(err.message,true);}});}
formAction('vehicle-form',async(d,f)=>{d.stock_location=d.stock_location||null;d.plate=d.plate||null;d.vin=d.vin||null;d.cost_per_km=d.cost_per_km||null;await api('fleet/vehicles','PUT',d);f.reset();});
formAction('vehicle-record-form',async(d,f)=>{const code=d.vehicle;delete d.vehicle;for(const k of ['expires_on','odometer','quantity','cost'])d[k]=d[k]||null;await api('fleet/vehicles/'+encodeURIComponent(code)+'/records','POST',d);f.reset();});
formAction('vehicle-assignment',async d=>{await api('jobs/'+d.job+'/vehicle','PUT',{vehicle_code:d.vehicle||null});});
formAction('tool-form',async(d,f)=>{for(const k of ['serial','warranty_until','value'])d[k]=d[k]||null;await api('tools','POST',d);f.reset();});
formAction('tool-event-form',async(d,f)=>{const id=d.tool;delete d.tool;d.user_id=d.user_id||null;d.vehicle_code=d.vehicle_code||null;await api('tools/'+id+'/events','POST',d);f.reset();});
$('time-filter').addEventListener('submit',async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));const start=new Date(d.start+'T00:00:00').toISOString(),end=new Date(shiftDate(d.end,1)+'T00:00:00').toISOString();try{
 const q=new URLSearchParams({start,end}),rows=await api('times?'+q);fill('times-list',rows.map(r=>el('p',r.display_name+' · '+r.kind+' · '+roDate.format(new Date(r.started_at))+' – '+(r.ended_at?roDate.format(new Date(r.ended_at)):'activ'),'item')),'Nu există intervale.');
 if(permissions.has('times.manage'))options($('correction-form').elements.interval,rows.filter(r=>r.ended_at).map(r=>[r.display_name+' · '+roDate.format(new Date(r.started_at)),r.id]));
 $('time-exports').replaceChildren(...['csv','xlsx'].map(format=>{const a=el('a','Export '+format+' ');a.href='/api/v1/reports/times?'+new URLSearchParams({start,end,format});return a;}));
 }catch(err){feedback(err.message,true);}});
formAction('manual-journey',async(d,f)=>{d.starts_at=new Date(d.starts_at).toISOString();d.ends_at=new Date(d.ends_at).toISOString();d.jobs=[];await api('fleet/journeys/manual','POST',d);f.reset();});
formAction('employee-form',async(d,f)=>{await api('employees/'+d.user,'PUT',{skills:d.skills,hourly_cost:d.hourly_cost||null,teams:[...f.elements.teams.selectedOptions].map(o=>o.value)});});
formAction('absence-form',async(d,f)=>{const u=d.user;delete d.user;d.starts_at=new Date(d.starts_at).toISOString();d.ends_at=new Date(d.ends_at).toISOString();await api('employees/'+u+'/absences','POST',d);f.reset();});
formAction('correction-form',async(d,f)=>{const u=d.interval;delete d.interval;d.starts_at=new Date(d.starts_at).toISOString();d.ends_at=new Date(d.ends_at).toISOString();await api('times/'+u+'/corrections','POST',d);f.reset();});

function dynamicForm(parent,title,fields,submit){
 const f=el('form');f.append(el('h3',title));
 for(const [name,label,type,values] of fields){
  const l=el('label',label),i=el(type==='select'?'select':'input');i.name=name;
  if(type==='select'){for(const [n,v] of values||[])i.append(new Option(n,v));}
  else {i.type=type||'text';if(type==='number'){i.min='0';i.step='any';}}
  i.required=true;l.append(i);f.append(l);
 }
 f.append(el('button','Salvează'));f.addEventListener('submit',async e=>{e.preventDefault();try{await submit(Object.fromEntries(new FormData(f)));await loadAssets();feedback('Date salvate.');}catch(err){feedback(err.message,true);}});parent.append(f);return f;
}
let assetRows=[];
async function loadAssets(){
 const [rows,overview]=await Promise.all([api('equipment'),permissions.has('contracts.read')?api('service/overview'):Promise.resolve({contracts:[],warranties:[],plans:[],alerts:[]})]);assetRows=rows;
 fill('asset-list',rows.map(r=>{const c=el('article',undefined,'item');c.append(el('h3',r.kind+' · '+r.customer_name),el('p',r.manufacturer+' '+r.model+' · '+r.address));const b=el('button','Deschide fișa');b.onclick=()=>showEquipment(r.id).catch(e=>feedback(e.message,true));c.append(b);return c;}),'Nu există echipamente.');
 $('service-list').replaceChildren(...overview.contracts.map(c=>el('p',c.reference+' · '+c.customer+' · '+c.ends_on,'item')),
 ...overview.plans.map(p=>el('p','Mentenanță · '+p.next_due+' · '+p.service_code,'item')),
 ...overview.alerts.map(a=>el('p','Expirare '+a.kind+' · '+a.expires,'item')));
 $('direct-cost-form').hidden=!permissions.has('profit.manage');options($('direct-cost-form').elements.job,data.jobs.map(j=>[j.service_name+' · '+j.customer_name,j.id]));
 const parent=$('asset-forms');parent.replaceChildren();
 if(!permissions.has('equipment.manage'))return;
 const customers=await api('customers');let addressSelect;
 const f=dynamicForm(parent,'Echipament nou',[
 ['customer_id','Client','select',customers.map(c=>[c.name,c.id])],['address_id','Adresă','select',[]],
 ['kind','Tip','text'],['manufacturer','Producător','text'],['model','Model','text'],['capacity','Capacitate','text'],
 ['indoor_serial','Serie interior','text'],['outdoor_serial','Serie exterior','text'],['installed_on','Data instalării','date']
 ],async d=>{d.indoor_serial=d.indoor_serial||null;d.outdoor_serial=d.outdoor_serial||null;d.installed_on=d.installed_on||null;await api('equipment','POST',d);});
 for(const name of ['manufacturer','model','capacity','indoor_serial','outdoor_serial','installed_on'])f.elements[name].required=false;
 addressSelect=f.elements.address_id;
 const addresses=async()=>{if(!f.elements.customer_id.value){addressSelect.replaceChildren();return;}const c=await api('customer-records/'+f.elements.customer_id.value);options(addressSelect,c.addresses.map(a=>[a.label+' · '+a.address,a.id]));};
 f.elements.customer_id.onchange=()=>addresses().catch(e=>feedback(e.message,true));await addresses();
 const equipment=rows.map(r=>[r.customer_name+' · '+r.kind,r.id]);
 dynamicForm(parent,'Garanție',['equipment_id|Echipament|select','kind|Tip|select','starts_on|Început|date','ends_on|Expirare|date','conditions|Condiții|text'].map(x=>{const [n,l,t]=x.split('|');return [n,l,t,n==='equipment_id'?equipment:[['Echipament','equipment'],['Montaj','installation'],['Furnizor','supplier']]];}),d=>api('warranties','POST',d));
 dynamicForm(parent,'Contract mentenanță',[['customer_id','Client','select',customers.map(c=>[c.name,c.id])],['reference','Referință','text'],['starts_on','Început','date'],['ends_on','Expirare','date'],['terms','Condiții','text']],d=>api('service-contracts','POST',d));
 const services=await api('public/services');
 dynamicForm(parent,'Plan de mentenanță',[['contract','Contract','select',overview.contracts.map(c=>[c.reference,c.id])],['equipment_id','Echipament','select',equipment],['service_code','Serviciu','select',services.map(s=>[s.name,s.code])],['interval_days','Interval zile','number'],['next_due','Următoarea vizită','date'],['rate','Tarif RON','number']],async d=>{const id=d.contract;delete d.contract;d.interval_days=Number(d.interval_days);await api('service-contracts/'+id+'/plans','POST',d);});
 const b=el('button','Generează solicitări scadente');b.onclick=async()=>{try{await api('maintenance/generate','POST',{});await loadAssets();feedback('Solicitări verificate.');}catch(e){feedback(e.message,true);}};parent.append(b);
}
async function showEquipment(id){
 const r=await api('equipment/'+id),box=$('asset-detail');box.replaceChildren(el('h3',r.kind+' · '+r.model));
 const qr=el('img');qr.src='/api/v1/equipment/'+id+'/qr';qr.alt='Cod QR echipament';qr.width=160;box.append(qr);
 for(const w of r.warranties){const line=el('p','Garanție '+w.kind+' · '+w.ends_on);if(permissions.has('equipment.manage')){const b=el('button','Generează certificat');b.onclick=async()=>{try{const c=await api('warranties/'+w.id+'/certificate','POST',{});const a=el('a','Deschide PDF');a.href='/api/v1/warranty-certificates/'+c.id;line.append(a);}catch(e){feedback(e.message,true);}};line.append(b);}box.append(line);}
 for(const file of r.files){const a=el('a',file.name);a.href='/api/v1/service-files/'+file.id;box.append(a);}
 box.append(el('p','Istoric · '+r.jobs.map(j=>j.service_code+' '+j.starts_at+' '+j.status).join(' / ')));
 if(permissions.has('equipment.manage')){
  const f=el('form'),l=el('label','Fotografie sau PDF'),i=el('input');i.type='file';i.accept='image/jpeg,image/png,application/pdf';i.required=true;l.append(i);f.append(l,el('button','Încarcă'));
  f.onsubmit=async e=>{e.preventDefault();try{const file=i.files[0],res=await fetch('/api/v1/service-files/equipment/'+id+'?'+new URLSearchParams({name:file.name}),{method:'POST',headers:{'X-GC-Dev':'1','Content-Type':file.type},body:file});if(!res.ok)throw Error('Fișier respins.');await showEquipment(id);}catch(err){feedback(err.message,true);}};box.append(f);
  for(const w of r.warranties){const form=el('form'),input=el('input');input.placeholder='Descriere reclamație';input.required=true;form.append(input,el('button','Înregistrează reclamație '+w.kind));form.onsubmit=async e=>{e.preventDefault();try{await api('warranties/'+w.id+'/claims','POST',{notes:input.value});feedback('Reclamație înregistrată.');}catch(err){feedback(err.message,true);}};box.append(form);}
 }
 if(permissions.has('equipment.manage')){const f=el('form'),l=el('label','Lucrare'),sel=el('select');options(sel,data.jobs.map(j=>[j.service_name+' · '+j.customer_name,j.id]));l.append(sel);f.append(l,el('button','Asociază'));f.onsubmit=async e=>{e.preventDefault();try{await api('equipment/'+id+'/jobs/'+sel.value,'POST',{});await showEquipment(id);}catch(err){feedback(err.message,true);}};box.append(f);}
}
$('profit-filter').onsubmit=async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));d.start=new Date(d.start+'T00:00:00').toISOString();d.end=new Date(shiftDate(d.end,1)+'T00:00:00').toISOString();try{const rows=await api('profitability?'+new URLSearchParams(d));fill('profit-list',rows.map(r=>el('p',(r.key||r.id)+' · Cost '+r.actual+' · '+(r.incomplete?'Date incomplete':'Marjă '+r.margin+' RON'),'item')),'Fără date.');}catch(err){feedback(err.message,true);}};
$('direct-cost-form').onsubmit=async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target)),id=d.job;delete d.job;try{await api('jobs/'+id+'/costs','POST',d);feedback('Cost adăugat.');}catch(err){feedback(err.message,true);}};

for(const [key,title] of [['supplier','Furnizor'],['customer','Client']]){
 const box=el('fieldset');box.append(el('legend',title));
 for(const [field,label] of [['name','Nume'],['tax_id','Cod fiscal'],['country','Țară ISO'],['county','Județ'],['city','Localitate'],['address','Adresă'],['registry','Registru comerț']]){
  const l=el('label',label),i=el('input');i.name=key+'_'+field;i.required=field!=='registry';if(field==='country')i.value='RO';l.append(i);box.append(l);
 }$('fiscal-parties').append(box);
}
async function loadSaga(){
 const [quotes,rows]=await Promise.all([api('saga/candidates'),api('saga/transfers')]);
 options($('saga-form').elements.quote_id,quotes.map(q=>[q.number+' · '+q.customer,q.id]));
 fill('saga-list',rows.map(r=>{const c=el('article',undefined,'item');c.append(el('h3',r.reference+' · '+r.status),el('p','Încercări '+r.attempts));
 const a=el('a','XML DEV');a.href='/api/v1/saga/transfers/'+r.id+'/xml';c.append(a);
 if(['queued','failed'].includes(r.status)&&r.attempts<5){const b=el('button','Simulează succes');b.onclick=async()=>{try{await api('saga/transfers/'+r.id+'/simulate','POST',{outcome:'success'});await loadSaga();}catch(e){feedback(e.message,true);}};c.append(b);}
 if(r.status==='simulated'){const b=el('button','Reconciliază simularea');b.onclick=async()=>{try{await api('saga/transfers/'+r.id+'/reconcile','POST',{external_id:r.external_id});await loadSaga();}catch(e){feedback(e.message,true);}};c.append(b);}return c;}),'Nu există transferuri.');
}
$('saga-form').onsubmit=async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target));for(const key of ['supplier','customer']){d[key]={};for(const field of ['name','tax_id','country','county','city','address','registry']){d[key][field]=d[key+'_'+field]||'';delete d[key+'_'+field];}}
 d.reverse_charge=!!d.reverse_charge;d.vat_on_receipt=!!d.vat_on_receipt;
 try{await api('saga/transfers','POST',d);await loadSaga();feedback('Export DEV pregătit.');}catch(err){feedback(err.message,true);}};

async function loadNotifications(){
 const rows=await api('notifications');
 fill('notifications-list',rows.map(n=>{const c=el('article',undefined,'item');c.append(el('h3',n.message),el('p',roDate.format(new Date(n.created_at))));
 if(!n.read){const b=el('button','Marchează citit');b.onclick=async()=>{try{await api('notifications/'+n.id+'/read','POST',{});await loadNotifications();}catch(e){feedback(e.message,true);}};c.append(b);}return c;}),'Nu există notificări.');
}
function checkOption(name,value){const l=el('label',undefined,'consent'),i=el('input');i.type='checkbox';i.value=value;l.append(i,document.createTextNode(name));return l;}
async function loadRoutes(){
 const proposals=await api('routes');
 fill('route-list',proposals.map(p=>{const c=el('article',undefined,'item');c.append(el('h3',p.status),el('p',p.plan.visits.map(v=>v.job_id+' · '+v.starts_at).join(' / ')));
 if(p.status==='draft'&&!p.plan.unplanned.length){const b=el('button','Confirmă planificarea');b.onclick=async()=>{try{await api('routes/'+p.id+'/apply','POST',{});await refresh();feedback('Planificare aplicată.');}catch(e){feedback(e.message,true);}};c.append(b);}return c;}),'Nu există propuneri.');
 if(!$('route-selection').children.length){
  const box=$('route-selection');box.append(el('h3','Lucrări'));
  for(const j of data.jobs.filter(j=>['confirmed','assigned'].includes(j.status)))box.append(checkOption(j.service_name+' · '+j.customer_name,j.id));
  box.append(el('h3','Echipe'));for(const t of data.teams.filter(t=>t.active))box.append(checkOption(t.name,t.id));
 }
}
let matrixKeys=[];
$('route-matrix-build').onclick=()=>{
 const boxes=[...$('route-selection').querySelectorAll('input:checked')].map(i=>i.value);
 const jobs=data.jobs.filter(j=>boxes.includes(j.id)),teams=data.teams.filter(t=>boxes.includes(t.id));
 if(!jobs.length||!teams.length||jobs.length>10){feedback('Alege 1–10 lucrări și cel puțin o echipă.',true);return;}
 const from=[...teams.map(t=>['Echipă '+t.name,'origin:'+t.id]),...jobs.map(j=>[j.service_name+' '+j.id.slice(0,6),j.id])];
 matrixKeys=[];const box=$('route-matrix');box.replaceChildren(el('h3','Minute de deplasare'));
 for(const [label,key] of from)for(const j of jobs)if(key!==j.id){
  const l=el('label',label+' → '+j.id.slice(0,6)),i=el('input');i.type='number';i.min='0';i.max='1440';i.required=true;l.append(i);box.append(l);matrixKeys.push([key+'|'+j.id,i]);
 }
};
$('route-form').onsubmit=async e=>{e.preventDefault();const f=e.target.elements,selected=[...$('route-selection').querySelectorAll('input:checked')].map(i=>i.value);
 const start=new Date(f.start.value).toISOString(),end=new Date(f.end.value).toISOString();
 const jobs=data.jobs.filter(j=>selected.includes(j.id)).map(j=>({job_id:j.id,earliest:start,latest:end}));
 const teams=data.teams.filter(t=>selected.includes(t.id)).map(t=>({team_id:t.id,starts_at:start,ends_at:end}));
 const minutes=Object.fromEntries(matrixKeys.map(([k,i])=>[k,Number(i.value)]));
 try{await api('routes','POST',{jobs,teams,minutes});await loadRoutes();feedback('Propunere creată.');}catch(err){feedback(err.message,true);}
};

async function loadMfa(){
 const s=await api('auth/mfa');
 $('mfa-status').textContent=s.active?'MFA activ':'MFA inactiv';
 $('mfa-begin').hidden=s.active||!s.configured;
 $('mfa-disable').hidden=!s.active;
 if(!s.configured)$('mfa-status').append(document.createTextNode(' · Cheie server neconfigurată.'));
}
$('mfa-begin').onsubmit=async e=>{e.preventDefault();try{
 const r=await api('auth/mfa/begin','POST',Object.fromEntries(new FormData(e.target)));
 $('mfa-secret').textContent='Introdu în aplicația de autentificare secretul: '+r.secret;
 $('mfa-confirm').hidden=false;e.target.reset();
 }catch(err){feedback(err.message,true);}};
$('mfa-confirm').onsubmit=async e=>{e.preventDefault();try{
 const r=await api('auth/mfa/confirm','POST',Object.fromEntries(new FormData(e.target)));
 $('mfa-secret').textContent='Păstrează offline codurile de recuperare: '+r.recovery_codes.join(' · ');
 e.target.reset();e.target.hidden=true;await loadMfa();
 }catch(err){feedback(err.message,true);}};
$('mfa-disable').onsubmit=async e=>{e.preventDefault();try{
 await api('auth/mfa/disable','POST',Object.fromEntries(new FormData(e.target)));
 $('mfa-secret').replaceChildren();signOut();
 }catch(err){feedback(err.message,true);}};

async function loadExports(){
 const kinds=await api('exports');$('exports-tab').hidden=!kinds.length;
 options($('export-form').elements.kind,kinds.map(k=>[k,k]));
}
$('export-form').onsubmit=e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target)),kind=d.kind,format=d.format;
 const start=new Date(d.start+'T00:00:00').toISOString(),end=new Date(shiftDate(d.end,1)+'T00:00:00').toISOString();
 const a=el('a');a.href='/api/v1/exports/'+kind+'?'+new URLSearchParams({start,end,format});a.click();
};
async function loadPrivacy(){
 const [customers,requests]=await Promise.all([api('customers'),api('privacy/requests')]);
 for(const select of [$('privacy-form').elements.customer,$('privacy-customer')])options(select,customers.map(c=>[c.name,c.id]));
 fill('privacy-list',requests.map(r=>{const c=el('article',undefined,'item');c.append(el('h3',r.kind+' · '+r.status),el('p',r.notes));
 if(r.status==='review'){const f=el('form'),i=el('input');i.placeholder='Rezultatul verificării';i.required=true;f.append(i,el('button','Închide verificarea'));
 f.onsubmit=async e=>{e.preventDefault();try{await api('privacy/requests/'+r.id+'/resolve','POST',{notes:i.value});await loadPrivacy();}catch(err){feedback(err.message,true);}};c.append(f);}return c;}),'Nu există cereri.');
}
$('privacy-form').onsubmit=async e=>{e.preventDefault();const d=Object.fromEntries(new FormData(e.target)),id=d.customer;delete d.customer;
 try{await api('privacy/customers/'+id+'/requests','POST',d);await loadPrivacy();}catch(err){feedback(err.message,true);}};
$('privacy-export').onclick=()=>{const id=$('privacy-customer').value;if(id&&confirm('Descarci date personale pentru verificare administrativă?')){const a=el('a');a.href='/api/v1/privacy/customers/'+id+'/export';a.click();}};
$('retention-form').onsubmit=async e=>{e.preventDefault();try{const days=e.target.elements.days.value;const r=await api('privacy/retention-review?days='+days,'POST',{});feedback('Verificare · '+JSON.stringify(r));}catch(err){feedback(err.message,true);}};

let bookingState=null, slotRequest=0;
const bookingDialog=$('booking-dialog'), bookingForm=$('internal-booking-form');
const bookingFields=bookingForm.elements;
function bucharestLocal(instant=new Date()){
 return new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Bucharest',year:'numeric',month:'2-digit',
   day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(instant).replace(' ','T');
}
function nextBookingTime(day){
 const now=new Date(), next=new Date(Math.ceil((now.getTime()+60000)/1800000)*1800000);
 const local=bucharestLocal(next);
 return day&&day>local.slice(0,10)?day+'T09:00':local;
}
function bookingTeams(selected=''){
 const active=data.teams.filter(t=>t.active);
 bookingFields.team_id.replaceChildren(new Option('Alege echipa',''),...active.map(t=>new Option(t.name,t.id)));
 if(active.some(t=>t.id===selected))bookingFields.team_id.value=selected;
 $('booking-add-team').hidden=!permissions.has('teams.manage');
}
async function openBooking(existing=null){
 const services=await api('public/services');
 bookingState=existing;slotRequest++;
 bookingForm.reset();$('booking-error').textContent='';$('booking-team-form').hidden=true;$('booking-team-form').reset();
 $('booking-dialog-title').textContent=existing?'Programează solicitarea':'Solicitare nouă';
 $('booking-intake').hidden=!!existing;$('booking-intake').disabled=!!existing;
 $('booking-summary').hidden=!existing;
 $('booking-summary').textContent=existing?existing.name+' · '+existing.service_name+' × '+existing.quantity+' · '+existing.city:'';
 bookingFields.customer_id.replaceChildren(new Option('Client nou',''),...data.customers.map(c=>new Option(c.name+' · '+c.phone,c.id)));
 bookingFields.service_code.replaceChildren(new Option('Alege serviciul',''),...services.map(x=>new Option(x.name,x.code)));
 if(existing){bookingFields.service_code.value=existing.service_code;bookingFields.quantity.value=existing.quantity;}
 const today=bucharestLocal().slice(0,10);
 const calendarDay=document.querySelector('[data-tab=calendar]').getAttribute('aria-current')==='page'?$('calendar-date').value:'';
 const preferred=existing&&existing.preferred_date>=today?existing.preferred_date:calendarDay>=today?calendarDay:today;
 bookingFields.preferred_date.min=today;bookingFields.preferred_date.value=preferred;
 bookingFields.starts_local.value=nextBookingTime(preferred);
 bookingFields.team_id.required=false;
 bookingFields.starts_local.required=false;
 $('booking-schedule').hidden=!permissions.has('bookings.confirm');
 $('booking-schedule').disabled=!permissions.has('bookings.confirm');
 $('booking-pending').hidden=!!existing||!permissions.has('bookings.create');
 $('booking-confirm').hidden=!permissions.has('bookings.confirm');
 bookingTeams();
 if(!bookingDialog.open)bookingDialog.showModal();
 await loadBookingSlots();
}
async function loadBookingSlots(){
 const token=++slotRequest, code=bookingFields.service_code.value;
 const day=bookingFields.starts_local.value.slice(0,10)||bookingFields.preferred_date.value;
 const quantity=Number(bookingFields.quantity.value);
 const list=$('booking-slots');
 list.replaceChildren(new Option('Alege un interval sau completează manual',''));
 if(!code||!day||!quantity||!permissions.has('bookings.confirm'))return;
 try{
  const result=await api('scheduling/availability?'+new URLSearchParams({date:day,service_code:code,quantity}));
  if(token!==slotRequest)return;
  for(const slot of result.slots){
   const label=slot.starts_local.replace('T',' ')+' · '+slot.team_name;
   list.append(new Option(label,slot.team_id+'|'+slot.starts_local));
  }
  if(!result.slots.length)list.options[0].textContent='Niciun interval sugerat în această zi';
 }catch(err){if(token===slotRequest)$('booking-error').textContent=err.message;}
}
$('new-request').addEventListener('click',()=>openBooking().catch(err=>feedback(err.message,true)));
$('booking-close').addEventListener('click',()=>bookingDialog.close());
bookingDialog.addEventListener('close',()=>{bookingState=null;slotRequest++;});
bookingFields.customer_id.addEventListener('change',async()=>{
 const id=bookingFields.customer_id.value;
 for(const key of ['name','phone','email','city','address'])bookingFields[key].value='';
 if(!id)return;
 try{
  const c=await api('customer-records/'+id);
  if(bookingFields.customer_id.value!==id)return;
  bookingFields.name.value=c.name;bookingFields.phone.value=c.phone;bookingFields.email.value=c.email||'';
  if(c.addresses.length){bookingFields.city.value=c.addresses[0].city;bookingFields.address.value=c.addresses[0].address;}
 }catch(err){$('booking-error').textContent=err.message;}
});
bookingFields.service_code.addEventListener('change',loadBookingSlots);
bookingFields.quantity.addEventListener('change',loadBookingSlots);
bookingFields.starts_local.addEventListener('change',loadBookingSlots);
bookingFields.preferred_date.addEventListener('change',()=>{
 if(bookingFields.preferred_date.value)bookingFields.starts_local.value=nextBookingTime(bookingFields.preferred_date.value);
 loadBookingSlots();
});
$('booking-slots').addEventListener('change',e=>{
 if(!e.target.value)return;
 const [team,local]=e.target.value.split('|');bookingFields.team_id.value=team;bookingFields.starts_local.value=local;
});
$('booking-add-team').addEventListener('click',()=>{$('booking-team-form').hidden=false;$('booking-team-form').elements.name.focus();});
$('booking-team-form').addEventListener('submit',async e=>{
 e.preventDefault();const button=e.target.querySelector('button');button.disabled=true;
 try{
  const team=await api('teams','POST',{name:e.target.elements.name.value});
  data.teams.push(team);bookingTeams(team.id);e.target.reset();e.target.hidden=true;
  $('booking-error').textContent='';await loadBookingSlots();
 }catch(err){$('booking-error').textContent=err.message;}finally{button.disabled=false;}
});
bookingForm.addEventListener('submit',async e=>{
 e.preventDefault();const action=e.submitter?.value||'schedule', existing=bookingState;
 const buttons=[$('booking-pending'),$('booking-confirm')];buttons.forEach(b=>b.disabled=true);
 $('booking-error').textContent='';
 try{
  const schedule={team_id:bookingFields.team_id.value,starts_local:bookingFields.starts_local.value};
  if(action==='schedule'&&(!schedule.team_id||!schedule.starts_local))throw Error('Alege echipa și ora programării.');
  if(existing){
   await api('bookings/'+existing.id+'/schedule','POST',schedule);
  }else{
   const f=bookingFields;
   const booking={customer_id:f.customer_id.value||null,name:f.name.value,phone:f.phone.value,
    email:f.email.value||null,city:f.city.value,address:f.address.value,service_code:f.service_code.value,
    quantity:Number(f.quantity.value),preferred_date:action==='schedule'?schedule.starts_local.slice(0,10):f.preferred_date.value,
    notes:f.notes.value};
   if(action==='schedule')await api('bookings/schedule','POST',{booking,schedule});
   else await api('bookings','POST',booking);
  }
  bookingDialog.close();
  if(action==='schedule')$('calendar-date').value=schedule.starts_local.slice(0,10);
  await refresh();
  document.querySelector('[data-tab='+ (action==='schedule'?'calendar':'requests') +']').click();
  feedback(action==='schedule'?'Programare confirmată.':'Solicitare salvată în așteptare.');
 }catch(err){$('booking-error').textContent=err.message;}
 finally{buttons.forEach(b=>b.disabled=false);}
});
