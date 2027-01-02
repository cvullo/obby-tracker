// The map page: the tower in 3D, with the way through it to click on. The jumps and the tower around them come from map.py, or from a scan.
// It only draws when something changed, and everything you picked stays as it is while new fails come in.
(()=>{      // a function, so nothing in here replaces something of the page with the same name
const css=`
#mp{min-height:600px}.mph{margin-bottom:12px}.mph h2{margin:0}
.mpf{display:flex;flex-wrap:wrap;gap:4px;margin:0 0 14px}.mpf button{flex:1 1 66px;max-width:190px;min-width:66px;padding:6px 6px 9px 7px;background:color-mix(in srgb,var(--c) 30%,var(--side));color:var(--ink);text-align:left;line-height:1.25;border-left:5px solid var(--c);box-shadow:inset 0 2px 0 color-mix(in srgb,var(--c) 45%,transparent),inset 0 -3px 0 #0005;overflow:hidden}.mpf button:first-child{flex:1 0 104px}.mpf b,.mpf small{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.mpf small{font-size:12px;color:var(--soft)}
[data-theme=light] .mpf button{background:color-mix(in srgb,var(--c) 22%,#fff)}.mpf button[aria-pressed=true]{background:var(--c)!important;color:var(--i);text-shadow:none;outline:2px solid var(--ink);outline-offset:1px}.mpf button[aria-pressed=true] small{color:inherit}
.mpg{display:grid;grid-template-columns:minmax(0,1fr) 372px;gap:14px;align-items:start}.mpl{min-width:0;position:sticky;top:0}
.mpc{background:linear-gradient(color-mix(in srgb,var(--lift) 55%,var(--side)),var(--side))!important;position:relative;height:clamp(330px,calc(100vh - 372px),760px);background:var(--side);box-shadow:inset 0 2px 0 var(--up),inset 0 -3px 0 var(--down);overflow:hidden}.mpc canvas{position:absolute;inset:0;width:100%;height:100%;display:block;cursor:grab;touch-action:none}.mpc canvas.on{cursor:pointer}.mpc canvas.dr{cursor:grabbing}.mpc canvas:focus-visible{outline-offset:-3px}
.mpt{position:absolute;right:10px;top:10px;display:flex;gap:8px;align-items:center}.mpt .tabs button{padding:4px 11px 5px!important}.mpt>button{padding:4px 11px 7px}
.mpn{display:flex;align-items:center;gap:12px;color:var(--soft);margin:8px 2px 0}.mpn button{padding:3px 12px 6px}
.mps{display:flex;gap:5px;overflow-x:auto;padding:3px 3px 7px;margin:8px -3px 0;overscroll-behavior-x:contain}.mps button{flex:none;position:relative;width:118px;padding:0!important;background:var(--side)!important;box-shadow:none!important;color:var(--ink);text-shadow:none;text-align:left;border-top:4px solid var(--c)}.mps img{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;background:#000}.mps img[data-src]{visibility:hidden}
.mps b{position:absolute;left:0;top:0;min-width:24px;padding:2px 6px;background:var(--side);font:700 14px/18px var(--num);text-align:center}.mps small{display:block;padding:3px 7px 4px;font-size:12px;color:var(--low);white-space:nowrap;overflow:hidden}.mps .h small{background:linear-gradient(90deg,var(--h),color-mix(in srgb,var(--h) 55%,var(--side)));color:var(--hi);font-weight:700;border-bottom:0}.mps button[aria-pressed=true]{outline:3px solid var(--ink);z-index:1}.mps u{position:absolute;right:0;top:0;background:var(--good);color:#06210f;font:700 12px/18px var(--num);padding:1px 6px;text-decoration:none}.mps u.q{background:var(--aj);color:#1c1500}
.mps hr{flex:none;width:2px;border:0;margin:0 3px;background:var(--pl)}
.mpp{margin:0!important;min-width:0}.mpp h3{font-size:21px;margin:0}.slab.mpp>.row:first-child{margin-bottom:0;flex-wrap:nowrap;padding-right:12px;gap:6px}.mpp>.row:first-child .sp+button,.mpp>.row:first-child button{padding:4px 10px 7px}.mpp h4{font:700 16px/1.2 var(--disp);letter-spacing:var(--ls,0);margin:18px 0 7px;color:var(--tink)}
.mpi{display:block;margin:0 -20px;width:calc(100% + 40px);aspect-ratio:16/9;object-fit:cover;background:#000}.mpr{display:flex;gap:8px;align-items:center;margin:9px 0 12px}.mpr input{flex:1;min-width:0;padding:0;margin:0}.mpr button{padding:2px 10px 5px}.mpp .parts{margin:0 0 4px}.mpp .parts>span{min-width:90px;padding:7px 12px 10px}.mpp .parts b{font-size:21px}
.mpw{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:0 10px;margin:5px 0;color:var(--c)}.mpw i{grid-column:1/-1;height:6px;background:var(--side)}.mpw u{display:block;height:100%;background:var(--c)}.mpw b{font-family:var(--num)}.mpp .sub{margin:0;font-size:14px}
.mpo{display:grid!important;grid-template-columns:54px minmax(0,1fr);gap:10px;align-items:center;width:100%;background:none!important;box-shadow:none!important;text-shadow:none!important;color:inherit;text-align:left;padding:6px 0!important;border-bottom:1px solid var(--rule)}.mpo:hover{background:color-mix(in srgb,var(--pl) 26%,transparent)!important;filter:none!important}.mpo small{display:block;color:var(--dim);font-size:13px}.mpo>span:last-child>span{font-size:14px}
.mpk{display:grid;grid-template-columns:1fr 1fr;gap:8px}.mpk .pv{margin:0}.mpk .pv .w{transform:scale(.8);transform-origin:0 0}
.mpd{margin:14px 0 0!important}.mpd>button{display:grid;grid-template-columns:238px minmax(0,1fr);gap:14px;align-items:center;width:100%;background:none!important;box-shadow:none!important;text-shadow:none!important;color:inherit;text-align:left;padding:8px 0!important;border-bottom:1px solid var(--rule)}.mpd>button:last-child{border:0}.mpd>button:hover{background:color-mix(in srgb,var(--pl) 26%,transparent)!important;filter:none!important}.mpd span:first-child{display:grid;grid-template-columns:1fr 1fr;gap:4px}.mpd img{width:100%;aspect-ratio:16/9;object-fit:cover;background:#000;display:block}.mpd img[data-src]{visibility:hidden}.mpd small{color:var(--dim)}.mpd b{display:block}
.mps .pt{opacity:.78}.mps b{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.mp3{display:grid;grid-template-columns:repeat(3,1fr);gap:5px;margin:-3px 0 12px}.mp3 button{padding:0;background:none!important;box-shadow:none!important;color:var(--dim);text-shadow:none;text-align:center}.mp3 img{display:block;width:100%;aspect-ratio:16/9;object-fit:cover;background:#000;outline:1px solid var(--pl)}.mp3 button:hover img{outline:2px solid var(--ink)}.mp3 small{font-size:12px}
.mpm{display:flex;gap:6px;margin:0 0 12px}.mpm input{flex:1}.mpm button{padding:4px 12px 7px}.mph>button{margin-left:6px}
.mpv{position:absolute;left:0;bottom:0;width:62%;background:var(--slab);z-index:3;box-shadow:0 0 0 2px var(--pl),0 0 22px #0009;padding:0 12px 10px}.mpv img{display:block;width:calc(100% + 24px);margin:0 -12px;aspect-ratio:16/9;max-height:calc(clamp(330px,100vh - 372px,760px) - 122px);object-fit:cover;background:#000}.mpq{display:flex;gap:12px;align-items:baseline;justify-content:space-between;padding:6px 0 4px;white-space:nowrap;overflow:hidden}.mpq b{font-size:17px}.mpq span{color:var(--soft);font-size:13px;overflow:hidden;text-overflow:ellipsis}.mpv>input{display:block;width:100%;margin:2px 0 9px;padding:0}.mpv .row{gap:8px;flex-wrap:nowrap}.mpv .row button{padding:4px 11px 7px}.mpv .tabs button{padding:4px 9px 5px!important}.mpv label{display:flex;gap:6px;align-items:center;font-size:13px;white-space:nowrap}
@container(max-width:1000px){.mpv{width:76%}.mpv .row{gap:5px}.mpv label{font-size:12px}.mpv .row button{padding:4px 7px 7px}}@container(max-width:1000px){.mpf b{font-size:13px}.mpf button{min-width:60px;padding:6px 3px 9px 5px;border-left-width:4px}.mpf button:first-child{flex-basis:90px}.mpg{grid-template-columns:minmax(0,1fr) 300px}.mps button{width:104px}}@container(max-width:680px){.mpg{grid-template-columns:minmax(0,1fr)}.mpl{position:static}}
.mpn{flex-wrap:wrap;gap:4px 16px;min-height:31px}
.slab.mpx>.row:first-child{margin-bottom:12px}.mpx h3{font-size:21px;margin:0}.mpx .row button{padding:4px 12px 7px}.mpx p.sub{margin:0 0 12px}.mpx .mpxs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:0 0 16px;padding:0;list-style:none}.mpx svg{display:block;width:100%;height:auto;background:var(--side);margin-bottom:8px}.mpx li{display:grid;grid-template-columns:auto minmax(0,1fr);gap:0 8px;align-content:start;line-height:1.35}.mpx li svg{grid-column:1/-1}.mpx li b{font:700 17px/20px var(--num);color:var(--gl)}[data-theme=light] .mpx li b{color:var(--ink)}
.mpx .mpxr{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px;min-height:38px}.mpxr .t{font:700 28px/1 var(--num);min-width:74px}.mpxr .h{font-weight:700;font-size:19px;color:var(--aj)}.mpxr .h.ok{color:var(--good)}.mpxr small{color:var(--soft);font-size:14px}.mpx.on .mpxs{opacity:.6}
.mpx .xw{fill:var(--pl)}.mpx .xl{fill:none;stroke:var(--plh);stroke-width:2}.mpx .xd{fill:none;stroke:var(--gl);stroke-width:2;stroke-dasharray:3 4}.mpx .xk{fill:var(--gl)}[data-theme=light] .mpx .xw{fill:#a9b4d0}[data-theme=light] .mpx .xl{stroke:#8d99ba}[data-theme=light] .mpx .xd{stroke:#a86400}
@container(max-width:760px){.mpx .mpxs{grid-template-columns:repeat(2,minmax(0,1fr))}}
`;
document.head.append(Object.assign(document.createElement('style'),{textContent:css}));

// what is shown right now. None of this is lost when the page redraws
let D=null,dTw='',dSig='',busy='',bad='',fl=0,sel=-1,top2=false,sx=0,frac=null,more=false,lastH=0,focus_=null,J=[],P=[],flat=false;
const el=(t,c,h='')=>{const x=document.createElement(t);if(c)x.className=c;x.innerHTML=h;return x},set=(x,h)=>{if(x._h===h)return false;x._h=h;x.innerHTML=h;return true},clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const root=el('div'),head=el('div','row mph'),shared_=el('div'),pick_=el('div','mpf'),grid=el('div','mpg'),left=el('div','mpl'),box=el('div','mpc'),cv=el('canvas'),tools=el('div','mpt'),note=el('div','mpn'),strip_=el('div','mps'),panel=el('section','slab mpp'),glitch=el('section','slab mpd'),msg=el('div'),scan_=el('section','slab mpx');
cv.tabIndex=0;cv.setAttribute('role','img');strip_.setAttribute('aria-label','Jumps');pick_.setAttribute('role','group');
box.append(cv,tools);left.append(box,note,strip_,glitch);grid.append(left,panel);root.append(head,shared_,msg,scan_,pick_,grid);scan_.hidden=true;
const g=cv.getContext('2d');

// -- data
const sig_=()=>{const t=T();return [tw,t.views,t.length,t.floors.map(f=>f.start),t.pb.pos,R().length,F().map(f=>f.id+f.weight+f.reasons+(f.clip||'')+f.spot_name)].join('|')};
// while you climb it's only asked for again once in a while, working it out takes the PC a moment
let got=0,later=0;document.addEventListener('visibilitychange',()=>{if(!document.hidden&&view=='map')paint()});
async function fetch_(){const s=sig_(),id=tw;if(busy==s||dSig==s||bad==s)return;if(D&&dTw==id&&(document.hidden||live?.status=='tracking')){const w=45e3-(Date.now()-got);if(document.hidden)return;if(w>0){clearTimeout(later);later=setTimeout(paint,w);return}}got=Date.now();busy=s;bad='';
try{const r=await fetch('/api/map?tower='+encodeURIComponent(id)),d=await r.json();if(busy!=s)return;if(!r.ok||!d.jumps)throw 0;take(d,id,s);if(d.reading)setTimeout(()=>{if(dSig==s){dSig='';if(view=='map')paint()}},15e3)}catch{if(busy!=s)return;bad=s}
busy='';if(view=='map')paint()}
function take(d,id,s){const same=D&&dTw==id,at_=same&&J[sel]?J[sel].at:null;D=d;dTw=id;dSig=s;J=d.jumps;J.forEach(j=>{j.r0=j.reached;j.f0=j.fails});place_();sync();
if(same){sel=at_==null?(J.length?0:-1):J.reduce((b,j,i)=>Math.abs(j.at-at_)<Math.abs(J[b].at-at_)?i:b,0);if(fl&&!J.some(j=>j.floor==fl))fl=0}else{const w=worst(J);sel=J.length?w<0?0:w:-1;fl=floors().length>1&&J[sel]?J[sel].floor:0;frac=null;more=false;sx=-1;walkOff()}
if(!same||!cam.moved)fit();else{scope_();dirty()}}
// new fails and picked reasons are put in right away, without asking again
function sync(){const at_=new Map();J.forEach(j=>{j.f0.forEach(i=>at_.set(i,j));j.fails=[];j.clips=[];j._n=0;delete j._w});const rs=new Map(),gs=new Map(),add=(m,j,r)=>{if(!m.has(j))m.set(j,{});m.get(j)[r]=(m.get(j)[r]||0)+1},top=(m,j)=>Object.entries(m.get(j)||{}).sort((a,b)=>b[1]-a[1]);
F().sort((a,b)=>b.when-a.when).forEach(f=>{let j=at_.get(f.id);if(!j){j=J[near(f.pos)];if(!j)return;j._n++}j.fails.push(f.id);if(f.clip)j.clips.push(f.id);if(f.reasons.length)f.reasons.forEach(r=>add(rs,j,r));else if(f.guess?.length)add(gs,j,f.guess[0][0])});J.forEach(j=>{j.reached=j.r0+j._n;j.reasons=top(rs,j);j.guesses=top(gs,j)})}
const floors=()=>D.floors.filter(f=>J.some(j=>j.floor==f.n)),shown=()=>fl?J.filter(j=>j.floor==fl):J,
near=p=>{let b=-1,m=1e9;J.forEach((j,i)=>{const d=p<j.a?j.a-p:p>=j.b?p-j.b+.001:0;if(d<m)m=d,b=i});return b},
W=j=>j._w??=Math.max(0,...j.fails.map(i=>D1(i)?.weight||0)),score=j=>j.fails.reduce((a,i)=>a+20+(D1(i)?.weight||0),0),
worst=L=>{let b=-1,m=0;L.forEach(j=>{const s=score(j);if(s>m)m=s,b=J.indexOf(j)});return b},
known=p=>D.known.some(([a,b])=>p>=a-.05&&p<=b+.05),odd_=j=>D.odd.some(o=>o.b>=j.a&&o.a<j.b),
pbAt=()=>{const p=T().pb.pos;return p>0&&!wins().length?near(p):-1},jn=j=>j.name||`${j.sure?'Jump':'Part'} ${j.k}`,jf=j=>one(T())||floors().length<2?jn(j):`${fn(T(),j.floor)}, ${j.name||jn(j).toLowerCase()}`,upw=p=>pcn(p)==null?mm(Math.max(0,p))+' up':pf(pcn(p))+(isT(T())?' through':' up');

// where every jump is, in studs with y up. From the scanned tower if there is one, else from keys and turns, else just in order
let geo=null,geoOf='',geoAt=0,prog=null,geoS='',FR=null;
async function getGeo(force){const id=tw;if(!force&&geoOf==id&&Date.now()-geoAt<(geo?prog?.waiting?6e4:36e5:3e4))return;if(geoOf!=id){geo=null;prog=null;geoS=''}geoOf=id;geoAt=Date.now();let x=null;try{const r=await fetch('/api/map/geo?tower='+encodeURIComponent(id));if(r.ok)x=await r.json()}catch{}
if(geoOf!=id||!x)return;const n=JSON.stringify(prog)!=JSON.stringify(x.progress||null);prog=x.progress||null;const B=(x.boxes||[]).filter(o=>o[7]==1),s=JSON.stringify([B,x.path]);if(!(x.path?.length>1)||s==geoS){if(n&&view=='map')paint();return}
// more of it got built: you keep looking at the same thing
geoS=s;geo={walls:B,path:x.path.map(([x,y,z,s])=>[s,x,y,z]).sort((a,b)=>a[0]-b[0])};if(D&&dTw==id){place_();if(cam.moved){scope_();dirty()}else fit();paint()}}
window.mapReload=()=>getGeo(true);
const solid=()=>{if(!geo||geoOf!=dTw||!J.length)return false;const p=geo.path;return p.at(-1)[0]-p[0][0]>.8*(J.at(-1).b-J[0].a)},tall_=()=>!!D&&!isT(S.towers[dTw]);
function place_(){const p=D.path;flat=p.length<2;P=[];FR=null;const own=tall_()&&D.frame?.floors?.length&&!flat;
if(solid()){P=geo.path;J.forEach(j=>{j.p=posAt(j.at);j.known=true});return frame_()}
if(flat){let row=0,c=0,f=J[0]?.floor;J.forEach((j,i)=>{if(i&&(j.floor!=f||++c>7)){row++;c=0;f=j.floor}j.p=[(row%2?7-c:c)*6,row*1.5,row*6.5];j.known=false;P.push([j.at,...j.p])})}
else if(own){P=p;J.forEach(j=>{j.p=posAt(j.at);j.known=known(j.at)})}
else{let i=0;const at=x=>{while(i<p.length-2&&p[i+1][0]<=x)i++;while(i&&p[i][0]>x)i--;const a=p[i],b=p[i+1],k=clamp((x-a[0])/((b[0]-a[0])||1),0,1);return[1,2,3].map(n=>a[n]+(b[n]-a[n])*k)};J.forEach(j=>{j.p=at(j.at);j.known=known(j.at)});P=spread(p)}
if(!J.length)return;const r=n=>{const v=J.map(j=>j.p[n]);return Math.max(...v)-Math.min(...v)},k=own||flat?1:Math.min(1,2.6*Math.max(r(0),r(1),12)/(r(2)||1)),w=([x,y,z])=>[x,z*k,-y];J.forEach(j=>j.p=w(j.p));P=P.map(([s,...v])=>[s,...w(v)]);frame_();if(own&&FR)room()}
// the tower around it: {x0,x1,z0,z1, floors:[[number, bottom, top]]}. From the map, else from a scan, else from how far the path goes. Obbies don't have one
function frame_(){if(!tall_()||!J.length)return;const F=D.floors.length?D.floors:[{n:1,a:0}],B=solid()?geo.walls:[],f=D.frame,min=(v,i)=>v.reduce((a,o)=>Math.min(a,o[i]),1e9),max=(v,i)=>v.reduce((a,o)=>Math.max(a,o[i]),-1e9);
if(!solid()&&!flat&&f?.floors?.length){const inn=(a,b)=>P.reduce((n,p)=>n+(p[3]>=a&&p[3]<=b),0),turn=inn(-f.z1,-f.z0)>=inn(f.z0,f.z1);FR={x0:f.x0,x1:f.x1,z0:turn?-f.z1:f.z0,z1:turn?-f.z0:f.z1,floors:f.floors.map(([a,b],i)=>[F[i]?.n??i+1,a,b])};return}
let x0=min(P,1),x1=max(P,1),z0=min(P,3),z1=max(P,3);if(B.length>3){x0=min(B,0);x1=max(B,3);z0=min(B,2);z1=max(B,5)}else{const s=Math.max(x1-x0,z1-z0,10)*.58,x=(x0+x1)/2,z=(z0+z1)/2;x0=x-s;x1=x+s;z0=z-s;z1=z+s}
const lo=min(P,2),hi=max(P,2),y=F.map((q,i)=>i?posAt(q.a)[1]:lo),n=(hi-lo)/F.length||8;for(let i=1;i<y.length;i++)y[i]=Math.max(y[i],y[i-1]+n*.15);FR={x0,x1,z0,z1,floors:F.map((q,i)=>[q.n,y[i],i+1<y.length?y[i+1]:Math.max(hi+n*.12,y[i]+n*.3)])}}
// in a tower the heights stay, and platforms that would sit in each other move aside inside the walls. As big as fits
function room(){const O=J.map(j=>[...j.p]),n=O.length,W=FR.x1-FR.x0;let Q=O;for(let s=W*.1;s>W*.05;s*=.9){Q=O.map(q=>[...q]);const g=s*1.3,e=s*.6;let any=true;for(let t=0;any&&t<160;t++){any=false;for(let i=0;i<n;i++)for(let k=i+1;k<n;k++){if(Math.abs(Q[k][1]-Q[i][1])>=s*1.15)continue;const x=Q[k][0]-Q[i][0],z=Q[k][2]-Q[i][2],c=Math.abs(x)>=Math.abs(z)?0:2,d=c?z:x,o=g-Math.abs(d);if(o<=.01)continue;any=true;const m=(d<0||!d&&i%2?-1:1)*(o*.5+.02);Q[i][c]-=m;Q[k][c]+=m}
for(const q of Q){q[0]=clamp(q[0],FR.x0+e,FR.x1-e);q[2]=clamp(q[2],FR.z0+e,FR.z1-e)}}if(!any)break}
const mv=Q.map((q,i)=>q.map((v,c)=>v-O[i][c]));let i=0;P=P.map(([s,...v])=>{while(i<n-1&&J[i].at<s)i++;const b=mv[i],l=Math.max(0,i-1),A=J[l].at,k=i&&s<J[i].at?(s-A)/((J[i].at-A)||1):1;return[s,...v.map((x,d)=>x+mv[l][d]+(b[d]-mv[l][d])*k)]});J.forEach((j,i)=>j.p=Q[i])}
// how big they can be before two of them touch
const fits=L=>{let m=1e9;for(let i=0;i<L.length;i++)for(let k=i+1;k<L.length;k++){const a=L[i].p,b=L[k].p;m=Math.min(m,Math.max(Math.abs(a[0]-b[0]),Math.abs(a[2]-b[2]),Math.abs(a[1]-b[1])))}return m*.86};
// the turns and climbs stay, but every jump gets about the same room, or the short ones would sit on top of each other
function spread(p){const n=J.length;if(n<2)return p;const O=J.map(j=>j.p),hd=i=>[O[i][0]-O[i-1][0],O[i][1]-O[i-1][1],O[i][2]-O[i-1][2]],len=O.slice(1).map((_,i)=>Math.hypot(...hd(i+1).slice(0,2))).sort((a,b)=>a-b),m=Math.max(1,len[n-1>>1]),N=[[0,0,0]];let a=0;
for(let i=1;i<n;i++){const[x,y,z]=hd(i),l=Math.hypot(x,y),k=clamp(l,m*.9,m*1.7);if(l>m*.12)a=Math.atan2(y,x);const q=N[i-1];N.push([q[0]+Math.cos(a)*k,q[1]+Math.sin(a)*k,q[2]+clamp(z,-m*.8,m*.8)])}
const far=m*1.05,Q=N.map(q=>[...q]);for(let t=0;t<40;t++){let any=false;for(let i=0;i<n;i++)for(let k=i+1;k<n;k++){const dz=Q[k][2]-Q[i][2];if(Math.abs(dz)>far)continue;let x=Q[k][0]-Q[i][0],y=Q[k][1]-Q[i][1],d=Math.hypot(x,y);const w=Math.sqrt(far*far-dz*dz);if(d>=w*.97)continue;any=true;if(d<.01){x=Math.cos(i*2.4);y=Math.sin(i*2.4);d=1}const f=(w-Math.min(d,w))/d*.5/(1+t*.02);Q[i][0]-=x*f*.5;Q[i][1]-=y*f*.5;Q[k][0]+=x*f*.5;Q[k][1]+=y*f*.5}if(!any)break}
const mv=Q.map((q,i)=>q.map((v,c)=>v-O[i][c]));let i=0;const o=p.map(([s,...v])=>{while(i<n-1&&J[i].at<s)i++;const b=mv[i],c=mv[Math.max(0,i-1)],A=J[Math.max(0,i-1)].at,k=i&&s<J[i].at?(s-A)/((J[i].at-A)||1):1;return[s,...v.map((x,d)=>x+c[d]+(b[d]-c[d])*k)]});J.forEach((j,i)=>j.p=Q[i]);return o}
const posAt=p=>{let a=0,b=P.length-1;while(a<b){const m=(a+b)>>1;P[m][0]<p?a=m+1:b=m}const B=P[a],A=P[Math.max(0,a-1)],k=clamp((p-A[0])/((B[0]-A[0])||1),0,1);return[1,2,3].map(n=>A[n]+(B[n]-A[n])*k)};
const floorAt=p=>{let n=D.floors[0]?.n||1;for(const f of D.floors)if(f.a<=p+.01)n=f.n;return n};

// -- camera: looks at x,y,z from d studs away, turned by yaw and el up
const cam={yaw:.62,el:.42,d:100,x:0,y:0,z:0,dim:0,moved:false};let vw=0,vh=0,size=4,pts_=[],ext=null,anim=null,raf=0,B_=null;
const fov=()=>top2?.06:.36,foc=()=>vh/2/Math.tan(fov());
function basis(){const c=Math.cos(cam.yaw),s=Math.sin(cam.yaw),C=Math.cos(cam.el),S=Math.sin(cam.el),b=[s*C,S,c*C];return B_={r:[c,0,-s],u:[-s*S,C,-c*S],b,e:[cam.x+b[0]*cam.d,cam.y+b[1]*cam.d,cam.z+b[2]*cam.d],f:foc()}}
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2],proj=p=>{const q=[p[0]-B_.e[0],p[1]-B_.e[1],p[2]-B_.e[2]],w=-dot(q,B_.b);return w<.5?[-1e4,-1e4,w]:[vw/2+dot(q,B_.r)/w*B_.f,vh/2-dot(q,B_.u)/w*B_.f,w]};
const shift=(dx,dy)=>{basis();const k=cam.d/B_.f;[cam.x,cam.y,cam.z]=[cam.x,cam.y,cam.z].map((v,i)=>v-B_.r[i]*dx*k+B_.u[i]*dy*k)};
function dirty(){if(!raf&&cv.isConnected)raf=requestAnimationFrame(frame)}
function glide(to,ms=420){const a={};for(const k in to)a[k]=cam[k];anim={a,to,t0:performance.now(),ms};dirty()}
function zoom(k,x=vw/2,y=vh/2){anim=null;const d=clamp(cam.d/k,size*3*.36/fov(),(ext?ext.r*9:900)*.36/fov());k=cam.d/d;shift((vw/2-x)*(1-1/k),(vh/2-y)*(1-1/k));cam.d=d;cam.moved=true;dirty()}
// what's shown: the floor you picked is one slice of the height
function scope_(){const L=shown();pts_=[];ext=null;if(!L.length)return;const a=L[0].a-.5,b=L.at(-1).b,q=P.filter(p=>p[0]>=a&&p[0]<=b+.1),st=Math.max(1,Math.ceil(q.length/1600));pts_=q.filter((_,i)=>i%st==0||i==q.length-1);
const d=[];for(let i=1;i<L.length;i++)d.push(Math.hypot(L[i].p[0]-L[i-1].p[0],L[i].p[2]-L[i-1].p[2]));d.sort((x,y)=>x-y);size=clamp((d[d.length>>1]||6)*.5,.5,12);if(FR){const w=FR.x1-FR.x0;size=w*.1}if(!solid())size=Math.max(.5,Math.min(size,fits(L)));
const Y=FR?.floors.filter(f=>!fl||f[0]==fl),A=[...L.map(j=>j.p),...pts_.map(p=>p.slice(1))];if(Y?.length)A.push([FR.x0,Y[0][1]-size*.6,FR.z0],[FR.x1,Y.at(-1)[2]-size*.5,FR.z1]);const pad=Y?.length?0:size,lo=[0,1,2].map(n=>Math.min(...A.map(p=>p[n]))-pad),hi=[0,1,2].map(n=>Math.max(...A.map(p=>p[n]))+pad);setBoxes();setLine();
ext={lo,hi,r:Math.hypot(hi[0]-lo[0],hi[1]-lo[1],hi[2]-lo[2])/2}}
// the whole part in view
function fit(soft){const first=!cam.ok||!soft;cam.moved=false;scope_();if(!vw||!ext)return dirty();const c={yaw:top2?0:.62,el:top2?Math.PI/2:fl||one(T())?.5:.24,dim:0,x:(ext.lo[0]+ext.hi[0])/2,y:(ext.lo[1]+ext.hi[1])/2,z:(ext.lo[2]+ext.hi[2])/2},keep={...cam};Object.assign(cam,c);basis();const t=Math.tan(fov()),as=vw/vh;let d=1;
const A=FR?[0,1,2,3,4,5,6,7].map(i=>[0,1,2].map(n=>i>>n&1?ext.hi[n]:ext.lo[n])):[...shown().map(j=>j.p),...pts_.map(p=>p.slice(1))],pad=FR?0:size;for(const v of A){const q=v.map((v,n)=>v-[cam.x,cam.y,cam.z][n]),z=pad+dot(q,B_.b);d=Math.max(d,z+Math.abs(dot(q,B_.r))/(t*as),z+Math.abs(dot(q,B_.u))/t)}c.d=d*(FR?1.03:1.07);
if(first){anim=null;cam.d=c.d;cam.ok=true}else{Object.assign(cam,keep);const k=Math.round((cam.yaw-c.yaw)/(2*Math.PI));cam.yaw-=k*2*Math.PI;glide(c)}dirty()}
const near_=()=>(fl||!FR?size*11:size*8)/2/Math.tan(fov());
function seek(){const j=J[sel];if(!j||!vw||fl&&j.floor!=fl)return;cam.moved=true;glide({x:j.p[0],y:j.p[1],z:j.p[2],d:Math.min(cam.d,near_()),dim:1})}

// -- drawing. The blocks are drawn by the graphics card, the line too. Markers go on top
const gc=document.createElement('canvas');gc.setAttribute('aria-hidden','true');box.prepend(gc);let G=null;
const VS=`#version 300 es
precision highp float;precision highp int;
layout(location=0)in vec3 lo;layout(location=1)in vec3 hi;layout(location=2)in uvec4 c;
uniform vec3 E,R,U,K;uniform vec2 S,N;uniform float F,Q,Z;uniform int pass_;
out vec3 p;flat out vec3 a,b,n,col;flat out float al;
float fd(float s){return smoothstep(0.,.2,s/Q);}
void main(){gl_Position=vec4(2.,2.,2.,1.);a=lo;b=hi;
int ax=gl_VertexID/6,v=gl_VertexID%6;vec2 q=vec2(v==1||v==2||v==4,v==2||v==4||v==5);vec3 m=(a+b)*.5;bool up=E[ax]>m[ax];if(up?E[ax]<=b[ax]:E[ax]>=a[ax])return;
n=vec3(0.);n[ax]=up?1.:-1.;p=ax==0?vec3(up?b.x:a.x,mix(a.yz,b.yz,q)):ax==1?vec3(mix(a.x,b.x,q.x),up?b.y:a.y,mix(a.z,b.z,q.y)):vec3(mix(a.xy,b.xy,q),up?b.z:a.z);
uint f=c.a;float x=max((f&1u)>0u?fd(E.x-hi.x):0.,(f&2u)>0u?fd(lo.x-E.x):0.),y=max((f&4u)>0u?fd(E.z-hi.z):0.,(f&8u)>0u?fd(lo.z-E.z):0.),k=(f&64u)>0u?mix(min(x,y),max(x,y),Z):max(x,y);
if((f&16u)>0u)k=max(k,fd(E.y-hi.y)*.94);if((f&32u)>0u)k=max(k,fd(lo.y-E.y));
al=mix(1.,.07,k);if((pass_==1)==(al>.995))return;col=vec3(c.rgb)/255.;vec3 w=p-E;float z=-dot(w,K);gl_Position=vec4(dot(w,R)*F/S.x,dot(w,U)*F/S.y,(N.y+N.x)/(N.y-N.x)*z-2.*N.y*N.x/(N.y-N.x),z);}`,
FS=`#version 300 es
precision highp float;
in vec3 p;flat in vec3 a,b,n,col;flat in float al;uniform vec3 T,bg;uniform float dim,rad,st;out vec4 o;
void main(){vec3 d=min(p-a,b-p)+abs(n)*1e5,w=fwidth(p),s=b-a+abs(n)*1e5;float px=max(max(w.x,w.y),w.z),e=min(d.x,min(d.y,d.z)),th=min(s.x,min(s.y,s.z));
float l=n.y>.5?1.03:n.y<-.5?.5:n.x>.5?.84:n.x<-.5?.7:n.z>.5?.77:.64;
if(abs(n.y)<.5)l*=.93+.07*clamp((p.y-a.y)/6.,0.,1.);
float ln=(1.-smoothstep(max(.07*st,px*.6),max(.16*st,px*1.7),e))*clamp(th/(px*7.)-.3,0.,1.);
vec3 c=col*l;c=n.y>.5?mix(c,c*.55+.3,ln*.45):mix(c,c*.55,ln*.6);
if(n.y>.5&&th>.9*st){vec2 u=(fract(p.xz/st)-.5);float r=length(u),f=1.-smoothstep(.05,.17,px/st),y=max(px/st,.02);float ds=1.-smoothstep(.29-y,.29+y,r),sh=(1.-smoothstep(.34-y,.34+y,length(u-vec2(.04,.07))))*(1.-ds);c*=1.+f*(ds*.07-sh*.2);}
c=mix(c,bg,dim*.45*smoothstep(rad,rad*2.4,distance(p,T)));float A=al<.995?min(1.,al+ln*.07):1.;o=vec4(c*A,A);}`,
VL=`#version 300 es
precision highp float;layout(location=0)in vec3 a;layout(location=1)in vec3 b;layout(location=2)in vec4 c;uniform vec3 E,R,U,K;uniform vec2 S,N;uniform float F,wd;out vec4 k;out float t;
vec3 vw(vec3 p){vec3 w=p-E;return vec3(dot(w,R),dot(w,U),-dot(w,K));}
void main(){vec3 A=vw(a),B=vw(b);float nz=N.x+.01;gl_Position=vec4(2.,2.,2.,1.);if(A.z<nz&&B.z<nz)return;if(A.z<nz)A=mix(B,A,(B.z-nz)/(B.z-A.z));if(B.z<nz)B=mix(A,B,(A.z-nz)/(A.z-B.z));
vec2 x=A.xy/A.z*F,y=B.xy/B.z*F,d=y-x;float L=length(d);d=L<.001?vec2(1.,0.):d/L;bool e=gl_VertexID>1;float s=gl_VertexID%2==0?-1.:1.;vec2 q=(e?y+d*wd*.3:x-d*wd*.3)+vec2(-d.y,d.x)*s*wd*.5;float z=(e?B.z:A.z)*.998;k=c;t=e?L:0.;gl_Position=vec4(q/S*z,(N.y+N.x)/(N.y-N.x)*z-2.*N.y*N.x/(N.y-N.x),z);}`,
FL=`#version 300 es
precision highp float;in vec4 k;in float t;uniform float al;out vec4 o;void main(){float A=al*(k.a>.5?1.:.6);o=vec4(k.rgb*A,A);}`;
function start(){const x=gc.getContext('webgl2',{antialias:true,alpha:true,powerPreference:'low-power'});if(!x)return null;const mk=(v,f)=>{const p=x.createProgram();for(const[t,s]of[[x.VERTEX_SHADER,v],[x.FRAGMENT_SHADER,f]]){const h=x.createShader(t);x.shaderSource(h,s);x.compileShader(h);if(!x.getShaderParameter(h,x.COMPILE_STATUS)&&!x.isContextLost())console.error(x.getShaderInfoLog(h));x.attachShader(p,h)}x.linkProgram(p);const u={};return{p,u:n=>n in u?u[n]:u[n]=x.getUniformLocation(p,n)}};
return{x,box:mk(VS,FS),line:mk(VL,FL),bb:x.createBuffer(),lb:x.createBuffer(),wb:x.createBuffer(),n:0,ln:0}}
gc.addEventListener('webglcontextlost',v=>{v.preventDefault();G=null});gc.addEventListener('webglcontextrestored',()=>{G=start();if(D){scope_();dirty()}});
const pack=L=>{const b=new ArrayBuffer(L.length*28),f=new Float32Array(b),u=new Uint8Array(b);L.forEach((o,i)=>{for(let n=0;n<6;n++)f[i*7+n]=o[n];u.set([o[6][0],o[6][1],o[6][2],o[7]],i*28+24)});return b};
// the platforms, and the tower around them. The number behind a wall's color says when it turns see-through: 1 2 4 8 with you outside of that side, 16 with you above it, 32 with you below, 64 only if both sides say so
function setBoxes(){G??=start();if(!G)return;const x=G.x;colors();fcKey();const s=size/2,L=shown().map(j=>{const[a,y,c]=j.p,k=s*(j.sure?1:.78);return[a-k,y-s*.5,c-k,a+k,y,c+k,FR?C.light?mix(fcl(j.floor),[0,0,0],j.sure||!fl?.12:0):mix(fcl(j.floor),[255,255,255],j.sure||!fl?.5:.28):mix(fcl(j.floor),C.back,j.sure?0:.35),0]});
if(FR){const{x0,x1,z0,z1}=FR,t=Math.max(.3,(x1-x0)*.018),q=t*2.1,F=FR.floors.filter(f=>!fl||f[0]==fl),off=size*.5;F.forEach(([n,a,b],i)=>{a-=off;b-=off;const c=fcl(n),W=mix(c,C.back,C.light?.35:.42),K=mix(W,[0,0,0],C.light?.22:.4),r=Math.min(t*1.6,(b-a)*.2),e=t*.45,add=(...o)=>L.push(o);
add(x0,a-t*.6,z0,x1,a,z1,mix(W,[0,0,0],.18),(i?16:0)|32);
add(x1,a,z0,x1+t,b-r,z1,W,1);add(x0-t,a,z0,x0,b-r,z1,W,2);add(x0,a,z1,x1,b-r,z1+t,W,4);add(x0,a,z0-t,x1,b-r,z0,W,8);
add(x1,b-r,z0,x1+t+e,b,z1,K,1);add(x0-t-e,b-r,z0,x0,b,z1,K,2);add(x0,b-r,z1,x1,b,z1+t+e,K,4);add(x0,b-r,z0-t-e,x1,b,z0,K,8);
for(const u of[0,1])for(const v of[0,1])add(u?x1:x0-q,a,v?z1:z0-q,u?x1+q:x0,b,v?z1+q:z0,K,(u?1:2)|(v?4:8)|64)})}
x.bindBuffer(x.ARRAY_BUFFER,G.bb);x.bufferData(x.ARRAY_BUFFER,pack(L),x.STATIC_DRAW);G.n=L.length}
function setLine(){if(!G)return;const x=G.x;colors();fcKey();const up=size*.06,L=[];for(let i=1;i<pts_.length;i++){const a=pts_[i-1],b=pts_[i],m=(a[0]+b[0])/2,k=!fl||solid()||!flat&&known(m);if(!k&&i%2)continue;L.push([a[1],a[2]+up,a[3],b[1],b[2]+up,b[3],FR?C.light?[20,24,40]:[255,255,255]:mix(fcl(floorAt(m)),C.light?[0,0,0]:[255,255,255],.35),k?255:0])}x.bindBuffer(x.ARRAY_BUFFER,G.lb);x.bufferData(x.ARRAY_BUFFER,pack(L),x.STATIC_DRAW);G.ln=L.length}
const hex=h=>{h=h.trim().replace('#','');if(h.length==3)h=[...h].map(c=>c+c).join('');return[0,2,4].map(i=>parseInt(h.slice(i,i+2),16)||0)},mix=(a,b,k)=>a.map((v,i)=>v+(b[i]-v)*k),rgb_=(c,a=1)=>`rgba(${c.map(Math.round)},${a})`,lumi=c=>c[0]*.3+c[1]*.59+c[2]*.11;
let C={},cTh='',fc={},last='',hov=-1,marks=[],line_=[],nums=[];function colors(){const k=document.documentElement.dataset.theme;if(k==cTh)return false;cTh=k;const s=getComputedStyle(document.documentElement);for(const n of['bg','side','panel','line','ink','dim','good','aj','lift'])C[n]=hex(s.getPropertyValue('--'+n));C.light=k=='light';C.back=mix(C.side,C.bg,.35);fc={};return true}
const fcKey=()=>{const k=tw+cTh+T().floors.map(f=>f.color);if(last==k)return false;last=k;fc={};return true};
const fcl=n=>fc[n]??=(()=>{let c=hex(hexOf(T(),n));const b=lumi(C.back);for(let i=0;i<12&&Math.abs(lumi(c)-b)<(C.light?45:38);i++)c=C.light?mix(c,[0,0,0],.1):Math.max(...c)<40?mix(c,[255,255,255],.2):Math.max(...c)<235?c.map(v=>Math.min(255,v*1.13+2)):mix(c,[255,255,255],.07);return c})();
function setView(p){const x=G.x,u=p.u,s=ext?.r||100,far=cam.d+s*4+50,nr=Math.max(.4,Math.min(cam.d*.05,4));x.useProgram(p.p);x.uniform3fv(u('E'),B_.e);x.uniform3fv(u('R'),B_.r);x.uniform3fv(u('U'),B_.u);x.uniform3fv(u('K'),B_.b);x.uniform2f(u('S'),vw/2,vh/2);x.uniform2f(u('N'),Math.max(nr,top2?cam.d-s*3:0),far);x.uniform1f(u('F'),B_.f)}
function bind(b,first=0,int=true){const x=G.x;x.bindBuffer(x.ARRAY_BUFFER,b);for(let i=0;i<3;i++){x.enableVertexAttribArray(i);x.vertexAttribDivisor(i,1)}x.vertexAttribPointer(0,3,x.FLOAT,false,28,first*28);x.vertexAttribPointer(1,3,x.FLOAT,false,28,first*28+12);int?x.vertexAttribIPointer(2,4,x.UNSIGNED_BYTE,28,first*28+24):x.vertexAttribPointer(2,4,x.UNSIGNED_BYTE,true,28,first*28+24)}
function frame(now){raf=0;if(!D||!cv.isConnected||!vw)return;
if(anim){const k=clamp((now-anim.t0)/anim.ms,0,1),q=k*k*(3-2*k);for(const n in anim.to)cam[n]=anim.a[n]+(anim.to[n]-anim.a[n])*q;if(k<1)raf=requestAnimationFrame(frame);else anim=null}
if(colors()|fcKey()){setBoxes();setLine()}const t=T(),dpr=Math.min(2,devicePixelRatio||1),bw=Math.round(vw*dpr),bh=Math.round(vh*dpr);for(const c of[cv,gc])if(c.width!=bw||c.height!=bh){c.width=bw;c.height=bh}basis();const L=shown();
if(G&&!G.x.isContextLost()){const x=G.x;x.viewport(0,0,bw,bh);x.clearColor(0,0,0,0);x.clear(x.COLOR_BUFFER_BIT|x.DEPTH_BUFFER_BIT);if(L.length&&G.n){x.enable(x.DEPTH_TEST);x.depthFunc(x.LEQUAL);x.depthMask(true);x.disable(x.BLEND);setView(G.box);const u=G.box.u;x.uniform3f(u('T'),cam.x,cam.y,cam.z);x.uniform1f(u('Q'),top2?cam.d*.2:cam.d);x.uniform1f(u('dim'),walk?0:cam.dim*(FR?.5:1));x.uniform1f(u('Z'),walk?1:cam.dim);x.uniform1f(u('rad'),size*4);x.uniform1f(u('st'),size/4);x.uniform3fv(u('bg'),C.back.map(v=>v/255));
const run=ps=>{bind(G.bb);x.uniform1i(u('pass_'),ps);x.drawArraysInstanced(x.TRIANGLES,0,18,G.n)};run(0);
if(walk){const[a,y,c]=posAt(walk.p),k=size/5,m=C.good,o=[[-1,0,-.5,-.05,2,.5,mix(m,[0,0,0],.45)],[.05,0,-.5,1,2,.5,mix(m,[0,0,0],.45)],[-1,2,-.5,1,4,.5,m],[-2,2,-.5,-1.05,4,.5,[245,205,80]],[1.05,2,-.5,2,4,.5,[245,205,80]],[-.6,4,-.6,.6,5.2,.6,[245,205,80]]].map(([a0,b0,c0,a1,b1,c1,q])=>[a+a0*k,y+b0*k,c+c0*k,a+a1*k,y+b1*k,c+c1*k,q,0]);x.bindBuffer(x.ARRAY_BUFFER,G.wb);x.bufferData(x.ARRAY_BUFFER,pack(o),x.DYNAMIC_DRAW);bind(G.wb);x.uniform1i(u('pass_'),0);x.drawArraysInstanced(x.TRIANGLES,0,18,o.length)}
x.enable(x.BLEND);x.blendFunc(x.ONE,x.ONE_MINUS_SRC_ALPHA);x.depthMask(false);
// the line: clear where you can see it, faint behind something
if(G.ln){setView(G.line);const l=G.line.u;bind(G.lb,0,false);x.uniform1f(l('wd'),FR&&!fl&&cam.dim<.5?clamp((FR.x1-FR.x0)*B_.f/cam.d/24,2.4,4):3);x.uniform1f(l('al'),.95);x.drawArraysInstanced(x.TRIANGLE_STRIP,0,4,G.ln);x.depthFunc(x.GREATER);x.uniform1f(l('al'),.2);x.drawArraysInstanced(x.TRIANGLE_STRIP,0,4,G.ln);x.depthFunc(x.LEQUAL);x.useProgram(G.box.p)}
run(1);x.depthMask(true)}}
g.setTransform(dpr,0,0,dpr,0,0);g.clearRect(0,0,vw,vh);g.textAlign='center';g.textBaseline='middle';marks=[];line_=[];nums=[];if(!L.length){g.fillStyle=rgb_(C.dim);g.font='15px Ubuntu,sans-serif';g.fillText('No jumps learned here yet',vw/2,vh/2);return}
line_=pts_.map(p=>[p[0],...proj(p.slice(1))]);if(!G){g.strokeStyle=rgb_(C.dim);g.lineWidth=2;g.beginPath();line_.forEach((q,i)=>i?g.lineTo(q[1],q[2]):g.moveTo(q[1],q[2]));g.stroke()}
if(FR&&!fl&&!top2&&!walk&&cam.dim<.5){g.font='700 16px Ubuntu,sans-serif';FR.floors.forEach(([n,a,b])=>{const c=[[FR.x0,FR.z0],[FR.x1,FR.z0],[FR.x0,FR.z1],[FR.x1,FR.z1]].map(([x,z])=>[proj([x,a,z]),proj([x,b,z])]).sort((p,q)=>q[0][0]-p[0][0])[0];if(Math.abs(c[0][1]-c[1][1])<15||c[0][2]<1)return;const x=Math.max(c[0][0],c[1][0])+22,y=(c[0][1]+c[1][1])/2;g.fillStyle=rgb_(mix(fcl(n),C.ink,C.light?.35:.2));g.fillText(n,x,y);nums.push([n,x,y])})}
const S_=J[sel],H=J[hov];L.forEach(j=>{if(!j.fails.length&&j!=S_&&j!=H)return;const q=proj(j.p),r=j.fails.length?Math.min(10,3.2+1.5*Math.sqrt(j.fails.length)):4;marks.push([j,q,r])});marks.sort((a,b)=>(a[0]==S_)-(b[0]==S_)||b[1][2]-a[1][2]);
for(const[j,q,r]of marks){const w=W(j)||1,on=j==S_;g.beginPath();g.arc(q[0],q[1],on?r+1.5:r,0,7);g.fillStyle=j.fails.length?col(w):rgb_(fcl(j.floor));g.fill();g.lineWidth=on?3:1.5;g.strokeStyle=on?rgb_(C.ink):w>165?edge(w):'rgba(0,0,0,.6)';g.stroke()}
for(const[j,q,r]of marks)if(!walk&&(j==S_||j==H)){const c=fcl(j.floor),n=j.name||''+j.k;g.font='700 14px Ubuntu,sans-serif';const w=g.measureText(n).width+14,x=clamp(q[0],w/2+4,vw-w/2-4),y=q[1]-r-20;g.fillStyle=rgb_(C.ink);g.fillRect(x-w/2-2,y-13,w+4,26);g.fillStyle=rgb_(c);g.fillRect(x-w/2,y-11,w,22);g.fillStyle=lumi(c)>140?'#111':'#fff';g.fillText(n,x,y+.5)}}

// -- mouse and keys
const atM=v=>{const r=cv.getBoundingClientRect();return[v.clientX-r.left,v.clientY-r.top]},
// the closest marker, else the closest bit of the line
hit_=(x,y)=>{let b=-1,m=1;for(const[j,q,r]of marks){const d=Math.hypot(x-q[0],y-q[1])/(r+5);if(d<m)m=d,b=J.indexOf(j)}if(b>=0)return b;let n=13,p=null;for(let i=1;i<line_.length;i++){const[s0,ax,ay]=line_[i-1],[s1,bx,by]=line_[i],dx=bx-ax,dy=by-ay,k=clamp(((x-ax)*dx+(y-ay)*dy)/((dx*dx+dy*dy)||1),0,1),d=Math.hypot(ax+dx*k-x,ay+dy*k-y);if(d<n)n=d,p=s0+(s1-s0)*k}
if(p!=null)return near(p);if(B_)for(const j of shown()){const q=proj(j.p),d=Math.hypot(x-q[0],y-q[1])/(size*.6*B_.f/q[2]);if(d<1&&d<(m||1))m=d,b=J.indexOf(j)}return b};
const num_=(x,y)=>nums.find(n=>Math.abs(n[1]-x)<16&&Math.abs(n[2]-y)<12&&J.some(j=>j.floor==n[0]))?.[0]||0;
function hover(i,n){cv.classList.toggle('on',i>=0||!!n);if(i!=hov){hov=i;dirty()}}
let dr=null;
cv.addEventListener('pointerdown',v=>{if(v.button>2)return;const[x,y]=atM(v);anim=null;dr={x,y,x0:x,y0:y,go:false,pan:v.button!=0||v.shiftKey||top2};cv.setPointerCapture(v.pointerId)});
cv.addEventListener('pointermove',v=>{const[x,y]=atM(v);if(!dr)return hover(hit_(x,y),num_(x,y));if(!dr.go){if(Math.hypot(x-dr.x0,y-dr.y0)<4)return;dr.go=true;hover(-1);cv.classList.add('dr');cam.moved=true}
if(dr.pan)shift(x-dr.x,y-dr.y);else{cam.yaw-=(x-dr.x)*.0075;cam.el=clamp(cam.el+(y-dr.y)*.006,-.5,1.55)}dr.x=x;dr.y=y;dirty()});
const end_=v=>{const d=dr;dr=null;cv.classList.remove('dr');if(d&&!d.go&&v.type=='pointerup'&&v.button==0){const i=hit_(d.x0,d.y0),n=num_(d.x0,d.y0);if(n)floor_(n);else if(i>=0){choose(i,!walk);if(walk)go_(Math.max(0,J[i].at-.4))}}};cv.addEventListener('pointerup',end_);cv.addEventListener('pointercancel',end_);
cv.addEventListener('pointerleave',()=>hover(-1));cv.addEventListener('contextmenu',v=>v.preventDefault());cv.addEventListener('dblclick',v=>{const[x,y]=atM(v);if(hit_(x,y)<0)fit(1)});
cv.addEventListener('wheel',v=>{v.preventDefault();const[x,y]=atM(v);zoom(Math.exp(-clamp(v.deltaY*(v.deltaMode?30:1),-240,240)*.0016),x,y);hover(-1)},{passive:false});
cv.addEventListener('keydown',v=>{const k={'+':1.25,'=':1.25,'-':.8}[v.key];if(k&&!v.ctrlKey&&!v.metaKey){zoom(k);v.preventDefault()}});
document.addEventListener('keydown',v=>{if(view=='map'&&root.isConnected&&!DL.open&&!v.ctrlKey&&!v.altKey&&!v.metaKey&&!/INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName)&&(v.key=='ArrowLeft'||v.key=='ArrowRight')){step(v.key=='ArrowLeft'?-1:1);v.preventDefault()}
else if(walk&&view=='map'&&!DL.open&&!/TEXTAREA|BUTTON/.test(document.activeElement?.tagName)&&document.activeElement?.type!='text'){if(v.key==' '){play_();v.preventDefault()}else if(v.key=='Escape')walkOff()}});
strip_.addEventListener('wheel',v=>{if(v.shiftKey||v.ctrlKey||!v.deltaY)return;const m=strip_.scrollWidth-strip_.clientWidth,x=strip_.scrollLeft;if(v.deltaY<0?x>0:x<m-1){strip_.scrollLeft=x+v.deltaY*(v.deltaMode?30:1);v.preventDefault()}},{passive:false});
strip_.addEventListener('scroll',()=>{if(strip_.isConnected)sx=strip_.scrollLeft});
new ResizeObserver(()=>{const w=box.clientWidth,h=box.clientHeight;if(!w||w==vw&&h==vh)return;const ow=vw,oh=vh;vw=w;vh=h;if(!D)return;if(cam.moved&&ow&&Math.abs(w-ow)<ow*.15)dirty();else fit()}).observe(box);
new MutationObserver(dirty).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
let dq=null;const dprW=()=>{dq?.removeEventListener('change',dprW);dq=matchMedia(`(resolution:${devicePixelRatio}dppx)`);dq.addEventListener('change',dprW);dirty()};dprW();document.fonts?.ready.then(dirty);

