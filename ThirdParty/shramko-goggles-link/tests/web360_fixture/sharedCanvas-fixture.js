// Local 360 test player for tests/test_web360_sites.py. Private scope like a bundled module: nothing global except
// the YouTube-like element API, so the DeoVR-like hook can only be reached through the code-shape breakpoint.
(()=>{
const D=Math.PI/180,mode=new URLSearchParams(location.search).get('mode')||'yt';
const cv=document.getElementById('c'),gl=cv.getContext('webgl',{antialias:false});
const qmul=(a,b)=>[a[3]*b[0]+a[0]*b[3]+a[1]*b[2]-a[2]*b[1],a[3]*b[1]-a[0]*b[2]+a[1]*b[3]+a[2]*b[0],
  a[3]*b[2]+a[0]*b[1]-a[1]*b[0]+a[2]*b[3],a[3]*b[3]-a[0]*b[0]-a[1]*b[1]-a[2]*b[2]];
// camera = Ry(yaw) Rx(pitch) Rz(roll): + yaw turns the view left (picture right), + pitch turns it up (picture down)
const ypr=(y,p,r)=>qmul(qmul([0,Math.sin(y*D/2),0,Math.cos(y*D/2)],[Math.sin(p*D/2),0,0,Math.cos(p*D/2)]),
  [0,0,Math.sin(r*D/2),Math.cos(r*D/2)]);

// ---- seeded equirect texture ----
let seed=12345;const rnd=()=>{seed|=0;seed=seed+0x6D2B79F5|0;let t=Math.imul(seed^seed>>>15,1|seed);
  t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296};
const tc=document.createElement('canvas');tc.width=4096;tc.height=2048;const tx=tc.getContext('2d');
tx.fillStyle='#808080';tx.fillRect(0,0,4096,2048);
for(let i=0;i<9000;i++){const s=4+rnd()*rnd()*140,v=(rnd()*255)|0;tx.fillStyle=`rgba(${v},${v},${v},0.7)`;
  if(i%3)tx.fillRect(rnd()*4096,rnd()*2048,s,s*(0.3+rnd()*1.4));else{tx.beginPath();tx.arc(rnd()*4096,rnd()*2048,s/2,0,7);tx.fill()}}

// ---- WebGL ----
const sh=(t,s)=>{const o=gl.createShader(t);gl.shaderSource(o,s);gl.compileShader(o);return o};
const pr=gl.createProgram();
gl.attachShader(pr,sh(gl.VERTEX_SHADER,'attribute vec2 a;void main(){gl_Position=vec4(a,0.,1.);}'));
gl.attachShader(pr,sh(gl.FRAGMENT_SHADER,`precision highp float;uniform vec4 q;uniform vec2 res;uniform float th;
uniform sampler2D tex;vec3 rot(vec4 q,vec3 v){vec3 t=2.0*cross(q.xyz,v);return v+q.w*t+cross(q.xyz,t);}
void main(){vec2 n=(gl_FragCoord.xy/res)*2.0-1.0;vec3 d=normalize(vec3(n.x*th,n.y*th*res.y/res.x,-1.0));
vec3 w=rot(q,d);float lon=atan(w.x,-w.z);float lat=asin(clamp(w.y,-1.0,1.0));
gl_FragColor=texture2D(tex,vec2(lon/6.2831853+0.5,0.5-lat/3.14159265));}`));
gl.linkProgram(pr);gl.useProgram(pr);
const buf=gl.createBuffer();gl.bindBuffer(gl.ARRAY_BUFFER,buf);
gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,1,-1,-1,1,1,1]),gl.STATIC_DRAW);
const al=gl.getAttribLocation(pr,'a');gl.enableVertexAttribArray(al);gl.vertexAttribPointer(al,2,gl.FLOAT,false,0,0);
const tex=gl.createTexture();gl.bindTexture(gl.TEXTURE_2D,tex);
gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,tc);
gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);
gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.REPEAT);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);
const uq=gl.getUniformLocation(pr,'q'),ur=gl.getUniformLocation(pr,'res'),ut=gl.getUniformLocation(pr,'th');

// ---- control bar and pointer: shown on mouse move, hidden 3 s after the last move unless the pointer is on the bar
// (as both sites do in full screen); the hidden state hides the pointer over the page ----
const fsReq=el=>{const F=window.__fixtureFs=window.__fixtureFs||{n:0,err:null};F.n++;   // headless refuses it
  if(new URLSearchParams(location.search).get('nofs')){F.err='fixture: refused';return}   // ?nofs=1: never granted
  el.requestFullscreen().catch(e=>{F.err=String(e)})};
