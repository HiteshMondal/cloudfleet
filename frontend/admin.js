screens.manage='Manage resources';
let A, token='', note='';
async function api(action,data={}){
 const r=await fetch('/api/admin/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Admin-Token':token},body:JSON.stringify(data)});
 const j=await r.json(); if(!r.ok)throw Error(j.error); return j}
const btn=(label,a,id='',v='')=>`<button data-a="${a}" data-id="${esc(id)}" data-v="${esc(v)}">${label}</button>`;
views.manage=()=>{
 const msg=`<p role="status">${esc(note)}</p>`;
 if(!A)return card('Admin access',btn('Unlock controls','unlock')+msg);
 return msg+btn('Reload controls','reload')
 +card('Capacity and rollout',table(['Tier','Min','Desired','Max','Actions'],A.asg.map(g=>[g.tier,g.min,g.desired,g.max,btn('Edit size','scale',g.tier,[g.min,g.desired,g.max])+' '+btn('Restart servers','refresh',g.tier)])))
 +card('Servers',table(['Instance','Tier','State','Action'],I.instances.map(i=>[esc(i.id),esc(i.tier),tag(i.state),btn('Replace','replace',i.id)])))
 +card('Dashboard access',table(['Allowed range','Action'],A.rules.map(r=>[esc(r.cidr),r.removable?btn('Delete','revoke',r.cidr):'Set by deploy.sh']))+btn('Add range','allow'))
 +card('Database',table(['Snapshot','Status','Action'],A.snapshots.map(s=>[esc(s.id),tag(s.status),s.id.startsWith('cf-')?btn('Delete','delsnap',s.id):''])) +btn('Create snapshot','snapshot')+' '+btn('Fail over database','reboot','database'))
 +card('Alarm thresholds',table(['Alarm','Threshold','Action'],A.alarms.map(a=>[esc(a.name),a.threshold,btn('Edit','threshold',a.name,a.threshold)])))
 +card('Admin activity',table(['Time','From','Action'],A.log.map(l=>[new Date(l[0]).toLocaleString(),esc(l[1]),esc(l[2])])))};
const ask={scale:'New size as min,desired,max',allow:'IP range to allow, for example 203.0.113.5/32',threshold:'New threshold'};
const risky=['refresh','replace','revoke','delsnap','reboot'];
document.addEventListener('click',async e=>{
 const b=e.target.closest('[data-a]'); if(!b)return;
 const {a,id,v}=b.dataset; let value='';
 if(a=='unlock'){token=prompt('Admin token (printed by deploy.sh; any text in demo)')||''; if(!token)return}
 if(ask[a]){value=prompt(ask[a],v); if(value===null)return}
 if(risky.includes(a)&&prompt(`${b.textContent}: type ${id} to confirm`)!==id)return;
 b.disabled=true;
 try{if(a!='unlock'&&a!='reload')note=(await api(a,{id,value})).message; else note=''; A=await api('state')}
 catch(err){note=err.message}
 b.disabled=false; render()});
$('view').insertAdjacentHTML('beforebegin','<input id="find" type="search" placeholder="Filter tables" aria-label="Filter tables" style="width:100%;margin-bottom:18px;padding:11px 16px;border-radius:12px;border:1px solid var(--line);background:var(--glass);color:var(--ink);font:inherit">');
const filter=()=>document.querySelectorAll('#view tr').forEach(r=>{if(r.querySelector('td'))r.hidden=!r.textContent.toLowerCase().includes($('find').value.toLowerCase())});
$('find').oninput=filter;
new MutationObserver(filter).observe($('view'),{childList:true});
render();