// -- walk through: the pictures one after the other, with a little you on the path. Only runs while it plays
const big=el('div','mpv');big.hidden=true;box.append(big);let walk=null,stopF=true,spd=1;const kept=new Map(),get_=u=>{let i=kept.get(u);if(!i){i=new Image();i.src=u;kept.set(u,i);if(kept.size>30)kept.delete(kept.keys().next().value)}return i},step_=p=>Math.round(Math.max(0,p)*5)/5,
ends=()=>{const L=shown();return[Math.max(0,L[0]?.a||0),Math.max(.1,(L.at(-1)?.b||1)-.05)]};
function walkOn(){const j=J[sel];if(!j)return;const[a,b]=ends();walk={p:clamp(j.at-.9,a,b),on:true,from:j,say:'',t:performance.now()};hover(-1);walkUI();tick()}
function walkOff(){if(!walk)return;clearTimeout(walk.h);walk=null;big.hidden=true;big._h='';kept.clear();seek()}
function walkUI(){if(!walk)return;const[a,b]=ends(),j=J[near(walk.p)];big.hidden=false;
if(set(big,`<img alt=""><div class="mpq"><b></b><span></span></div><input type="range" id="mpws" min="${a}" max="${b}" step="0.1" aria-label="Where in the climb"><div class="row"><button data-mpplay="1" class="go"></button><div class="tabs" role="group" aria-label="Speed">${[.5,1,2].map(k=>`<button data-mpspd="${k}">${k}x</button>`).join('')}</div><label><input type="checkbox" id="mpstop"> Stop where I fail</label><span class="sp"></span><button data-mpwx="1">Close</button></div>`))walk.u='';
big.querySelector('[data-mpplay]').textContent=walk.on?'Pause':'Play';big.querySelectorAll('[data-mpspd]').forEach(x=>x.setAttribute('aria-pressed',+x.dataset.mpspd==spd));big.querySelector('#mpstop').checked=stopF;if(document.activeElement!=big.querySelector('#mpws')||walk.on)big.querySelector('#mpws').value=walk.p;
big.querySelector('.mpq b').textContent=jf(j);big.querySelector('.mpq span').textContent=walk.say||upw(walk.p);
const u=pic(step_(walk.p));if(walk.u!=u){walk.u=u;const i=get_(u),put_=()=>{if(walk?.u==u)big.querySelector('img').src=u};i.complete?put_():i.addEventListener('load',put_,{once:true});for(let k=1;k<7;k++){const n=walk.p+k*.2*Math.max(1,spd);if(walk.on&&n<=b)get_(pic(step_(n)))}}
// the middle of what's left of the map stays on you
anim=null;const w=big.offsetWidth,tx=w>vw*.8?vw/2:w+(vw-w)/2,ty=vh*.55,k=walk.on?.14:1;cam.moved=true;cam.d+=(near_()*1.7-cam.d)*k;basis();const m=posAt(walk.p),u_=cam.d/B_.f,to=m.map((v,i)=>v-B_.r[i]*(tx-vw/2)*u_+B_.u[i]*(ty-vh/2)*u_);cam.x+=(to[0]-cam.x)*k;cam.y+=(to[1]-cam.y)*k;cam.z+=(to[2]-cam.z)*k;dirty()}
// 30 times a second is plenty
function tick(){if(!walk)return;clearTimeout(walk.h);if(!walk.on)return;if(!root.isConnected||document.hidden){walk.on=false;return walkUI()}const n=performance.now(),p0=walk.p,[,b]=ends();walk.p=Math.min(b,p0+Math.min(.2,(n-walk.t)/1000)*spd);walk.t=n;
const j=J[near(walk.p)];if(walk.say&&j!=walk.from)walk.say='';if(stopF){const k=J.find(k=>k.fails.length&&k!=walk.from&&(x=>p0<x&&walk.p>=x)(stopAt(k)));if(k){walk.on=false;walk.from=k;walk.p=stopAt(k);const r=(k.reasons[0]||k.guesses[0])?.[0];walk.say=`You failed here ${pl(k.fails.length,'time')}${r?`, ${k.reasons.length?'mostly':'maybe'} ${r.toLowerCase()}`:''}`}}if(walk.p>=b)walk.on=false;
const i=near(walk.p);if(i!=sel)choose(i,false);walkUI();if(walk.on)walk.h=setTimeout(tick,33)}
const stopAt=k=>clamp(D1(k.fails.reduce((a,i)=>(D1(i)?.weight||0)>(D1(a)?.weight||0)?i:a))?.pos??k.at,k.a,k.b-.02),play_=()=>{if(!walk)return;const[a,b]=ends();walk.on=!walk.on;if(walk.on&&walk.p>=b-.05)walk.p=a;walk.t=performance.now();walkUI();tick()},
go_=p=>{walk.p=p;walk.say='';const i=near(p);walk.from=J[i];if(i!=sel)choose(i,false);walkUI()};
// -- names, one for each jump. The name of a fail's spot can cover a few jumps next to each other, so that one isn't used here
async function name_(v){const j=J[sel];v=v.trim().slice(0,40);if(!j||v==j.name)return;if(await act('/api/map/name',{tower:tw,at:j.at,name:v})===null)return;dSig='';got=0;paint()}

