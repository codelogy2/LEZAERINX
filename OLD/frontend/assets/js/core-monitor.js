/* اجرای مانیتور در محدوده مستقل؛ جلوگیری از تداخل نام‌های سراسری با app.js */
(()=>{
const names=['dxf','contour','area','volume','weight','alloy','density','report'],N=8,TAU=Math.PI*2,hands=['parse','close','measure','mix','check','draw'];
const cv=document.getElementById('gd-core-ring');
if(!cv || !cv.getContext || !cv.getContext('2d')){console.error('GoldDesign core monitor: canvas is unavailable.');return;}
const x=cv.getContext('2d'),mk=()=>document.createElement('canvas'),ringC=mk(),glow=mk(),g=glow.getContext('2d');
const still=window.matchMedia('(prefers-reduced-motion: reduce)').matches,rnd=n=>Math.random()*n|0;
let W,H,R,cx,cy,D,rot=0,T=0,lastFrame=0,pulses=[],rays=[],total=0,recent=0,log=[],h2=[],p9=[],flash=Array(N).fill(0),hf=Array(6).fill(0),load=Array(6).fill(1),heat=names.map(()=>Array(30).fill(0)),now=Array(N).fill(0);
function fit(c){const w=Math.max(0,c.clientWidth),h=Math.max(0,c.clientHeight);c.width=Math.round(w*D);c.height=Math.round(h*D);const context=c.getContext('2d');if(context)context.setTransform(D,0,0,D,0,0);return[w,h]}
function size(){D=Math.min(window.devicePixelRatio||1,2);[W,H]=fit(cv);if(W<2||H<2){W=0;return}R=Math.max(58,Math.min(W*.40,H*.40,250,(Math.min(W,H)-52)/2));cx=W/2;cy=H/2;glow.width=Math.max(1,Math.ceil(W/4));glow.height=Math.max(1,Math.ceil(H/4));g.setTransform(.25,0,0,.25,0,0);prerender()}
function prerender(){const S=(R+30)*2;ringC.width=ringC.height=S*D;const c=ringC.getContext('2d');c.setTransform(D,0,0,D,S/2*D,S/2*D);
c.strokeStyle='#39424a';for(const r of[R-20,R+16]){c.beginPath();c.arc(0,0,r,0,TAU);c.stroke()}
for(let k=0;k<300;k++){c.save();c.rotate(k/300*TAU);c.fillStyle=`rgba(215,228,240,${.12+Math.random()*.45})`;let p=R-17;while(p<R+12){const l=1+rnd(6);if(Math.random()<.6)c.fillRect(p,0,l,1.1);p+=l+1}c.restore()}
c.font='7px monospace';c.textAlign='center';names.forEach((n,i)=>{c.save();c.rotate(i/N*TAU+Math.PI/2);c.fillStyle='#050607';c.fillRect(-32,-R-7,64,12);c.fillStyle='#e9edf0';c.fillText(n,0,-R+2);c.restore()})}
const pol=(a,r)=>[cx+Math.cos(a)*r,cy+Math.sin(a)*r];
const src=i=>pol(rot+i/N*TAU,R-22),hub=()=>[cx,cy],hn=j=>pol(-rot*.6+j/6*TAU,R*.5);
function spawn(hot){const a=rnd(N),b=(a+1+rnd(N-1))%N,j=rnd(6);pulses.push({a,b,j,s:0,t:0,v:.022+Math.random()*.018,hot})}
function leg(p){return p.s==0?[src(p.a),hub()]:p.s==1?[hub(),hn(p.j)]:[hn(p.j),src(p.b)]}
function at(A,B,t){const mx=(A[0]+B[0])/2-(B[1]-A[1])*.22,my=(A[1]+B[1])/2+(B[0]-A[0])*.22,u=1-t;return[u*u*A[0]+2*u*t*mx+t*t*B[0],u*u*A[1]+2*u*t*my+t*t*B[1]]}
function line(c,A,B,f,t){c.beginPath();for(let k=0;k<=10;k++)c.lineTo(...at(A,B,f+(t-f)*k/10));c.stroke()}
function dot(p,r,f){x.fillStyle='#050607';x.strokeStyle=`rgba(230,240,250,${.4+f*.6})`;x.lineWidth=1;x.beginPath();x.arc(...p,r+f*3,0,TAU);x.fill();x.stroke()}
function callout(p,a,b,ox,oy){const w=108,bx=Math.max(4,Math.min(W-w-4,p[0]+ox)),by=Math.max(4,Math.min(H-32,p[1]+oy));x.strokeStyle='#6d767d';x.lineWidth=1;x.beginPath();x.moveTo(...p);x.lineTo(bx,by+14);x.stroke();x.fillStyle='rgba(5,6,7,.88)';x.fillRect(bx,by,w,28);x.fillStyle='#fff';x.fillRect(bx,by,2,28);x.textAlign='left';x.font='8px monospace';x.fillText(a,bx+7,by+11);x.fillStyle='#8a939a';x.fillText(b,bx+7,by+22)}
function frame(ts=0){if(!W){requestAnimationFrame(frame);return}const dt=lastFrame?Math.min((ts-lastFrame)/16.667,2):1;lastFrame=ts;T+=dt;if(!still)rot+=.002*dt;
if(pulses.length<70&&Math.random()<.5)spawn();
x.clearRect(0,0,W,H);g.clearRect(0,0,W,H);
x.lineWidth=.6;x.strokeStyle='rgba(170,190,205,.11)';
for(let i=0;i<N;i++)line(x,src(i),hub(),0,1);
for(let j=0;j<6;j++){line(x,hub(),hn(j),0,1);for(let i=0;i<N;i++)line(x,hn(j),src(i),0,1)}
x.globalCompositeOperation=g.globalCompositeOperation='lighter';
pulses.forEach(p=>{p.t+=p.v*dt;const t=Math.min(p.t,1),[A,B]=leg(p);
for(let k=0;k<4;k++){x.strokeStyle=`rgba(225,240,255,${.12+k*.22})`;x.lineWidth=.5+k*.45;line(x,A,B,Math.max(t-.4+k*.1,0),t)}
g.strokeStyle=p.hot?'#fff':'#7fb6e8';g.lineWidth=p.hot?9:6;line(g,A,B,Math.max(t-.25,0),t);
x.fillStyle='#fff';x.beginPath();x.arc(...at(A,B,t),p.hot?2.6:1.7,0,TAU);x.fill();
if(p.t>=1){p.t=0;p.s++;if(p.s==2){hf[p.j]=1;load[p.j]++}
if(p.s==3){flash[p.b]=1;now[p.b]++;total++;recent++;rays.push({a:p.b/N*TAU+(Math.random()-.5)*.6,l:1});log.unshift(names[p.a]+' → '+names[p.b]);log.length=Math.min(log.length,6)}}});
pulses=pulses.filter(p=>p.s<3);
x.drawImage(glow,0,0,W,H);x.drawImage(glow,-5,-5,W+10,H+10);
x.globalCompositeOperation='source-over';
x.save();x.translate(cx,cy);x.rotate(rot);x.drawImage(ringC,-R-30,-R-30,(R+30)*2,(R+30)*2);x.restore();
rays.forEach(r=>{r.l-=.025*dt;const a=r.a+rot,d=(1-r.l)*R*.7;x.strokeStyle=`rgba(220,235,255,${Math.max(r.l,0)*.7})`;x.beginPath();x.moveTo(...pol(a,R+18+d*.4));x.lineTo(...pol(a,R+30+d));x.stroke()});rays=rays.filter(r=>r.l>0);
names.forEach((n,i)=>{dot(src(i),3,flash[i]);flash[i]*=Math.pow(.9,dt)});
hands.forEach((n,j)=>{const p=hn(j);dot(p,5,hf[j]);x.fillStyle='#aab3ba';x.font='8px monospace';x.textAlign='center';x.fillText(n,p[0],p[1]+17);hf[j]*=Math.pow(.9,dt)});
dot(hub(),13,.5+Math.sin(T/15)*.3);x.fillStyle='#fff';x.textAlign='center';x.fillText('core',cx,cy+27);
callout(hub(),'CORE','queued '+pulses.filter(p=>!p.s).length,-135,-75);
const k=Math.floor(T/240)%N;callout(src(k),names[k].toUpperCase(),now[k]+' active',20,22);
requestAnimationFrame(frame)}
cv.onclick=()=>{for(let i=0;i<30;i++)spawn(true)};
new ResizeObserver(()=>requestAnimationFrame(size)).observe(cv.parentElement);window.addEventListener('orientationchange',()=>setTimeout(size,120),{passive:true});size();frame();



/* داده‌های زنده‌ی سخت‌افزار؛ مقادیر فقط از API محلی خوانده می‌شوند. */
(()=>{
 const $=id=>document.getElementById(id),keys=['cpu','gpu','ram'];
 const history={cpu:[],gpu:[],ram:[]},colors={cpu:'#9fd0ff',gpu:'#c9a45c',ram:'#63c7ba'};
 let lastGpu=null,lastError=false,lastThreshold={};
 const status=$('gd-monitor-status');
 function addLog(message,level='info'){
   if(typeof window.goldDesignLog==='function') window.goldDesignLog(message,level);
 }
 function chart(key){
   const canvas=$('gd-'+key).querySelector('canvas'),w=canvas.clientWidth,h=canvas.clientHeight;if(!w||!h)return;
   const dpr=Math.min(devicePixelRatio||1,2);canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
   const ctx=canvas.getContext('2d');ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,w,h);
   ctx.strokeStyle='#20272c';ctx.lineWidth=1;for(const f of [.25,.5,.75]){ctx.beginPath();ctx.moveTo(0,h*f);ctx.lineTo(w,h*f);ctx.stroke()}
   let started=false;ctx.beginPath();history[key].forEach((v,i)=>{if(v===null){started=false;return}const px=w-(history[key].length-1-i)*w/59,py=h-2-v/100*(h-4);if(started)ctx.lineTo(px,py);else{ctx.moveTo(px,py);started=true}});ctx.strokeStyle=colors[key];ctx.lineWidth=1.6;ctx.stroke();
 }
 function updateMetrics(data){
   for(const key of keys){const raw=data[key+'_percent'],valid=Number.isFinite(raw),value=valid?Math.max(0,Math.min(100,raw)):null,card=$('gd-'+key);card.querySelector('strong').textContent=valid?Math.round(value)+'%':'—';history[key].push(value);if(history[key].length>60)history[key].shift();const values=history[key].filter(v=>v!==null);card.querySelector('small').textContent=values.length?'میانگین نمونه‌ها: '+Math.round(values.reduce((a,b)=>a+b,0)/values.length)+'٪':(key==='gpu'?'در دسترس نیست':'داده دریافت نشد');card.classList.toggle('hot',valid&&value>=90);chart(key)}
   $('gd-gpu-temp').textContent=Number.isFinite(data.gpu_temperature_c)?Math.round(data.gpu_temperature_c)+'°C':'—';
   if(data.info){const box=$('gd-system-info');box.replaceChildren();for(const [label,value] of Object.entries(data.info)){const item=document.createElement('div'),dt=document.createElement('dt'),dd=document.createElement('dd');dt.textContent=label;dd.textContent=value;item.append(dt,dd);box.append(item)}}
   const gpu=data.gpu_available?'available':'unavailable';if(lastGpu!==gpu){lastGpu=gpu;addLog(data.gpu_available?'اطلاعات GPU از درایور سیستم دریافت شد.':'آمار GPU در این سیستم یا درایور در دسترس نیست؛ مقدار ساختگی نمایش داده نمی‌شود.',data.gpu_available?'info':'warn')}
   for(const [key,label] of [['cpu','CPU'],['ram','RAM']])if(data[key+'_percent']>=90){const now=Date.now();if(now-(lastThreshold[key]||0)>30000){addLog('مصرف '+label+' بالا است: '+Math.round(data[key+'_percent'])+'٪','warn');lastThreshold[key]=now}}
 }
 async function poll(){try{const response=await fetch('/api/system/metrics',{cache:'no-store'});if(!response.ok)throw new Error('HTTP '+response.status);const data=await response.json();status.textContent='متصل · زنده';status.dataset.state='live';if(lastError){addLog('ارتباط با سرویس پایش سیستم برقرار شد.','info');lastError=false}updateMetrics(data);const seconds=Number(data.uptime_seconds);if(Number.isFinite(seconds))$('gd-uptime').textContent=[seconds/3600,seconds/60%60,seconds%60].map(v=>String(Math.floor(v)).padStart(2,'0')).join(':');}
 catch(error){status.textContent='قطع ارتباط';status.dataset.state='error';status.title=String(error?.message||error);if(!lastError){addLog('دریافت اطلاعات سخت‌افزار ناموفق بود: '+String(error?.message||error),'error');lastError=true}}}
 addLog('پایش سخت‌افزار در گزارش عملیات راه‌اندازی شد.','info');addLog('حلقه مرکزی نمایش شماتیک است؛ سنجه‌های CPU، RAM و GPU از سیستم خوانده می‌شوند.','info');poll();setInterval(poll,1500);
 if(typeof ResizeObserver==='function'){const resize=new ResizeObserver(()=>keys.forEach(chart));resize.observe($('gd-cpu').parentElement)}else{window.addEventListener('resize',()=>keys.forEach(chart),{passive:true})}
})();
})();
