'use strict';
const byId=id=>document.getElementById(id);
const node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
const format=new Intl.DateTimeFormat('ro-RO',{timeZone:'Europe/Bucharest',dateStyle:'medium',timeStyle:'short'});
const day=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Bucharest',year:'numeric',month:'2-digit',day:'2-digit'});
let jobs=[],intervals=[],current=null,stream=null,scanFrame=null;
function status(text,error=false){byId('portal-status').textContent=text;byId('portal-status').className=error?'error':'status';}
async function request(path,method='GET',body){
 const headers={'X-GC-Dev':'1'};if(body!==undefined)headers['Content-Type']='application/json';
 const response=await fetch('/api/v1/'+path,{method,headers,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store'});
 if(!response.ok){const data=await response.json().catch(()=>({}));throw Error(typeof data.detail==='string'?data.detail:'Cererea a eșuat.');}
 return response.json();
}
function stopCamera(){if(stream)stream.getTracks().forEach(t=>t.stop());stream=null;if(scanFrame)cancelAnimationFrame(scanFrame);scanFrame=null;byId('scan-video')?.remove();}
function signedOut(){stopCamera();jobs=[];intervals=[];current=null;byId('portal-work').hidden=true;byId('portal-login').hidden=false;byId('leave').hidden=true;byId('portal-jobs').replaceChildren();byId('portal-detail').replaceChildren();byId('portal-detail').hidden=true;byId('portal-time').replaceChildren();}
async function enter(){
 const session=await request('session');
 if(!session.permissions.includes('jobs.assigned'))throw Error('Contul nu are acces la portalul tehnicienilor.');
 byId('portal-login').hidden=true;byId('portal-work').hidden=false;byId('leave').hidden=false;await reload();
}
async function reload(){
 [jobs,intervals]=await Promise.all([request('me/jobs'),request('me/time')]);
 renderJobs();renderTime();await loadJourneys();
}
function renderJobs(){
 const date=byId('portal-date').value;
 const rows=jobs.filter(j=>!date||day.format(new Date(j.starts_at))===date);
 const cards=rows.map(j=>{const c=node('article',undefined,'item');c.append(node('h3',j.service_name+' · '+j.customer_name),
 node('p',format.format(new Date(j.starts_at))+' · '+j.status,'meta'));const b=node('button','Deschide lucrarea');b.addEventListener('click',()=>show(j.id));c.append(b);return c;});
 byId('portal-jobs').replaceChildren(...(cards.length?cards:[node('p','Nu există lucrări alocate pentru data selectată.')]));
}
function renderTime(){
 byId('portal-time').replaceChildren(...intervals.map(i=>node('p',i.kind+' · '+format.format(new Date(i.started_at))+' – '+(i.ended_at?format.format(new Date(i.ended_at)):'activ'))));
}
function button(label,fn){const b=node('button',label);b.type='button';b.addEventListener('click',async()=>{b.disabled=true;try{await fn();}catch(e){status(e.message,true);}finally{b.disabled=false;}});return b;}
function input(label,type='text'){const l=node('label',label),i=node('input');i.type=type;l.append(i);return [l,i];}
function select(label,values){const l=node('label',label),s=node('select');for(const [name,value] of values)s.append(new Option(name,value));l.append(s);return [l,s];}
async function show(id){
 stopCamera();current=id;const j=await request('me/jobs/'+id);const box=byId('portal-detail');box.hidden=false;
 box.replaceChildren(node('h2',j.service_name+' · '+j.customer_name),node('p',j.city+', '+j.address),node('p','Stare · '+j.status));
 const call=node('a','Sună clientul');call.href='tel:'+j.phone;
 const nav=node('a','Navigare');nav.href='https://maps.google.com/?q='+encodeURIComponent(j.city+', '+j.address);nav.target='_blank';nav.rel='noopener noreferrer';box.append(call,nav);
 const actions=node('div',undefined,'actions');box.append(actions);
 const active=intervals.find(x=>!x.ended_at&&x.job_id===id);
 let clockKey=null,clockAction=null;
 const clock=async action=>{if(clockAction!==action||!clockKey){clockKey=crypto.randomUUID();clockAction=action;}await request('me/jobs/'+id+'/clock','POST',{action,request_key:clockKey});clockKey=null;await reload();await show(id);status('Pontaj actualizat.');};
 if(['assigned','in_progress'].includes(j.status)){
  if(!active){actions.append(button('Start deplasare',()=>clock('travel')),button('Start lucrare',()=>clock('start')));}
  if(active?.kind==='travel')actions.append(button('Sosire la client',()=>clock('arrive')));
  if(active?.kind==='work')actions.append(button('Pauză',()=>clock('pause')),button('Oprește pontajul',()=>clock('stop')));
  if(active?.kind==='pause')actions.append(button('Reia lucrarea',()=>clock('resume')),button('Oprește pontajul',()=>clock('stop')));
  if(j.status==='in_progress'){
   const f=node('form'),l=node('label','Observații tehnice'),note=node('textarea');note.value=j.technical_notes;note.maxLength=4000;l.append(note);f.append(l);
   const save=node('button','Salvează observațiile');f.append(save);f.addEventListener('submit',async e=>{e.preventDefault();try{await request('jobs/'+id+'/notes','PUT',{notes:note.value});status('Observații salvate.');}catch(err){status(err.message,true);}});box.append(f);
   box.append(node('h3','Checklist'));
   for(const r of j.requirements.filter(r=>r.kind==='checklist')){
    const done=j.evidence.some(x=>x.kind==='checklist'&&x.code===r.code);
    if(done)box.append(node('p',r.code+' ✓'));else box.append(button('Confirmă '+r.code,async()=>{await request('jobs/'+id+'/checklist','POST',{code:r.code});await show(id);}));
   }
   await photoForm(box,j);await materialForm(box,j);signatureForm(box,id);
   const [dl,kind]=select('Document',[['Ordin de lucru','work_order'],['Montaj','installation'],['Recepție','reception'],['Punere în funcțiune','commissioning'],['Intervenție','intervention'],['Service','service'],['Igienizare','cleaning']]);
   const df=node('form');df.append(dl);df.append(button('Generează document',async()=>{const d=await request('documents','POST',{job_id:id,kind:kind.value});status('Document '+d.number+' generat.');}));box.append(df);
   actions.append(button('Finalizează tehnic',async()=>{await request('jobs/'+id+'/transition','POST',{status:'technical_complete'});await reload();await show(id);status('Lucrare finalizată tehnic.');}));
  }
 }
 const partner=await request('jobs/'+id+'/partner');
 if(partner){box.append(node('h3','Partener · '+partner.name));const templates=await request('jobs/'+id+'/partner-templates');
  if(templates.length){const [l,selectTemplate]=select('Șablon partener',templates.map(t=>[t.name+' V'+t.version,t.id]));box.append(l,
   button('Completează șablonul',async()=>{await request('jobs/'+id+'/partner-documents','POST',{template_id:selectTemplate.value});await show(id);status('Șablon completat.');}));}
  const outputs=await request('jobs/'+id+'/partner-documents');for(const o of outputs){const a=node('a','Deschide '+o.format);a.href='/api/v1/partner-documents/'+o.id;box.append(a);}
 }
 const photos=await request('jobs/'+id+'/photos');if(photos.length){box.append(node('h3','Fotografii'));for(const p of photos){const a=node('a',p.category);a.href='/api/v1/photos/'+p.id;a.target='_blank';a.rel='noopener';box.append(a);}}
}
async function photoForm(box,j){
 const cats=[['Înainte','before'],['Unitate interioară','indoor'],['Unitate exterioară','outdoor'],['Traseu','pipe'],['Condens','condens'],['Conexiuni','electrical'],['Serie interior','serial_indoor'],['Serie exterior','serial_outdoor'],['Vidare','vacuum'],['Testare','test'],['Final','after'],['Suplimentar','additional']];
 for(const r of j.requirements.filter(r=>r.kind==='photo'))if(!cats.some(c=>c[1]===r.code))cats.push([r.code,r.code]);
 const f=node('form'),[cl,category]=select('Categorie fotografie',cats),[fl,file]=input('Fotografie JPEG sau PNG','file');
 file.accept='image/jpeg,image/png';file.setAttribute('capture','environment');file.required=true;f.append(cl,fl,node('button','Încarcă fotografie'));
 f.addEventListener('submit',async e=>{e.preventDefault();try{if(file.files[0].size>8*1024*1024)throw Error('Fișier prea mare.');
 const r=await fetch('/api/v1/me/jobs/'+j.id+'/photos?category='+encodeURIComponent(category.value),{method:'POST',
 headers:{'X-GC-Dev':'1','Content-Type':file.files[0].type},body:file.files[0]});
 if(!r.ok){const d=await r.json();throw Error(typeof d.detail==='string'?d.detail:'Încărcare eșuată.');}await show(j.id);status('Fotografie salvată.');}catch(err){status(err.message,true);}});box.append(f);
}
async function materialForm(box,j){
 const [products,locations]=await Promise.all([request('stock/products'),request('stock/locations')]);
 const f=node('form'),[pl,product]=select('Produs',products.map(p=>[p.sku+' · '+p.name,p.id])),
 [ll,location]=select('Locație',locations.map(l=>[l.name,l.code])),[ql,qty]=input('Cantitate','number'),[sl,serial]=input('Serie, dacă este cazul');
 qty.min='0.001';qty.step='0.001';qty.required=true;
 let movementKey=null;f.addEventListener('input',()=>{movementKey=null;});
 const scan=button('Scanează cod',async()=>{if(!('BarcodeDetector' in window)||!navigator.mediaDevices)throw Error('Scanarea nu este disponibilă. Introdu codul manual.');
 stopCamera();stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:'environment'},audio:false});
 const video=node('video');video.id='scan-video';video.autoplay=true;video.playsInline=true;video.srcObject=stream;f.append(video);
 const detector=new BarcodeDetector();
 const detect=async()=>{if(!stream)return;try{const codes=await detector.detect(video);if(codes.length){const value=codes[0].rawValue;const p=products.find(x=>x.barcode===value||x.sku===value);if(p)product.value=p.id;else serial.value=value;stopCamera();status('Cod citit.');return;}}catch(e){stopCamera();status('Scanarea a eșuat.',true);return;}scanFrame=requestAnimationFrame(detect);};scanFrame=requestAnimationFrame(detect);});
 f.append(node('h3','Consum materiale'),pl,ll,ql,sl,scan,button('Înregistrează consum',async()=>{
 movementKey=movementKey||crypto.randomUUID();const p={request_key:movementKey,kind:'consume',product_id:product.value,location:location.value,quantity:qty.value,job_id:j.id,serial:serial.value||null};
 await request('stock/movements','POST',p);movementKey=null;qty.value='';serial.value='';status('Consum înregistrat.');}));box.append(f);
}
function signatureForm(box,id){
 const f=node('form'),[kl,kind]=select('Semnătură',[['Client','client'],['Tehnician','technician']]);
 const canvas=node('canvas');canvas.id='portal-signature';canvas.width=600;canvas.height=180;const ctx=canvas.getContext('2d');let strokes=[],drawing=false;
 const point=e=>{const r=canvas.getBoundingClientRect();return [Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))];};
 canvas.addEventListener('pointerdown',e=>{if(strokes.length>=10)return;canvas.setPointerCapture(e.pointerId);drawing=true;const p=point(e);strokes.push([p]);ctx.beginPath();ctx.moveTo(p[0]*600,p[1]*180);});
 canvas.addEventListener('pointermove',e=>{if(!drawing)return;const s=strokes[strokes.length-1];if(s.length>=150)return;const p=point(e);s.push(p);ctx.lineTo(p[0]*600,p[1]*180);ctx.stroke();});
 for(const ev of ['pointerup','pointercancel'])canvas.addEventListener(ev,()=>{drawing=false;if(strokes.length&&strokes[strokes.length-1].length<2)strokes.pop();});
 f.append(node('h3','Semnătură pe ecran'),node('p','Semnătura desenată nu este calificată.'),kl,canvas,
 button('Șterge',async()=>{strokes=[];ctx.clearRect(0,0,600,180);}),
 button('Salvează semnătura',async()=>{if(!strokes.length)throw Error('Desenează semnătura.');await request('me/jobs/'+id+'/signature','POST',{kind:kind.value,signature:strokes});strokes=[];ctx.clearRect(0,0,600,180);status('Semnătură salvată.');}));box.append(f);
}
byId('portal-login-form').addEventListener('submit',async e=>{e.preventDefault();const d=new FormData(e.target);try{await request('auth/login','POST',Object.fromEntries(d));await enter();e.target.reset();status('');}catch(err){status(err.message,true);}});
byId('leave').addEventListener('click',async()=>{try{await request('auth/logout','POST',{});signedOut();status('');}catch(e){status(e.message,true);}});
byId('reload').addEventListener('click',()=>reload().catch(e=>status(e.message,true)));
byId('portal-date').addEventListener('change',renderJobs);
byId('all-dates').addEventListener('click',()=>{byId('portal-date').value='';renderJobs();});
document.addEventListener('visibilitychange',()=>{if(document.hidden)stopCamera();});
if('serviceWorker' in navigator)navigator.serviceWorker.register('/tehnician/sw.js',{scope:'/tehnician/'}).catch(()=>{});
enter().catch(()=>{});