// -- picking things
function choose(i,look=true){const j=J[i];if(!j)return;if(i!=sel){frac=null;more=false}sel=i;if(fl&&j.floor!=fl){fl=j.floor;fit();if(walk)big._h=''}paint();toSel();if(look)seek();dirty()}
function step(d){const i=sel<0?0:sel+d;if(J[i]){choose(i,!walk);if(walk)go_(Math.max(0,J[i].at-.4))}}
function floor_(n){walkOff();fl=n;const L=shown(),w=worst(L);if(!L.includes(J[sel])){sel=w>=0?w:J.indexOf(L[0]);frac=null;more=false}hov=-1;fit();paint();toSel()}
function toSel(){const b=strip_.querySelector('[aria-pressed=true]');if(b){strip_.scrollLeft=b.offsetLeft-strip_.clientWidth/2+b.offsetWidth/2;sx=strip_.scrollLeft}}
root.addEventListener('click',v=>{const b=v.target.closest('button');if(!b)return;const d=b.dataset;if(!Object.keys(d).some(k=>k.startsWith('mp')))return;v.stopPropagation();
if(d.mpj){choose(+d.mpj,!walk);if(walk)go_(Math.max(0,J[sel].at-.4))}else if(d.mpfl)floor_(+d.mpfl);else if(d.mps)step(+d.mps);else if(d.mpworst){const w=worst(J);if(w>=0){if(!fl||J[w].floor==fl)choose(w);else{fl=J[w].floor;sel=-1;fit();choose(w)}}}
else if(d.mptop){walkOff();top2=d.mptop=='1';fit();paint()}else if(d.mpreset)fit(1);else if(d.mpwalk)walk?play_():walkOn();else if(d.mpplay)play_();else if(d.mpwx)walkOff();else if(d.mpspd){spd=+d.mpspd;walkUI()}else if(d.mpat){frac=+d.mpat;panel.querySelector('#mpsl').value=frac;shot()}else if(d.mpname)name_(panel.querySelector('#mpnm').value);else if(d.mpf){stopHover();open(d.mpf,d.mpl.split(','))}else if(d.mpmore){more=true;paint()}
else if(d.mpodd){const o=D.odd[+d.mpodd];choose(near((o.a+o.b)/2));box.scrollIntoView({block:'nearest'})}else if(d.mpt)slide(+d.mpt);else if(d.mpscan)window.mapScan(tw);else if(d.mpsc)scDo(d.mpsc);else if(d.mpagain){bad='';paint()}});
root.addEventListener('input',v=>{if(v.target.id=='mpws'){walk.on=false;clearTimeout(walk.h);go_(+v.target.value)}else if(v.target.id=='mpstop')stopF=v.target.checked;else if(v.target.id=='mpsl'){frac=+v.target.value;shot()}});
root.addEventListener('keydown',v=>{if(v.target.id=='mpnm'&&v.key=='Enter'){name_(v.target.value);v.preventDefault()}});
root.addEventListener('focusin',v=>{focus_=v.target});root.addEventListener('focusout',v=>{const x=v.target;setTimeout(()=>{if(focus_==x&&document.activeElement!=x)focus_=null})});
// the floors down the side pick a floor here instead of opening its fails
document.addEventListener('click',v=>{const b=view=='map'&&D&&root.isConnected&&v.target.closest?.('#twr [data-floor]');if(b&&J.some(j=>j.floor==+b.dataset.floor)){v.stopPropagation();floor_(floors().length>1?+b.dataset.floor:0)}},true);
// one picture at a time, and the newest one wins, so sliding never flickers or piles up
let want='',getting=false;function shot(){const j=J[sel];if(!j)return;want=pic(frac??j.pic);if(getting)return;const i=panel.querySelector('.mpi');if(!i||i.getAttribute('src')==want)return;getting=true;const n=new Image(),u=want,end=ok=>{getting=false;const i=panel.querySelector('.mpi');if(i&&ok)i.src=u;if(want!=u)shot()};n.onload=()=>end(1);n.onerror=()=>end(0);n.src=u}
function slide(d){const j=J[sel];frac=clamp(Math.round(((frac??j.pic)+d)*10)/10,...rng(j));panel.querySelector('#mpsl').value=frac;shot()}

