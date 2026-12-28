'use strict';
const form=document.getElementById('booking-form'),status=document.getElementById('booking-status'),button=document.getElementById('send-booking'),retry=document.getElementById('retry-photos');
const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Bucharest',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date());
form.elements.preferred_date.min=today;form.elements.preferred_date.value=today;
let pending=null;
async function load(){try{const r=await fetch('/api/v1/public/services');if(!r.ok)throw Error('Serviciile nu sunt disponibile.');const services=await r.json();form.elements.service_code.replaceChildren(new Option('Selectează serviciul',''),...services.map(s=>new Option(s.name+(s.price_ron?` · ${Number(s.price_ron).toLocaleString('ro-RO')} lei/aparat`:''),s.code)));button.disabled=false;}catch(e){status.textContent=e.message;status.className='error';}}
async function upload(){
 while(pending.files.length){
  const file=pending.files[0];const r=await fetch('/api/v1/public/bookings/'+pending.id+'/photos',{method:'POST',
   headers:{'X-GC-Dev':'1','X-Booking-Upload':pending.token,'Content-Type':file.type},body:file});
  if(!r.ok)throw Error('Fotografia nu a putut fi încărcată.');pending.files.shift();
 }
 status.className='status';status.textContent='Solicitarea '+pending.id+' a fost înregistrată și așteaptă confirmarea manuală.';
 pending=null;retry.hidden=true;form.reset();form.elements.preferred_date.value=today;button.disabled=false;
}
async function retryUpload(){
 retry.disabled=true;try{await upload();}catch(err){status.className='error';status.textContent='Solicitarea '+pending.id+' este înregistrată. '+err.message;retry.hidden=false;}finally{retry.disabled=false;}
}
retry.addEventListener('click',retryUpload);
form.addEventListener('submit',async e=>{
 e.preventDefault();if(pending)return;button.disabled=true;status.textContent='';status.className='';
 const files=[...form.elements.photos.files];
 if(files.length>5||files.some(f=>f.size>8*1024*1024||!['image/jpeg','image/png'].includes(f.type))){
  status.className='error';status.textContent='Alege maximum 5 fotografii JPEG/PNG de 8 MB fiecare.';button.disabled=false;return;
 }
 const d=Object.fromEntries(new FormData(form));delete d.photos;d.quantity=Number(d.quantity);
 d.capacity_btu=d.capacity_btu?Number(d.capacity_btu):null;d.email=d.email||null;d.privacy_acknowledged=form.elements.privacy_acknowledged.checked;
 try{const r=await fetch('/api/v1/public/bookings',{method:'POST',headers:{'Content-Type':'application/json','X-GC-Dev':'1'},body:JSON.stringify(d)});
 const result=await r.json();if(!r.ok)throw Error(typeof result.detail==='string'?result.detail:'Verifică datele și încearcă din nou.');
 pending={id:result.id,token:result.upload_token,files};await retryUpload();
 }catch(err){status.className='error';status.textContent=err.message;button.disabled=false;}
});load();