const autohide=bar=>{let t=0;const hide=()=>{bar.classList.remove('show');document.documentElement.classList.add('idle')};
  addEventListener('mousemove',e=>{bar.classList.add('show');document.documentElement.classList.remove('idle');
    clearTimeout(t);if(!bar.contains(e.target))t=setTimeout(hide,3000)})};

// ---- YouTube-like player API ----
const yt={yaw:0,pitch:0,roll:0,fov:100};let ytQ=[0,0,0,1];
if(mode==='yt'){const mp=document.getElementById('stage');mp.id='movie_player';
  mp.setSphericalProperties=o=>{if(mp.classList.contains('ad-showing'))window.__fixtureAdPoses=(window.__fixtureAdPoses||0)+1;
    for(const k of ['yaw','pitch','roll','fov'])if(typeof o[k]==='number')yt[k]=o[k];
    yt.yaw=((yt.yaw%360)+360)%360;yt.pitch=Math.max(-90,Math.min(90,yt.pitch));yt.fov=Math.max(30,Math.min(120,yt.fov));
    ytQ=ypr(yt.yaw,yt.pitch,yt.roll)};
  mp.getSphericalProperties=()=>Object.assign({},yt);
  // ?ad=N: a flat advertisement for N seconds (class 'ad-showing' as on youtube.com); any pose or input that
  // reaches the page meanwhile is counted
  const ad=+(new URLSearchParams(location.search).get('ad')||0);
  if(ad>0){mp.classList.add('ad-showing');setTimeout(()=>mp.classList.remove('ad-showing'),ad*1000)}
  // ?consent=N: the cookie question (youtube.com's element name) for N seconds, then hidden as by an answer
  const cq=+(new URLSearchParams(location.search).get('consent')||0);
  if(cq>0){const d=document.createElement('ytd-consent-bump-v2-lightbox');d.textContent='Before you continue';
    d.style.cssText='position:fixed;left:20px;top:20px;background:#fff;padding:20px;z-index:9';document.body.appendChild(d);
    setTimeout(()=>{d.hidden=true;d.style.display='none'},cq*1000)}
  for(const t of ['mousedown','mouseup','click','pointerdown','keydown','wheel'])addEventListener(t,()=>{
    if(mp.classList.contains('ad-showing'))window.__fixtureAdInput=(window.__fixtureAdInput||0)+1},true);
  const bar=document.getElementById('bar');bar.className='ytp-chrome-bottom';mp.appendChild(bar);
  const fb=document.createElement('button');fb.className='ytp-fullscreen-button';fb.textContent='Full screen';
  fb.onclick=()=>fsReq(mp);bar.appendChild(fb);autohide(bar);
  window.__fixtureDrawn=[];}

// ---- DeoVR-like player: same statement shape as deovr.com, other names ----
let Ga=!1,vfov=70,Hd=0;const Tq=[0,90,0,0],Eq=[0,90,0,0],GT=[0,90,0];
const Cb=new Float32Array([0,0,0,1]),Wb=new Float32Array([0,0,0,1]);
const Jx={object:{quaternion:new Float32Array([0,0,0,1]),matrixWorld:new Float32Array(16)}};
const Ob=(e,t)=>{e[0]=t[0],e[1]=t[1],e[2]=t[2],e[3]=t[3]};
const Mb=(e,t)=>{const q=ypr(t[0],t[1]-90,e?0:t[2]);Ob(Cb,q)};
const Lb=()=>{for(let i=0;i<4;i++)Wb[i]+=0.4*(Cb[i]-Wb[i]);const n=Math.hypot(...Wb);for(let i=0;i<4;i++)Wb[i]/=n;Ob(Jx.object.quaternion,Wb)};
const Pq=()=>{Ga?(Mb(Ga,Eq),Ob(Wb,Cb),Ob(Jx.object.quaternion,Wb)):(Mb(Ga,Tq),Lb()),(()=>{let e=-Jx.object.matrixWorld[8],t=-Jx.object.matrixWorld[10];Hd=Math.atan2(t,e)})()};