// -- scanning a tower: you fly through it once and it's built from that. Nobody has to
const sc={open:false,tid:'',st:'',secs:0,err:'',t:0},file_=el('input');Object.assign(file_,{type:'file',accept:'video/*',hidden:true});
const man=k=>`<g transform="scale(${k})"><rect x="-4" y="-16" width="8" height="7" fill="#f5cd50"/><rect x="-5" y="-9" width="10" height="9" fill="var(--good)"/><rect x="-9" y="-9" width="3.4" height="9" fill="#f5cd50"/><rect x="5.6" y="-9" width="3.4" height="9" fill="#f5cd50"/><path d="M-5 0h4.6v8h-4.6zM.4 0h4.6v8h-4.6z" fill="color-mix(in srgb,var(--good) 55%,#000)"/></g>`,
pv_=h=>`<svg viewBox="0 0 200 112" aria-hidden="true">${h}</svg>`,go_s=(d,t)=>`<animateMotion dur="${t}s" repeatCount="indefinite" path="${d}" keyPoints="0;1;1" keyTimes="0;.86;1" calcMode="linear"/>`,
curl=(i,n)=>{let d='';for(const e_=n;i<=e_;i++){const a=i/96*Math.PI*6;d+=(d?'L':'M')+(100+28*Math.sin(a)).toFixed(1)+' '+(88-i/96*62+8*Math.cos(a)).toFixed(1)}return d},spiral=curl(0,96),
see=(x,y)=>`<path d="M${x} ${y}l-30 -62h60z" fill="var(--gl)"`,top_=(x,y)=>`<rect x="${x-9}" y="${y-4}" width="18" height="8" fill="var(--good)"/><circle cx="${x}" cy="${y}" r="5" fill="#f5cd50"/>`,
// each picture is the same few shapes: the tower, you, and where you go
pics=ti=>[pv_(`<path class="xl" d="M14 98H186"/><g transform="translate(54 90)">${man(1.5)}<animateTransform attributeName="transform" type="translate" dur="4s" repeatCount="indefinite" values="44 90;156 90;156 90;44 90;44 90" keyTimes="0;.42;.5;.92;1"/></g><rect class="xw" x="84" y="16" width="32" height="82" opacity=".72"/><path class="xl" d="M84 16h32v82H84z"/>`),
ti?pv_(`<path class="xw" d="M14 92h26v8H14zM54 84h22v8H54zM92 88h22v8H92zM130 76h22v8h-22zM166 68h24v8h-24z"/><path class="xd" d="M18 62L62 56L104 58L142 46L182 38"/><g>${man(1)}${go_s('M18 62L62 56L104 58L142 46L182 38',6)}</g>`)
:pv_(`<path class="xw" d="M56 6h6v100h-6zM138 6h6v100h-6z"/><path class="xl" d="M62 105H138M62 72H74M126 72H138M62 39H74M126 39H138"/>${[0,1,2,3,4,5,6].map(k=>`<path class="xd" d="${curl(Math.max(0,k*16-8),Math.min(96,k*16+8))}"${k%2?' opacity=".4"':''}/>`).join('')}<g>${man(.95)}${go_s(spiral,8)}</g>`),
ti?pv_(`<path class="xw" d="M12 18h24v16H12zM54 26h22v16H54zM94 16h24v16H94zM134 24h22v16h-22zM172 16h20v16h-20z"/><g>${see(58,94)} opacity=".2"/>${see(80,94)} opacity=".42"/>${top_(80,94)}<animateTransform attributeName="transform" type="translate" dur="6s" repeatCount="indefinite" values="-44 0;84 0;84 0" keyTimes="0;.88;1"/></g>`)
:pv_(`<path class="xw" d="M46 2h108v108H46zM52 8v96h96V8z" fill-rule="evenodd"/><path class="xw" d="M90 46h20v20H90zM68 30h12v12H68zM122 32h12v12h-12zM70 74h12v12H70zM120 76h12v12h-12z"/><g>${see(100,96)} opacity=".2" transform="rotate(-32 100 56)"/>${see(100,96)} opacity=".42"/>${top_(100,96)}<animateTransform attributeName="transform" type="rotate" dur="12s" repeatCount="indefinite" from="0 100 56" to="360 100 56"/></g>`),
ti?pv_(`<path class="xw" d="M10 88h26v8H10zM54 80h24v8H54zM96 72h24v8H96z"/><rect class="xk" x="140" y="62" width="48" height="10"/><path class="xd" d="M24 62L164 48"/><g>${man(1.2)}${go_s('M24 62L164 48',4)}</g>`)
:pv_(`<path class="xw" d="M62 46h6v64h-6zM132 46h6v64h-6z"/><path class="xl" d="M68 78H84M116 78H132"/><path class="xk" d="M56 38h34v9H56zM110 38h34v9h-34z"/><path class="xd" d="M100 96V26"/><g>${man(1.2)}${go_s('M100 100V26',4)}</g>`)],
words_=ti=>['Turn on noclip or practice',ti?'Fly slowly along the whole obby':'Fly up slowly in a spiral, close to the walls',`Look at ${ti?'the jumps':'the middle'}. Turn slowly, so you still see part of what you just saw`,`Finish at the ${ti?'end':'top'}, then press Stop`];
function scUI(){const L=live?.scan;if(L?.going&&Date.now()-sc.t>3500||L?.going&&sc.st=='wait'){if(!sc.open)sc.tid=L.tower||tw;sc.open=true;sc.st='on';sc.secs=L.secs||0;sc.err=''}else if(sc.st=='on'&&!L?.going){sc.st='done'}else if(sc.st=='wait'&&Date.now()-sc.t>8e3){sc.st='';sc.err="The scan didn't start. Open Roblox and try again."}
scan_.hidden=!sc.open||!D||dTw!=tw;if(!sc.open)return;if(sc.st!='on'&&sc.st!='wait'&&sc.st!='up'&&sc.tid!=tw){sc.tid=tw;sc.st=sc.err=''}const t=S.towers[sc.tid],ti=!!t&&isT(t),on=sc.st=='on',ok=/^good/i.test(L?.hint||'');scan_.classList.toggle('on',on);
if(set(scan_,`<div class="row"><h3>Scan ${e(t?.name||'this')}</h3><span class="sp"></span><button data-mpsc="x">Close</button></div><p class="sub">You don't have to do this. It gets the height${ti?' and direction':', direction and walls'} right.</p><ol class="mpxs">${pics(ti).map((p,i)=>`<li>${p}<b>${i+1}</b><span>${words_(ti)[i]}</span></li>`).join('')}</ol><div class="mpxr" aria-live="off"></div>`)&&matchMedia('(prefers-reduced-motion:reduce)').matches)scan_.querySelectorAll('svg').forEach(x=>{x.setCurrentTime(1.4);x.pauseAnimations();x._p=true});
// nothing moves on this page while you're flying, that's for the game
scan_.querySelectorAll('svg').forEach(x=>{const p=on||sc.st=='wait';if(!x._p&&p!=x.animationsPaused())p?x.pauseAnimations():x.unpauseAnimations()});scan_.querySelector('[data-mpsc=x]').hidden=on||sc.st=='wait'||sc.st=='up';
const later="<small>It gets done while you're not playing.</small>";set(scan_.querySelector('.mpxr'),on?`<button data-mpsc="stop" class="go">Stop</button><span class="t">${mm(sc.secs)}</span><span class="h${ok?' ok':''}">${e(L.hint||'')}</span><span class="sp"></span>${later}`
:sc.st=='wait'?'<button class="go" disabled>Starting</button>':sc.st=='up'?'<span>Copying the video over</span>'
:`${sc.st=='done'?`<b>Scanned ${mm(sc.secs)}.</b>${later}<span class="sp"></span>`:sc.st=='got'?`<b>Got the video.</b>${later}<span class="sp"></span>`:''}<button data-mpsc="go"${sc.st?'':' class="go"'}>${sc.st?'Scan again':'Start scan'}</button><button data-mpsc="file">Use a video</button>${sc.err?`<span class="err">${e(sc.err)}</span>`:sc.st?'':`<span class="sp"></span>${later}`}`)}
const notYet=m=>!m||/make sense|JSON|Expecting|fetch|codec|utf/i.test(m)?"That didn't work. This version might not have scanning yet.":m;
async function scDo(k){if(k=='x'){sc.open=false;sc.st=sc.err='';return paint()}if(k=='file')return file_.click();sc.err='';sc.t=Date.now();
if(k=='go'){sc.st='wait';sc.secs=0;scUI();try{await api('/api/scan/start',{tower:sc.tid})}catch(x){sc.st='';sc.err=notYet(x.message)}}
else{sc.st='done';scUI();try{await api('/api/scan/stop',{})}catch(x){sc.err=notYet(x.message);sc.t=0}}scUI()}
file_.addEventListener('change',async()=>{const f=file_.files[0];file_.value='';if(!f)return;sc.st='up';sc.err='';scUI();try{const r=await fetch(`/api/scan/file?name=${encodeURIComponent(f.name)}&tower=${encodeURIComponent(sc.tid)}`,{method:'POST',headers:{'X-Obby':'1'},body:f}),j=await r.json().catch(()=>({}));if(!r.ok)throw Error(j.error);sc.st='got';geoAt=0}catch(x){sc.st='';sc.err=notYet(x.message)}scUI()});
window.mapScan=tid=>{sc.open=true;if(sc.st!='on')sc.tid=tid||tw;if(view!='map')go('map');paint();scan_.scrollIntoView({block:'nearest'})};
setInterval(()=>{if(view!='map'||document.hidden||!root.isConnected||!D)return;if(live?.scan?.going||sc.open)scUI();if(live?.status!='tracking')getGeo()},1000);