async function loadJourneys(){
 const [vehicles,rows]=await Promise.all([request('fleet/vehicles'),request('fleet/journeys')]);
 const f=byId('journey-start');f.elements.vehicle_code.replaceChildren(...vehicles.map(v=>new Option(v.code+' · '+(v.plate||''),v.code)));
 byId('my-journeys').replaceChildren(...rows.map(j=>{
  const c=node('article',undefined,'item');c.append(node('h3',j.number+' · '+j.vehicle_code));
  if(!j.ends_at){
   const form=node('form'),[l,i]=input('Kilometraj sosire','number'),[al,a]=input('Destinație'),[rl,r]=input('Traseu');
   i.min=j.odometer_start;i.step='0.1';i.required=true;const b=node('button','Închide foaia');form.append(l,al,rl,b);
   form.addEventListener('submit',async e=>{e.preventDefault();try{await request('fleet/journeys/'+j.id+'/stop','POST',{odometer_end:i.value,arrival:a.value,route:r.value});await loadJourneys();status('Foaie închisă.');}catch(err){status(err.message,true);}});c.append(form);
  }else if(j.approved_at){const a=node('a','Descarcă PDF');a.href='/api/v1/fleet/journeys/'+j.id+'/pdf';c.append(a);}
  else c.append(node('p','În așteptarea aprobării.'));
  return c;
 }));
}
byId('journey-start').addEventListener('submit',async e=>{e.preventDefault();try{await request('fleet/journeys/start','POST',Object.fromEntries(new FormData(e.target)));e.target.reset();await loadJourneys();status('Foaie pornită.');}catch(err){status(err.message,true);}});
