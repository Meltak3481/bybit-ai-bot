import json, os, sys

if not os.path.exists('backtest_veri.json'):
    print("HATA: once python3 veri_hazirla_v2.py calistir")
    sys.exit(1)

with open('backtest_veri.json') as f:
    tum_veri = json.load(f)

veri_json = json.dumps(tum_veri)

html = f"""<!DOCTYPE html>
<html lang="tr">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Backtest — BTC ETH XRP SOL</title>
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;600&display=swap');
:root {{
  --bg:#0a0c10; --panel:#0f1218; --border:#1e2430;
  --green:#00d4aa; --red:#ff4d6a; --yellow:#f5c842; --blue:#4d9fff;
  --text:#c8d0e0; --muted:#4a5568; --up:#00c896; --down:#ff3d5a;
}}
*{{margin:0;padding:0;box-sizing:border-box}}
body{{background:var(--bg);color:var(--text);font-family:'JetBrains Mono',monospace;height:100vh;display:flex;flex-direction:column}}
.header{{padding:10px 20px;border-bottom:1px solid var(--border);background:var(--panel);display:flex;align-items:center;justify-content:space-between;flex-shrink:0}}
.header h1{{font-size:16px;color:#fff}}
.header h1 span{{color:var(--green)}}
.controls{{padding:8px 20px;background:var(--panel);border-bottom:1px solid var(--border);display:flex;gap:8px;align-items:center;flex-wrap:wrap;flex-shrink:0}}
select,button{{background:#1a2030;border:1px solid var(--border);color:var(--text);padding:5px 12px;border-radius:5px;font-family:'JetBrains Mono',monospace;font-size:11px;cursor:pointer}}
button.act{{background:var(--green);color:#000;border-color:var(--green);font-weight:600}}
button:hover:not(.act){{border-color:var(--green);color:var(--green)}}
.prog-wrap{{flex:1;min-width:80px;height:3px;background:var(--border);border-radius:2px}}
.prog-fill{{height:100%;background:var(--green);width:0%;transition:width 0.05s;border-radius:2px}}
.main{{display:grid;grid-template-columns:1fr 260px;flex:1;overflow:hidden}}
.chart-area{{display:flex;flex-direction:column;overflow:hidden}}
.info-bar{{padding:6px 14px;font-size:11px;color:var(--muted);border-bottom:1px solid var(--border);display:flex;gap:16px;align-items:center;flex-shrink:0}}
.info-bar .price{{font-size:17px;font-weight:600;color:#fff}}
.info-bar .up{{color:var(--green)}} .info-bar .dn{{color:var(--red)}}
canvas{{display:block}}
#cc{{flex:1}}
#mc{{height:80px;border-top:1px solid var(--border);flex-shrink:0}}
.side{{display:flex;flex-direction:column;border-left:1px solid var(--border);overflow:hidden}}
.params-box{{padding:10px 14px;border-bottom:1px solid var(--border);font-size:11px}}
.params-box .label{{color:var(--muted);font-size:10px;text-transform:uppercase;margin-bottom:6px}}
.params-grid{{display:grid;grid-template-columns:1fr 1fr;gap:4px}}
.p-item{{display:flex;flex-direction:column;gap:1px}}
.p-k{{font-size:10px;color:var(--muted)}} .p-v{{font-size:12px;font-weight:600;color:#fff}}
.stats{{padding:10px 14px;border-bottom:1px solid var(--border);display:grid;grid-template-columns:1fr 1fr;gap:8px}}
.stat .sk{{font-size:10px;color:var(--muted);text-transform:uppercase}} .stat .sv{{font-size:14px;font-weight:600}}
.sv.g{{color:var(--green)}} .sv.r{{color:var(--red)}} .sv.y{{color:var(--yellow)}}
.poz-box{{padding:10px 14px;border-bottom:1px solid var(--border);font-size:11px;min-height:70px}}
.poz-box .label{{color:var(--muted);font-size:10px;text-transform:uppercase;margin-bottom:5px}}
.lg{{color:var(--green);font-weight:600}} .sh{{color:var(--red);font-weight:600}}
.pr{{display:flex;justify-content:space-between;margin-top:3px}}
.log-wrap{{flex:1;overflow-y:auto}}
.log-hdr{{padding:6px 14px;font-size:10px;color:var(--muted);text-transform:uppercase;border-bottom:1px solid var(--border);position:sticky;top:0;background:var(--panel)}}
.li{{padding:6px 14px;border-bottom:1px solid #0d1017;display:grid;grid-template-columns:52px 1fr auto;gap:4px;align-items:center;font-size:11px}}
.li .lt{{color:var(--muted)}} .li.tp-r{{background:#001a12}} .li.sl-r{{background:#1a0008}} .li.si-r{{background:#0d1020}}
.res-tp{{color:var(--green);font-weight:600}} .res-sl{{color:var(--red);font-weight:600}} .res-op{{color:var(--yellow)}}
</style>
</head>
<body>
<div class="header">
  <h1>BACKTEST <span>SİMÜLATÖR</span> — Optimize Parametreler</h1>
  <span style="font-size:10px;color:var(--muted)">BTC · ETH · XRP · SOL | BB+MACD | Her coin kendi parametresiyle</span>
</div>
<div class="controls">
  <select id="cs" onchange="coinDegis()">
    <option value="BTCUSDT">BTC/USDT</option>
    <option value="ETHUSDT">ETH/USDT</option>
    <option value="XRPUSDT">XRP/USDT</option>
    <option value="SOLUSDT">SOL/USDT</option>
  </select>
  <button id="bbt" class="act" onclick="bd()">▶ BAŞLAT</button>
  <button onclick="sfr()">↺ SIFIRLA</button>
  <span style="font-size:10px;color:var(--muted)">HIZ:</span>
  <button onclick="hs(100)" id="h100">100ms</button>
  <button onclick="hs(30)"  id="h30">30ms</button>
  <button onclick="hs(5)"   id="h5" class="act">5ms</button>
  <button onclick="hs(1)"   id="h1">1ms</button>
  <div class="prog-wrap"><div class="prog-fill" id="pf"></div></div>
  <span id="mn" style="font-size:10px;color:var(--muted)">0/0</span>
</div>
<div class="main">
  <div class="chart-area">
    <div class="info-bar">
      <span class="price" id="pv">—</span>
      <span id="pc"></span>
      <span>BB↑ <b id="bu" style="color:var(--blue)">—</b></span>
      <span>BB— <b id="bm" style="color:#666">—</b></span>
      <span>BB↓ <b id="bl" style="color:var(--blue)">—</b></span>
      <span>MACD <b id="mv">—</b></span>
    </div>
    <canvas id="cc"></canvas>
    <canvas id="mc"></canvas>
  </div>
  <div class="side">
    <div class="params-box">
      <div class="label">Parametreler</div>
      <div class="params-grid" id="pg"></div>
    </div>
    <div class="stats">
      <div class="stat"><div class="sk">Toplam</div><div class="sv" id="st">0</div></div>
      <div class="stat"><div class="sk">Win %</div><div class="sv y" id="sw">—</div></div>
      <div class="stat"><div class="sk">TP ✓</div><div class="sv g" id="stp">0</div></div>
      <div class="stat"><div class="sk">SL ✗</div><div class="sv r" id="ssl">0</div></div>
      <div class="stat"><div class="sk">Net P&L</div><div class="sv" id="sn">+0$</div></div>
      <div class="stat"><div class="sk">Sermaye</div><div class="sv" id="sser">100$</div></div>
    </div>
    <div class="poz-box" id="pb">
      <div class="label">Açık Pozisyon</div>
      <div style="color:var(--muted);font-size:11px">— yok —</div>
    </div>
    <div class="log-wrap">
      <div class="log-hdr">İşlem Geçmişi</div>
      <div id="ll"></div>
    </div>
  </div>
</div>

<script>
const D = {veri_json};
const SER=100, KAL=10;
let coin='BTCUSDT', mumlar=[], islemler=[], cIdx=0, iIdx=0;
let run=false, hiz=5, tmr=null, st={{tp:0,sl:0,net:0}}, apoz=null;
const cc=document.getElementById('cc'), mc=document.getElementById('mc');
const cx=cc.getContext('2d'), mx=mc.getContext('2d');

function rsz(){{
  const a=cc.parentElement;
  cc.width=a.clientWidth; cc.height=a.clientHeight-mc.offsetHeight-36;
  mc.width=a.clientWidth; mc.height=80; draw();
}}
window.addEventListener('resize',rsz);

function coinDegis(){{coin=document.getElementById('cs').value;sfr();}}

function ld(){{
  const d=D[coin]; mumlar=d.mumlar; islemler=d.islemler;
  const p=d.params;
  document.getElementById('pg').innerHTML=`
    <div class="p-item"><div class="p-k">BB</div><div class="p-v">${{p.bb}}</div></div>
    <div class="p-item"><div class="p-k">Hacim</div><div class="p-v">${{p.hac}}x</div></div>
    <div class="p-item"><div class="p-k">TP</div><div class="p-v">${{(p.tp*100).toFixed(1)}}%</div></div>
    <div class="p-item"><div class="p-k">SL</div><div class="p-v">${{(p.sl*100).toFixed(1)}}%</div></div>
    <div class="p-item"><div class="p-k">MACD</div><div class="p-v" style="font-size:10px">${{p.macd.join(',')}}</div></div>
  `;
}}

function sfr(){{
  clearTimeout(tmr); run=false;
  document.getElementById('bbt').textContent='▶ BAŞLAT';
  document.getElementById('bbt').classList.add('act');
  cIdx=0;iIdx=0;st={{tp:0,sl:0,net:0}};apoz=null;
  ld(); document.getElementById('ll').innerHTML='';
  ist(); pozGun(); rsz();
}}

function bd(){{
  if(run){{run=false;clearTimeout(tmr);document.getElementById('bbt').textContent='▶ DEVAM';document.getElementById('bbt').classList.remove('act');}}
  else{{run=true;document.getElementById('bbt').textContent='⏸ DURDUR';document.getElementById('bbt').classList.add('act');adm();}}
}}

function hs(h){{hiz=h;['h100','h30','h5','h1'].forEach(id=>document.getElementById(id).classList.remove('act'));document.getElementById('h'+h).classList.add('act');}}

function adm(){{
  if(!run)return;
  if(cIdx>=mumlar.length){{run=false;document.getElementById('bbt').textContent='✓ BİTTİ';return;}}
  cIdx++;
  const m=mumlar[cIdx-1];

  if(apoz){{
    const h=m.h,l=m.l,o=m.o,tp=apoz.tp,sl=apoz.sl,yn=apoz.yon;
    let sh=yn==='LONG'?l<=sl:h>=sl, th=yn==='LONG'?h>=tp:l<=tp, kap=null;
    if(sh&&th)kap=Math.abs(o-sl)<Math.abs(o-tp)?'SL':'TP';
    else if(sh)kap='SL'; else if(th)kap='TP';
    if(kap){{
      const pnl=kap==='TP'?SER*KAL*apoz.tp_r:-SER*KAL*apoz.sl_r;
      if(kap==='TP')st.tp++;else st.sl++;
      st.net+=pnl; logEk(m.t,apoz.yon,kap,pnl); apoz=null; ist(); pozGun();
    }}
  }}

  if(!apoz&&iIdx<islemler.length){{
    const isl=islemler[iIdx];
    if(m.t>=isl.giris_t){{
      const p=D[coin].params;
      apoz={{...isl,tp_r:p.tp,sl_r:p.sl}};
      iIdx++; logEk(m.t,isl.yon,'ACILDI',null); pozGun();
    }}
  }}

  document.getElementById('pf').style.width=(cIdx/mumlar.length*100).toFixed(1)+'%';
  document.getElementById('mn').textContent=cIdx+'/'+mumlar.length;
  const s=mumlar[cIdx-1],pv=mumlar[cIdx>1?cIdx-2:0];
  document.getElementById('pv').textContent=s.c.toLocaleString();
  const chg=((s.c-pv.c)/pv.c*100).toFixed(2);
  const ce=document.getElementById('pc'); ce.textContent=(chg>=0?'+':'')+chg+'%'; ce.className=chg>=0?'up':'dn';
  if(s.bb_up) document.getElementById('bu').textContent=s.bb_up.toFixed(2);
  if(s.bb_mid) document.getElementById('bm').textContent=s.bb_mid.toFixed(2);
  if(s.bb_low) document.getElementById('bl').textContent=s.bb_low.toFixed(2);
  const mv=s.macd||0; const me=document.getElementById('mv');
  me.textContent=mv.toFixed(4); me.style.color=mv>0?'var(--green)':'var(--red)';

  draw();
  tmr=setTimeout(adm,hiz);
}}

function draw(){{
  if(!mumlar.length)return;
  const W=cc.width,H=cc.height,MW=mc.width,MH=mc.height;
  cx.clearRect(0,0,W,H); mx.clearRect(0,0,MW,MH);
  const vis=Math.min(cIdx,Math.floor(W/6));
  const bas=Math.max(0,cIdx-vis);
  const sl=mumlar.slice(bas,cIdx);
  if(!sl.length)return;
  const allP=[...sl.flatMap(m=>[m.h,m.l]),...sl.filter(m=>m.bb_up).map(m=>m.bb_up),...sl.filter(m=>m.bb_low).map(m=>m.bb_low)];
  const mn=Math.min(...allP)*0.9995,mx2=Math.max(...allP)*1.0005,rng=mx2-mn||1;
  const py=v=>H-((v-mn)/rng)*H*0.92-H*0.04;
  const wm=Math.max(2,Math.floor(W/vis)-1),pd=Math.floor((W/vis-wm)/2);

  cx.strokeStyle='rgba(77,159,255,0.35)'; cx.lineWidth=1;
  ['bb_up','bb_low'].forEach(k=>{{
    cx.beginPath();
    sl.forEach((m,i)=>{{if(!m[k])return;const x=i*(W/vis);i===0?cx.moveTo(x,py(m[k])):cx.lineTo(x,py(m[k]));}}); cx.stroke();
  }});
  cx.setLineDash([4,4]); cx.strokeStyle='rgba(100,100,100,0.4)';
  cx.beginPath(); sl.forEach((m,i)=>{{if(!m.bb_mid)return;const x=i*(W/vis);i===0?cx.moveTo(x,py(m.bb_mid)):cx.lineTo(x,py(m.bb_mid));}}); cx.stroke(); cx.setLineDash([]);

  sl.forEach((m,i)=>{{
    const x=i*(W/vis)+pd,up=m.c>=m.o;
    cx.strokeStyle=up?'var(--up)':'var(--down)'; cx.fillStyle=up?'var(--up)':'var(--down)'; cx.lineWidth=1;
    cx.beginPath(); cx.moveTo(x+wm/2,py(m.h)); cx.lineTo(x+wm/2,py(m.l)); cx.stroke();
    cx.fillRect(x,Math.min(py(m.o),py(m.c)),wm,Math.max(Math.abs(py(m.c)-py(m.o)),1));
  }});

  if(apoz){{
    const tpy=py(apoz.tp),spy=py(apoz.sl);
    cx.setLineDash([5,3]);
    cx.strokeStyle='rgba(0,212,170,0.7)'; cx.lineWidth=1.5;
    cx.beginPath(); cx.moveTo(0,tpy); cx.lineTo(W,tpy); cx.stroke();
    cx.strokeStyle='rgba(255,77,106,0.7)';
    cx.beginPath(); cx.moveTo(0,spy); cx.lineTo(W,spy); cx.stroke();
    cx.setLineDash([]);
    cx.font='bold 9px JetBrains Mono';
    cx.fillStyle='rgba(0,212,170,0.9)'; cx.fillText('TP '+apoz.tp,4,tpy-4);
    cx.fillStyle='rgba(255,77,106,0.9)'; cx.fillText('SL '+apoz.sl,4,spy+11);
  }}

  const macds=sl.map(m=>m.macd||0),mxm=Math.max(...macds.map(Math.abs))||1;
  const myf=v=>MH/2-(v/mxm)*(MH/2-4);
  mx.fillStyle='#0a0c10'; mx.fillRect(0,0,MW,MH);
  mx.strokeStyle='rgba(255,255,255,0.08)'; mx.lineWidth=1;
  mx.beginPath(); mx.moveTo(0,MH/2); mx.lineTo(MW,MH/2); mx.stroke();
  sl.forEach((m,i)=>{{
    const x=i*(MW/vis)+pd,v=m.macd||0,y=myf(v),y0=MH/2;
    mx.fillStyle=v>=0?'rgba(0,200,150,0.7)':'rgba(255,61,90,0.7)';
    mx.fillRect(x,Math.min(y,y0),wm,Math.abs(y-y0)||1);
  }});
}}

function logEk(ts,yon,sonuc,pnl){{
  const d=new Date(ts),s=d.getHours().toString().padStart(2,'0')+':'+d.getMinutes().toString().padStart(2,'0');
  const div=document.createElement('div');
  let cls='li',rs='';
  if(sonuc==='TP'){{cls+=' tp-r';rs=`<span class="res-tp">TP +${{(SER*KAL*(D[coin].params.tp)*100).toFixed(0)}}%</span>`;}}
  else if(sonuc==='SL'){{cls+=' sl-r';rs=`<span class="res-sl">SL -${{(SER*KAL*(D[coin].params.sl)*100).toFixed(0)}}%</span>`;}}
  else{{cls+=' si-r';rs='<span class="res-op">AÇILDI</span>';}}
  const vs=yon==='LONG'?'<span style="color:var(--green)">↑ LONG</span>':'<span style="color:var(--red)">↓ SHORT</span>';
  div.className=cls; div.innerHTML=`<span class="lt">${{s}}</span><span>${{vs}}</span>${{rs}}`;
  const ll=document.getElementById('ll'); ll.insertBefore(div,ll.firstChild);
}}

function ist(){{
  const top=st.tp+st.sl,wr=top>0?(st.tp/top*100).toFixed(0)+'%':'—';
  document.getElementById('st').textContent=top;
  document.getElementById('stp').textContent=st.tp;
  document.getElementById('ssl').textContent=st.sl;
  const we=document.getElementById('sw'); we.textContent=wr;
  we.style.color=top>0?(st.tp/top>=0.65?'var(--green)':'var(--red)'):'var(--yellow)';
  const ne=document.getElementById('sn'),se=document.getElementById('sser');
  ne.textContent=(st.net>=0?'+':'')+st.net.toFixed(1)+'$';
  ne.style.color=st.net>=0?'var(--green)':'var(--red)';
  se.textContent=(SER+st.net).toFixed(1)+'$';
  se.style.color=st.net>=0?'var(--green)':'var(--red)';
}}

function pozGun(){{
  const d=document.getElementById('pb');
  if(!apoz){{d.innerHTML='<div class="label">Açık Pozisyon</div><div style="color:var(--muted);font-size:11px">— yok —</div>';return;}}
  const cls=apoz.yon==='LONG'?'lg':'sh',ok=apoz.yon==='LONG'?'↑':'↓';
  d.innerHTML=`<div class="label">Açık Pozisyon</div>
    <div class="${{cls}}">${{ok}} ${{apoz.yon}}</div>
    <div class="pr"><span style="color:var(--muted)">Giriş</span><span>${{apoz.giris}}</span></div>
    <div class="pr"><span style="color:var(--green)">TP</span><span>${{apoz.tp}}</span></div>
    <div class="pr"><span style="color:var(--red)">SL</span><span>${{apoz.sl}}</span></div>`;
}}

ld(); rsz(); setTimeout(rsz,100);
</script>
</body>
</html>"""

with open('backtest_gorsel.html','w',encoding='utf-8') as f:
    f.write(html)
print("backtest_gorsel.html olusturuldu!")
print("Ac: open backtest_gorsel.html")