if(mode==='deovr'){
  const bar=document.getElementById('bar'),panel=document.getElementById('panel'),qm=document.getElementById('qmenu');
  const gyro=document.getElementById('gyro'),gyrow=document.getElementById('gyrow');let hideT=0;
  const btn=(l,f)=>{const b=document.createElement('button');b.setAttribute('aria-label',l);b.textContent=l==='Quality'?'2160p':l;
    b.onclick=f;bar.appendChild(b);return b};
  // the video, as on deovr.com not in the DOM; ?play=N: playback starts after N seconds (default 0, -1 never)
  const sc=document.createElement('canvas');sc.width=sc.height=16;const sx=sc.getContext('2d');
  setInterval(()=>{sx.fillStyle='#'+(Math.random()*4096|0).toString(16).padStart(3,'0');sx.fillRect(0,0,16,16)},50);
  const vid=document.createElement('video');vid.muted=true;vid.srcObject=sc.captureStream(20);
  const play=+(new URLSearchParams(location.search).get('play')||0);
  if(play>=0)setTimeout(()=>vid.play().catch(e=>{window.__fixturePlayErr=String(e)}),play*1000);
  btn('Pause',()=>{vid.paused?vid.play():vid.pause()});btn('Next');btn('Mute');
  const qb=btn('Quality',()=>{qm.classList.toggle('show')});
  btn('Settings',()=>{panel.classList.toggle('show')});btn('Reset',()=>{Tq[0]=0,Tq[1]=90});
  btn('Fullscreen',()=>fsReq(document.documentElement));
  for(const l of ['3840p','2160p','1080p']){const d=document.createElement('div');d.className='q';d.textContent=l;
    d.onclick=()=>{qb.textContent=l;window.__fixtureQuality=l;qm.classList.remove('show')};qm.appendChild(d)}
  autohide(bar);
  addEventListener('keydown',e=>{if(e.key==='Escape'){panel.classList.remove('show');qm.classList.remove('show')}});
  addEventListener('wheel',e=>{window.__fixtureWheels=(window.__fixtureWheels||0)+1;vfov=Math.max(30,Math.min(100,vfov+0.05*e.deltaY))});
  gyrow.addEventListener('click',e=>{if(e.target!==gyro)gyro.checked=!gyro.checked;Ga=gyro.checked});
  addEventListener('deviceorientation',e=>{gyrow.style.display='flex';if(Ga){GT[0]=e.alpha;GT[1]=e.beta}});
}

// ?stall=MS: after entering full screen the player draws nothing for MS ms (live DeoVR 2026-12-04: the hook ran
// 0 times and two grabs were identical), then takes the new size and rebuilds its camera object
const stall=+new URLSearchParams(location.search).get('stall')||0;
if(stall)document.addEventListener('fullscreenchange',()=>{if(document.fullscreenElement)window.__fixtureStallUntil=performance.now()+stall});
const frame=()=>{
  const S=window.__fixtureStallUntil;
  if(S&&performance.now()<S){requestAnimationFrame(frame);return}
  if(S){window.__fixtureStallUntil=0;window.__fixtureRebuilt=(window.__fixtureRebuilt||0)+1;
    Jx.object={quaternion:new Float32Array(Jx.object.quaternion),matrixWorld:new Float32Array(16)}}
  const w=Math.round(innerWidth*devicePixelRatio),h=Math.round(innerHeight*devicePixelRatio);
  if(cv.width!==w||cv.height!==h){cv.width=w;cv.height=h}
  let q,th;
  if(mode==='deovr'){if(Ga){Eq[0]+=0.4*(((GT[0]-Eq[0])%360+540)%360-180);Eq[1]+=0.4*(GT[1]-Eq[1])}Pq();q=Jx.object.quaternion;th=Math.tan(vfov*D/2)*w/h}
  else{q=ytQ;th=Math.tan(yt.fov*D/2);const L=window.__fixtureDrawn;     // test log: when each yaw was drawn
    if(L&&(!L.length||L[L.length-1][1]!==yt.yaw)){L.push([performance.timeOrigin+performance.now(),yt.yaw]);
      if(L.length>6000)L.splice(0,3000)}}
  gl.viewport(0,0,w,h);gl.uniform4f(uq,q[0],q[1],q[2],q[3]);gl.uniform2f(ur,w,h);gl.uniform1f(ut,th);
  gl.drawArrays(gl.TRIANGLE_STRIP,0,4);requestAnimationFrame(frame)};
requestAnimationFrame(frame);
})();