// -- the page around it
const rng=j=>[Math.max(0,Math.min(j.a,j.pic,j.at-.7)),Math.max(j.b,j.pic,j.at+.9)];
function side(){const j=J[sel];if(!j)return'<div class="row"><h3>No jumps</h3></div><p class="sub" style="margin-top:14px">Nothing is learned here yet.</p>';
const t=T(),fs=j.fails.map(D1).filter(Boolean),all=[...fs].sort((a,b)=>b.weight-a.weight),ids=all.map(f=>f.id).join(','),cl=j.clips.map(D1).filter(f=>f?.clip).sort((a,b)=>b.weight-a.weight),rs=j.reasons.length?j.reasons:j.guesses,m=Math.max(1,...rs.map(r=>r[1])),c=rdb(fcol(t,j.floor)),q=j.reached?j.made/j.reached*100:null,[lo,hi]=rng(j),tri=j.sure?[[Math.max(0,j.at-.7),'Before'],[Math.max(0,j.at),'Take-off'],[Math.min(hi,j.at+.9),'After']]:[[Math.max(0,j.a),'Start'],[(Math.max(0,j.a)+j.b)/2,'Middle'],[j.b,'End']];
return `<div class="row"><h3><span><span style="color:${c}">${floors().length>1?e(fn(t,j.floor))+', ':''}</span>${e(j.name||(floors().length>1?jn(j).toLowerCase():jn(j)))}</span></h3><span class="sp"></span><button data-mps="-1" ${sel>0?'':'disabled'} aria-label="Previous jump" title="Previous jump">‹</button><button data-mps="1" ${sel<J.length-1?'':'disabled'} aria-label="Next jump" title="Next jump">›</button></div>
<img class="mpi" alt="${e(jf(j))}" src="${pic(frac??j.pic)}"><div class="mpr"><button data-mpt="-0.2" aria-label="A bit earlier">‹</button><input type="range" id="mpsl" min="${lo}" max="${hi}" step="0.1" value="${frac??j.pic}" aria-label="Where in the jump"><button data-mpt="0.2" aria-label="A bit later">›</button></div>
<div class="mp3">${tri.map(([p,n])=>`<button data-mpat="${p.toFixed(1)}"><img alt="" src="${pic(p)}"><small>${n}</small></button>`).join('')}</div>
<p class="sub" style="margin:0 0 10px">${j.name?`${j.sure?'Jump':'Part'} ${j.k}, `:''}${upw(j.at)}${sel==pbAt()?'. <span style="color:var(--good)">Your PB is here</span>':''}${j.sure?'':`. It doesn't know the jumps here yet, so this is a stretch of ${(j.b-j.a).toFixed(1)}s`}</p>
<div class="mpm"><input id="mpnm" type="text" maxlength="40" value="${e(j.name)}" placeholder="Name this ${j.sure?'jump':'part'}" aria-label="Name this ${j.sure?'jump':'part'}"><button data-mpname="1">Save</button></div>
<div class="parts"><span style="--c:var(${fs.length?'--fail':'--dim'})"><b style="color:var(${fs.length?'--fail':'--dim'})">${fs.length}</b>${fs.length==1?'fail':'fails'} here</span>${q==null?'':`<span style="--c:${rateC(q)}"><b style="color:${rateC(q)}">${j.made} of ${j.reached}</b>made it</span>`}</div>
${!fs.length?`<p class="sub" style="margin-top:12px">${j.reached?'You haven\'t failed here.':'You haven\'t got here yet.'}</p>`:`<h4>What goes wrong</h4>${rs.length?`${j.reasons.length?'':`<p class="sub">You haven't picked a reason here yet. These are guesses.</p>`}${rs.slice(0,4).map(([r,n])=>`<div class="mpw" style="--c:${rc_(r)}"><span>${e(r)}</span><b>${n}</b><i><u style="width:${n/m*100}%"></u></i></div>`).join('')}${j.reasons.length&&fs.some(f=>!f.reasons.length)?`<p class="sub">${pl(fs.filter(f=>!f.reasons.length).length,'fail')} here without a reason.</p>`:''}`:'<p class="sub">No reasons picked yet.</p>'}
<h4>${all.length>1?'Worst fails':'The fail'}</h4>${all.slice(0,more?99:3).map(f=>`<button class="mpo" data-mpf="${f.id}" data-mpl="${ids}">${badge(f.weight)}<span><span>${f.reasons.length?f.reasons.map(r=>`<span style="color:${rc_(r)}">${e(r)}</span>`).join(', '):f.guess?.length?`<span class="tag gs_" style="--c:${rc_(f.guess[0][0])}">Maybe ${e(f.guess[0][0].toLowerCase())}</span>`:'<span style="color:var(--dim)">No reason yet</span>'}</span><small>${dayS(f.when)}, ${clk(f.when)}</small></span></button>`).join('')}${all.length>3&&!more?`<button class="txt" data-mpmore="1" style="margin-top:6px">Show all ${all.length}</button>`:''}
<h4>Clips</h4>${cl.length?`<div class="mpk">${cl.slice(0,more?99:4).map(f=>`<button class="pv" data-mpf="${f.id}" data-mpl="${cl.map(f=>f.id)}" data-clip="${e(f.clip)}" aria-label="Open the clip from ${dshort(f.when)}, ${clk(f.when)}">${still(f)}${badge(f.weight)}<span class="ln">${dshort(f.when)}</span></button>`).join('')}</div>`:'<p class="sub">No clips here.</p>'}`}`}
function strips(){const L=shown(),p=pbAt(),t=T();let f=L[0]?.floor;return L.map(j=>{const i=J.indexOf(j),n=j.fails.length,w=Math.min(W(j)||1,250),hr=j.floor!=f?'<hr>':'',u=pic(j.pic);f=j.floor;return `${hr}<button data-mpj="${i}" aria-pressed="${i==sel}"class="${n?'h':''}${j.sure?'':' pt'}" style="--c:${fcol(t,j.floor)};${n?`--h:${col(w)};--hi:${lum(w)>125?'#17130a':'#fff'}`:''}" aria-label="${e(jf(j))}, ${n?pl(n,'fail'):'no fails'}"><img alt="" ${seenP.has(u)?'src':'data-src'}="${u}"><b>${e(j.name||j.k)}</b>${i==p?'<u>PB</u>':odd_(j)?'<u class="q">?</u>':''}<small>${n?pl(n,'fail'):'No fails'}</small></button>`}).join('')}
function paint(){if(!root.isConnected)return;const t=T(),ok=D&&dTw==tw;fetch_();
set(head,`<h2>Map</h2><span class="sp"></span>${ok&&J.length?'<button data-mpwalk="1">Walk through</button>':''}${ok&&J.some(j=>j.fails.length)?'<button data-mpworst="1" class="go">Worst jump</button>':''}`);set(shared_,lnk(t));shared_.hidden=!shared_._h;
set(msg,ok?'':bad?`<div class="ask"><span>The map couldn't be loaded.</span><span class="sp"></span><button data-mpagain="1">Try again</button></div>`:'<p class="sub">Loading</p>');pick_.hidden=grid.hidden=!ok;if(!ok)return;
sync();const F_=floors(),cnt=L=>L.reduce((a,j)=>a+j.fails.length,0),n_=n=>n?pl(n,'fail'):'No fails';pick_.hidden=F_.length<2;
set(pick_,F_.length<2?'':`<button data-mpfl="0" aria-pressed="${!fl}" style="--c:var(--pl);--i:var(--ink)"><b>Whole ${isT(t)?'obby':'tower'}</b><small>${n_(cnt(J))}</small></button>`+F_.map(f=>{const c=hexOf(t,f.n);return `<button data-mpfl="${f.n}" aria-pressed="${fl==f.n}" style="--c:${c};--i:${inkOn(c)}"><b>${e(fn(t,f.n))}</b><small>${n_(cnt(J.filter(j=>j.floor==f.n)))}</small></button>`}).join(''));
set(tools,`<div class="tabs" role="group" aria-label="View">${[[0,'3D'],[1,'From above']].map(([k,l])=>`<button data-mptop="${k}" aria-pressed="${top2==!!k}">${l}</button>`).join('')}</div><button data-mpreset="1">Reset</button>`);
getGeo();const w_=prog?.waiting|0,d_=prog?.done|0;set(note,!J.length?'':`${solid()||flat?'':`<span>${isT(T())?'The direction is a guess':'Direction and height are guesses'} and might not be very accurate.${D.reading?' It gets better while you\'re not playing.':''}</span>`}${w_?`<span>${d_?`${d_} of ${pl(d_+w_,'recording')} used.`:`${pl(w_,'recording')} waiting.`} ${d_?'The rest gets':w_==1?'It gets':'They get'} done while you're not playing.</span>`:''}<span class="sp"></span>${sc.open||!S.scans?'':`<button data-mpscan="1">${solid()?'Scan again':'Scan it'}</button>`}`);scUI();note.hidden=!note._h;
cv.setAttribute('aria-label',`Map of ${fl?fn(t,fl):t.name}. ${J[sel]?jf(J[sel])+' is selected. ':''}Left and right arrows go through the jumps`);
const x=sx;if(set(strip_,strips()))strip_.scrollLeft=x;if(x==-1){toSel()}const ni=document.activeElement?.id=='mpnm'?document.activeElement:null,nv=ni?.value;if(set(panel,side())){capP(panel);if(ni){const n=panel.querySelector('#mpnm');if(n&&ni._j==sel)n.value=nv;n?.focus({preventScroll:true})}}const nn=panel.querySelector('#mpnm');if(nn)nn._j=sel;
glitch.hidden=!D.odd.length;set(glitch,D.odd.length?`<h3>Might be a glitch</h3>${D.odd.map((o,i)=>{const j=J[near((o.a+o.b)/2)];return `<button data-mpodd="${i}"><span>${[o.a,o.b].map(p=>{const u=pic(p);return `<img alt="" ${seenP.has(u)?'src':'data-src'}="${u}">`}).join('')}</span><span>${j?`<b>${e(jf(j))}</b>`:''}${e(o.text)}<br><small>${upw(o.a)}</small></span></button>`}).join('')}`:'');
root.querySelectorAll('img[data-src]').forEach(i=>{io.unobserve(i);io.observe(i)});lastH=root.offsetHeight;dirty()}
V.map=()=>!tw?empty():pk||!T().views?setup():`<div id="mp" style="min-height:${lastH||600}px"></div>`;
// the page throws its contents away when it redraws, so the map is put back before anything is shown
new MutationObserver(()=>{const h=document.getElementById('mp');if(!h||h.firstChild)return;const y=M.scrollTop;h.append(root);if(sx>=0)strip_.scrollLeft=sx;paint();if(sx>=0)strip_.scrollLeft=sx;if(focus_?.isConnected&&document.activeElement==document.body&&!DL.open)focus_.focus({preventScroll:true});M.scrollTop=y}).observe(M,{childList:true});
})();
