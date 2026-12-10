#pragma once
static const char DASH_PAGE[] PROGMEM = R"AGRIHTML(
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Agri Rover Control</title>
<style>
*{box-sizing:border-box;-webkit-user-select:none;user-select:none;-webkit-touch-callout:none;-webkit-tap-highlight-color:transparent}
input,select{-webkit-user-select:text;user-select:text}
body{margin:0;background:#101915;color:#e8f1ed;font-family:Arial,Helvetica,sans-serif;font-size:14px}
.wrap{display:grid;grid-template-columns:1fr 1fr;height:100vh}
.left{background:#050807;display:flex;flex-direction:column;padding:6px;position:sticky;top:0;height:100vh}
.video{flex:1;display:flex;align-items:center;justify-content:center;background:#000;border-radius:8px;overflow:hidden;min-height:120px}
.video img{width:100%;height:100%;object-fit:contain}
.right{overflow-y:auto;height:100vh;padding:8px}
h1{font-size:18px;color:#a8e6b8;margin:4px 0}
h2{font-size:15px;margin:0 0 8px;color:#c5e1a5}
.card{background:#1b2821;border:1px solid #33483a;border-radius:10px;padding:10px;margin-bottom:10px}
.btn{background:#2c4937;color:#fff;border:1px solid #4b7255;border-radius:8px;padding:8px 10px;font-weight:bold;cursor:pointer;font-size:13px;margin:2px}
.btn:active{background:#5a9366}
.stop{background:#873a36;border-color:#c46b64}
.pad{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;max-width:260px;margin:8px auto}
.pad .btn{min-height:50px;font-size:14px;touch-action:none;margin:0;-webkit-user-select:none;user-select:none}
.stat{display:inline-block;width:48%;background:#111a15;border-radius:6px;padding:6px;margin:2px 0;vertical-align:top}
.stat span{display:block;color:#9db2a5;font-size:11px}
.stat b{font-size:17px}
input,select{width:100%;padding:7px;border-radius:6px;border:1px solid #47604d;background:#0f1712;color:#e8f1ed;margin:3px 0;font-size:13px}
input[type=range]{padding:0;accent-color:#6fbf7a}
.muted{color:#9db2a5;font-size:12px}
.pill{display:inline-block;padding:3px 8px;border-radius:99px;background:#34463a;color:#b9e9c5;font-size:12px;margin:2px}
label{font-size:12px;color:#bdcfc3;display:block;margin-top:4px}
.two{display:flex;gap:6px;align-items:center}
.two>*{flex:1}
</style>
</head>
<body>
<div class="wrap">

<div class="left">
 <div class="video"><img id="cam" alt="Camera"></div>
 <p class="muted" id="camStatus">No camera URL set.</p>
 <label>Camera stream URL</label>
 <input id="camUrl" placeholder="http://10.x.x.x/stream">
 <button class="btn" onclick="saveCam()">Save and load camera</button>
</div>

<div class="right">
 <div class="two"><h1>Agri Rover</h1><div style="text-align:right"><span class="pill" id="connection">Connecting...</span></div></div>

 <div class="card">
  <h2>Driving</h2>
  <div class="two"><button class="btn" onclick="setMode('manual')">Manual</button><button class="btn" onclick="setMode('auto')">Auto avoid</button></div>
  <div class="pad">
   <div></div><button class="btn" data-dir="f">FWD</button><div></div>
   <button class="btn" data-dir="l">LEFT</button><button class="btn stop" data-dir="s">STOP</button><button class="btn" data-dir="r">RIGHT</button>
   <div></div><button class="btn" data-dir="b">BACK</button><div></div>
  </div>
  <p class="muted" style="text-align:center">Hold a button to drive. Disabled in Auto.</p>
  <span class="pill" id="mode">Mode: -</span><span class="pill" id="dist">Distance: -</span>
 </div>

 <div class="card">
  <h2>Sensors</h2>
  <div class="stat"><span>Temperature</span><b id="temp">-</b></div><div class="stat"><span>Humidity</span><b id="hum">-</b></div>
  <div class="stat"><span>Water level</span><b id="water">-</b></div><div class="stat"><span>Soil moisture</span><b id="soil">-</b></div>
  <button class="btn" style="width:100%;margin-top:6px" onclick="measure()">Lower arm and measure water/soil</button>
  <p class="muted" id="measureMsg"></p>
 </div>

 <div class="card">
  <h2>Water pump</h2>
  <div class="two"><button class="btn" onclick="pump(1)">Pump ON</button><button class="btn stop" onclick="pump(0)">Pump OFF</button></div>
  <label>Timed run (seconds)</label>
  <div class="two"><input id="pumpSec" type="number" value="10" min="1" max="600"><button class="btn" onclick="pumpTimed()">Run timed</button></div>
  <p id="pumpState" class="muted">Pump: -</p>
  <label><input type="checkbox" id="pumpAuto" style="width:auto"> Automatic schedule</label>
  <label>Run every (minutes)</label><input id="pumpEvery" type="number" value="120">
  <label>Run duration (seconds)</label><input id="pumpRun" type="number" value="10">
 </div>

 <div class="card">
  <h2>Seed servo</h2>
  <label>Rotate servo to angle: <b id="angleVal">0</b> deg</label>
  <input id="angle" type="range" min="0" max="180" value="0" oninput="$('angleVal').textContent=this.value" onchange="setAngle(this.value)">
  <div class="two"><button class="btn" onclick="setAngle(0)">Closed (0)</button><button class="btn" onclick="setAngle(90)">Open (90)</button></div>
  <hr style="border-color:#33483a">
  <label>Drop seeds</label>
  <div class="two"><input id="seedCnt" type="number" min="1" max="20" value="1"><button class="btn" onclick="dropSeeds()">Drop now</button></div>
  <p id="seedState" class="muted">Seeds queued: -</p>
  <label><input type="checkbox" id="seedAuto" style="width:auto"> Automatic drop schedule</label>
  <label>Schedule type</label>
  <select id="seedMode"><option value="0">Every N minutes</option><option value="1">Daily at a time</option></select>
  <label>Interval (minutes)</label><input id="seedEvery" type="number" value="60">
  <label>Daily time (hour / minute)</label>
  <div class="two"><input id="seedH" type="number" min="0" max="23" value="7"><input id="seedM" type="number" min="0" max="59" value="0"></div>
  <button class="btn" style="width:100%;margin-top:6px" onclick="saveSettings()">Save pump and seed settings</button>
  <p id="settingsMsg" class="muted"></p>
 </div>

 <div class="card">
  <h2>Wi-Fi</h2>
  <p class="muted">Rover network: AgriRover, password rover12345. Dashboard: http://192.168.4.1. Login: admin / agri2026.</p>
 </div>
</div>

</div>
<script>
const $=id=>document.getElementById(id);
let modeNow='manual', loaded=false;
async function api(path){return fetch(path,{credentials:'same-origin'});}
function drive(d){if(modeNow==='auto'&&d!=='s')return;fetch('/api/drive?d='+d,{credentials:'same-origin'}).catch(()=>{});}
function bindDrive(){
  document.querySelectorAll('[data-dir]').forEach(b=>{
    const d=b.dataset.dir;let hold=null;
    const start=e=>{e.preventDefault();if(d==='s'){drive('s');return;}drive(d);hold=setInterval(()=>drive(d),150);};
    const stop=e=>{if(e)e.preventDefault();if(hold){clearInterval(hold);hold=null;}drive('s');};
    b.addEventListener('pointerdown',start);
    ['pointerup','pointercancel','pointerleave'].forEach(ev=>b.addEventListener(ev,stop));
    b.addEventListener('contextmenu',e=>e.preventDefault());
    b.addEventListener('selectstart',e=>e.preventDefault());
  });
}
async function setMode(m){await fetch('/api/mode?m='+m,{credentials:'same-origin'});modeNow=m;drive('s');}
async function pump(on){await fetch('/api/pump?on='+on,{credentials:'same-origin'});}
async function pumpTimed(){let sec=Math.max(1,Math.min(600,Number($('pumpSec').value)||10));await fetch('/api/pump?sec='+sec,{credentials:'same-origin'});}
async function setAngle(a){
  a=Math.max(0,Math.min(180,Number(a)||0));
  $('angle').value=a;$('angleVal').textContent=a;
  await fetch('/api/servotest?a='+a,{credentials:'same-origin'});
}
async function dropSeeds(){let n=Math.max(1,Math.min(20,Number($('seedCnt').value)||1));await fetch('/api/seed?n='+n,{credentials:'same-origin'});}
async function measure(){
  $('measureMsg').textContent='Measuring... rover stops while the arm lowers';
  await fetch('/api/measure',{credentials:'same-origin'});
  $('measureMsg').textContent='Measurement complete';
  await refresh();
}
async function saveCam(){let u=$('camUrl').value.trim();await saveSettings();loadCam(u);}
function loadCam(u){
  if(!u){$('cam').removeAttribute('src');$('camStatus').textContent='No camera URL set.';return;}
  $('camStatus').textContent='Loading '+u;
  $('cam').src=u;
  $('cam').onload=()=>{$('camStatus').textContent='Camera stream connected';};
  $('cam').onerror=()=>{$('camStatus').textContent='Cannot load stream. Check camera IP and Wi-Fi.';};
}
async function saveSettings(){
  let q=new URLSearchParams({
    seedEn:$('seedAuto').checked?'1':'0',seedMode:$('seedMode').value,seedEvery:$('seedEvery').value,
    seedCnt:$('seedCnt').value,seedH:$('seedH').value,seedM:$('seedM').value,
    pumpEn:$('pumpAuto').checked?'1':'0',pumpEvery:$('pumpEvery').value,pumpSec:$('pumpRun').value,cam:$('camUrl').value
  });
  let r=await fetch('/api/settings?'+q.toString(),{credentials:'same-origin'});
  $('settingsMsg').textContent=r.ok?'Settings saved to rover':'Could not save';
}
// Fill the settings boxes once from the rover. Never overwrite them while the user is editing.
function fillSettings(c){
  if(!$('camUrl').value)$('camUrl').value=c.cam||'';
  if(c.cam&&!$('cam').getAttribute('src'))loadCam(c.cam);
  $('seedAuto').checked=!!c.seedEn;
  $('seedMode').value=c.seedMode;
  $('seedEvery').value=c.seedEvery;
  $('seedCnt').value=c.seedCnt;
  $('seedH').value=c.seedH;
  $('seedM').value=c.seedM;
  $('pumpAuto').checked=!!c.pumpEn;
  $('pumpEvery').value=c.pumpEvery;
  $('pumpRun').value=c.pumpSec;
}
async function refresh(){
  try{
    let r=await api('/api/status');if(!r.ok)throw 0;
    let s=await r.json();
    $('connection').textContent='Rover online';
    $('mode').textContent='Mode: '+s.mode;
    $('dist').textContent='Distance: '+(s.dist==null?'No echo':s.dist+' cm');
    $('temp').textContent=s.temp==null?'-':s.temp+' C';
    $('hum').textContent=s.hum==null?'-':s.hum+' %';
    $('water').textContent=s.water+' %';
    $('soil').textContent=s.soil+' %';
    $('pumpState').textContent='Pump: '+(s.pump?'ON':'OFF');
    $('seedState').textContent='Seeds queued: '+s.seed;
    modeNow=s.mode;
    if(!loaded && s.cfg){loaded=true;fillSettings(s.cfg);}
  }catch(e){$('connection').textContent='Rover offline';}
}
bindDrive();
document.addEventListener('contextmenu',e=>{if(!e.target.closest('input,select'))e.preventDefault();});
refresh();setInterval(refresh,1200);
</script>
</body>
</html>
)AGRIHTML";
