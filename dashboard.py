"""Maakt site/index.html van de opgeslagen resultaten."""
import json

import pandas as pd

import bot


def lees_csv(pad):
    return pd.read_csv(pad) if pad.exists() else pd.DataFrame()


def verzamel():
    stand = json.loads(bot.STAND.read_text(encoding="utf-8")) if bot.STAND.exists() else None
    test = json.loads(bot.TESTUITSLAG.read_text(encoding="utf-8")) if bot.TESTUITSLAG.exists() else None
    w, v, tr = lees_csv(bot.WAARDE), lees_csv(bot.VOORSPELLINGEN), lees_csv(bot.TRANSACTIES)
    uit = dict(start=bot.STARTGELD, bijgewerkt=stand and stand["bijgewerkt"], gestart=stand and stand["gestart"],
               test=test, potjes=[])
    for sleutel, cfg in bot.POTJES.items():
        r = stand["potjes"][sleutel] if stand else {}
        p = dict(sleutel=sleutel, naam=cfg["naam"], soort=cfg["soort"], strategie=cfg["strategie"],
                 noodrem=cfg["noodrem"], fout=r.get("fout"), gestopt=r.get("gestopt"), dag=r.get("laatste_dag"),
                 orders=r.get("orders"), lijn=[], voorspellingen=[], transacties=[], bezit=[])
        if r.get("keuze"):
            p["patroon"] = r["keuze"]["modellen"][str(bot.VOORUIT)]
            p["gemiddelde"] = not r["keuze"]["modellen"]["1"]["gewicht"]
        prijzen = r.get("prijzen", {})
        for a, n in (r.get("bot", {}).get("bezit") or {}).items():
            p["bezit"].append([a, round(n * prijzen.get(a, 0), 2)])
        p["geld"] = round(r.get("bot", {}).get("geld", bot.STARTGELD), 2)
        if len(w):
            p["lijn"] = w[w["potje"] == sleutel][["datum", "bot", "vasthouden"]].values.tolist()
        if len(v):
            d = v[v["potje"] == sleutel]
            klaar = d[d["uitkomst"].notna()]
            raak = (klaar["kans"] > 0.5) == (klaar["uitkomst"] > 0)
            p["raak"] = [int(raak.sum()), len(klaar), int(klaar["datum"].nunique())]
            per = {a: [int(g.sum()), len(g)] for a, g in raak.groupby(klaar["naam"])}
            nu = d[d["datum"] == d["datum"].max()].sort_values("verwacht10", ascending=False)
            p["voorspellingen"] = [[x.naam, x.kans, x.verwacht, x.laag, x.hoog, x.verwacht10,
                                    per.get(x.naam, [0, 0])] for x in nu.itertuples()]
        if len(tr):
            t = tr[tr["potje"] == sleutel].tail(15).iloc[::-1]
            p["transacties"] = [[x.datum, x.actie, x.naam, float(x.bedrag)] for x in t.itertuples()]
        uit["potjes"].append(p)
    return uit


def maak():
    data = json.dumps(verzamel(), ensure_ascii=False).replace("</", "<\\/").replace("NaN", "null")
    site = bot.MAP / "site"
    site.mkdir(exist_ok=True)
    (site / "index.html").write_text(PAGINA.replace("__DATA__", data), encoding="utf-8")
    print("Dashboard gemaakt: site/index.html")


PAGINA = r"""<!DOCTYPE html>
<html lang="nl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Tradingbot met nepgeld</title>
<style>
:root{color-scheme:light;--vlak:#fff;--achter:#f5f5f3;--tekst:#191919;--zacht:#666;--lijn:#e3e3df;--bot:#257de0;--houd:#f47230;--goed:#006c10;--fout:#b92728}
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--vlak:#191919;--achter:#101010;--tekst:#efefef;--zacht:#9c9c9c;--lijn:#333;--bot:#338ced;--houd:#e76624;--goed:#35c24a;--fout:#f27d7d}}
*{box-sizing:border-box}body{margin:0;background:var(--achter);color:var(--tekst);font:16px/1.5 system-ui,"Segoe UI",sans-serif}
main{max-width:920px;margin:0 auto;padding:28px 16px 60px}h1{font-size:28px;line-height:1.2;margin:0 0 4px}h2{font-size:21px;margin:0}h3{font-size:16px;margin:24px 0 6px}
p{margin:6px 0}.zacht{color:var(--zacht)}.klein{font-size:14px}
section{background:var(--vlak);border:1px solid var(--lijn);border-radius:10px;padding:20px;margin-top:20px}
.stand{display:flex;flex-wrap:wrap;gap:8px 36px;margin:12px 0 4px}.stand b{display:block;font-size:26px;line-height:1.25;font-weight:650}
.stand span{font-size:14px;color:var(--zacht)}.vak{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
.melding{border-left:4px solid var(--fout);padding:8px 12px;margin:12px 0;background:var(--achter)}
.schuif{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:7px 8px;border-bottom:1px solid var(--lijn);white-space:nowrap}th{font-weight:600;color:var(--zacht);white-space:normal;vertical-align:bottom}
th:first-child,td:first-child{text-align:left;font-weight:600}
summary{cursor:pointer;color:var(--zacht);padding:8px 0;font-size:14px}.grafiek{position:relative;margin-top:10px;touch-action:pan-y}svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--zacht);font-size:12px;font-family:inherit}.tip{position:absolute;pointer-events:none;background:var(--vlak);border:1px solid var(--lijn);border-radius:6px;padding:6px 10px;font-size:13px;white-space:nowrap;display:none;top:0;box-shadow:0 2px 8px #0002}
:focus-visible{outline:2px solid var(--bot);outline-offset:2px}
</style></head><body><main id="m"></main>
<script id="d" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('d').textContent),m=document.getElementById('m');
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const eur=x=>new Intl.NumberFormat('nl-NL',{style:'currency',currency:'EUR'}).format(x);
const pct=(x,n=1)=>new Intl.NumberFormat('nl-NL',{style:'percent',minimumFractionDigits:n,maximumFractionDigits:n,signDisplay:'exceptZero'}).format(x);
const deel=(x,n=0)=>new Intl.NumberFormat('nl-NL',{style:'percent',maximumFractionDigits:n}).format(x);
const dat=(s,jaar)=>new Date(s+'T12:00:00Z').toLocaleDateString('nl-NL',{day:'numeric',month:'short',...(jaar?{year:'numeric'}:{})});
const lijst=a=>a.length<2?a.join(''):a.slice(0,-1).join(', ')+' en '+a[a.length-1];
let nr=0;const grafieken=[];
function grafiek(lijn,naam,jaar){const id='g'+nr++;grafieken.push([id,lijn,jaar]);
 return `<div class="klein zacht"><span class="vak" style="background:var(--bot)"></span>Bot &nbsp; <span class="vak" style="background:var(--houd)"></span>Kopen en vasthouden</div><div class="grafiek" id="${id}" tabindex="0" role="img" aria-label="Waarde van ${esc(naam)}: bot ${eur(lijn[lijn.length-1][1])}, vasthouden ${eur(lijn[lijn.length-1][2])}. Pijltjestoetsen tonen een dag."></div>`}
function teken(id,L,jaar){const el=document.getElementById(id),W=Math.max(300,el.clientWidth),H=230,l=48,r=12,t=12,b=26;
 const w=L.flatMap(x=>[x[1],x[2]]).concat(jaar?[]:[D.start]);let lo=Math.min(...w),hi=Math.max(...w);const ru=Math.max((hi-lo)*.08,.5);lo=Math.max(0,lo-ru);hi+=ru;
 const ts=L.map(x=>+new Date(x[0])),x=i=>l+(L.length<2?.5:(ts[i]-ts[0])/(ts[ts.length-1]-ts[0]))*(W-l-r),y=v=>t+(hi-v)/(hi-lo)*(H-t-b);
 const ruw=(hi-lo)/4,e=10**Math.floor(Math.log10(ruw)),st=[1,2,5,10].map(k=>k*e).find(k=>k>=ruw);let s='';
 for(let v=Math.ceil(lo/st)*st;v<=hi;v+=st)s+=`<line x1="${l}" x2="${W-r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--lijn)"/><text x="${l-6}" y="${y(v)+4}" text-anchor="end">€ ${v.toLocaleString('nl-NL',{maximumFractionDigits:st<1?1:0})}</text>`;
 [0,L.length-1].forEach((i,k)=>{if(k&&L.length<2)return;s+=`<text x="${L.length<2?x(0):k?W-r:l}" y="${H-6}" text-anchor="${L.length<2?'middle':k?'end':'start'}">${dat(L[i][0],jaar)}</text>`});
 [[2,'--houd'],[1,'--bot']].forEach(([k,c])=>{s+=L.length<2?`<circle cx="${x(0)}" cy="${y(L[0][k])}" r="4.5" fill="var(${c})" stroke="var(--vlak)" stroke-width="2"/>`:`<path d="M${L.map((q,i)=>x(i).toFixed(1)+','+y(q[k]).toFixed(1)).join('L')}" fill="none" stroke="var(${c})" stroke-width="2" stroke-linejoin="round"/>`});
 el.innerHTML=`<svg viewBox="0 0 ${W} ${H}" aria-hidden="true">${s}<line class="k" y1="${t}" y2="${H-b}" stroke="var(--zacht)" visibility="hidden"/></svg><div class="tip"></div>`;
 const k=el.querySelector('.k'),tip=el.querySelector('.tip');let nu=L.length-1;
 const toon=i=>{nu=i;const px=x(i);k.setAttribute('x1',px);k.setAttribute('x2',px);k.setAttribute('visibility','visible');tip.style.display='block';tip.innerHTML=`${dat(L[i][0],true)}<br>Bot <b>${eur(L[i][1])}</b><br>Vasthouden <b>${eur(L[i][2])}</b>`;const b=tip.offsetWidth;tip.style.left=(px+12+b>W?px-12-b:px+12)+'px'};
 const weg=()=>{k.setAttribute('visibility','hidden');tip.style.display='none'};
 el.onpointermove=e=>{const p=e.clientX-el.getBoundingClientRect().left;let q=0;L.forEach((_,i)=>{if(Math.abs(x(i)-p)<Math.abs(x(q)-p))q=i});toon(q)};el.onpointerleave=weg;el.onblur=weg;
 el.onkeydown=e=>{const s=e.key=='ArrowLeft'?-1:e.key=='ArrowRight'?1:0;if(s){e.preventDefault();toon(Math.min(L.length-1,Math.max(0,nu+s)))}}}
function rijen(v){return v.map(x=>`<tr><td>${esc(x[0])}</td><td>${deel(x[1],1)}</td><td>${pct(x[2],2)}</td><td>${pct(x[3])} tot ${pct(x[4])}</td><td>${pct(x[5])}</td><td>${x[6][1]?x[6][0]+' van '+x[6][1]:'nog geen'}</td></tr>`).join('')}
const kop='<tr><th>Naam</th><th>Kans op stijging, volgende dag</th><th>Verwachte beweging</th><th>Meestal tussen</th><th>Verwacht over 10 dagen</th><th>Eerder goed</th></tr>';
function potje(p){let h=`<section><h2>${esc(p.naam)}</h2>`;
 if(p.fout)h+=`<div class="melding"><b>Laatste keer overgeslagen.</b> ${esc(p.fout)}</div>`;
 if(p.gestopt)h+=`<div class="melding"><b>Noodrem.</b> Dit potje verloor meer dan ${deel(p.noodrem)} en is gestopt op ${dat(p.gestopt,true)}.</div>`;
 if(!p.lijn.length)return h+'<p class="zacht">Nog geen resultaten. Dit potje begint na de eerste gelukte keer.</p></section>';
 const e=p.lijn[p.lijn.length-1];
 h+=`<div class="stand"><div><span>Bot</span><b>${eur(e[1])}</b><span>${pct(e[1]/D.start-1)}</span></div><div><span>Kopen en vasthouden</span><b>${eur(e[2])}</b><span>${pct(e[2]/D.start-1)}</span></div>`;
 if(p.raak&&p.raak[1])h+=`<div><span>Richting goed voorspeld</span><b>${deel(p.raak[0]/p.raak[1])}</b><span>${p.raak[2]} ${p.raak[2]==1?'dag':'dagen'}, gokken is ongeveer 50%</span></div>`;
 h+='</div>';
 h+=`<p>${p.bezit.length?'In bezit: '+lijst(p.bezit.map(b=>`<b>${esc(b[0])}</b> (${eur(b[1])})`))+'. ':'De bot heeft nu niets in bezit. '}Nepgeld in kas: ${eur(p.geld)}.</p>`;
 const o=p.orders||{kopen:[],verkopen:[]},later=p.soort=='aandelen';
 if(o.kopen.length||o.verkopen.length)h+=`<p>${later?'Bij de volgende opening van de beurs':'Laatste besluit'}: ${lijst([...o.verkopen.map(a=>'verkoop '+esc(a)),...o.kopen.map(a=>'koop '+esc(a))])}.</p>`;
 if(p.strategie=='boekregel')h+='<p class="zacht klein">Dit potje volgt de simpele boekregel. De voorspellingen zijn alleen om te bekijken.</p>';
 else if(p.patroon&&!p.patroon.gewicht&&!p.gestopt)h+='<p class="zacht klein">De AI vindt nu geen patroon dat ook op nieuwe koersen klopt. Daarom koopt hij niets.</p>';
 h+=grafiek(p.lijn,p.naam);
 h+=`<h3>Voorspelling na de dag van ${dat(p.dag)}</h3><div class="schuif"><table>${kop}${rijen(p.voorspellingen.slice(0,6))}</table></div>`;
 if(p.gemiddelde)h+='<p class="zacht klein">De kansen zijn nu gewoon het gemiddelde uit het verleden, omdat de AI geen betrouwbaar signaal voor de volgende dag vindt.</p>';
 if(p.voorspellingen.length>6)h+=`<details><summary>Toon de andere ${p.voorspellingen.length-6}</summary><div class="schuif"><table>${kop}${rijen(p.voorspellingen.slice(6))}</table></div></details>`;
 if(p.transacties.length)h+=`<details><summary>Laatste transacties</summary><div class="schuif"><table><tr><th>Datum</th><th>Actie</th><th>Naam</th><th>Bedrag</th></tr>${p.transacties.map(x=>`<tr><td>${dat(x[0],true)}</td><td>${esc(x[1])}</td><td>${esc(x[2])}</td><td>${eur(x[3])}</td></tr>`).join('')}</table></div></details>`;
 h+=`<details><summary>Waarde per dag</summary><div class="schuif"><table><tr><th>Datum</th><th>Bot</th><th>Vasthouden</th></tr>${p.lijn.slice(-60).reverse().map(x=>`<tr><td>${dat(x[0],true)}</td><td>${eur(x[1])}</td><td>${eur(x[2])}</td></tr>`).join('')}</table></div></details>`;
 return h+'</section>'}
function test(T){let h='<section><h2>Test op oude koersen</h2><p class="zacht">Zo had deze aanpak het in het verleden gedaan met € 50. Zegt weinig over later. De noodrem telt hier niet mee.</p>';
 D.potjes.forEach(p=>{const r=T.potjes[p.sleutel];if(!r)return;
 const R=[['Bot',r.bot],['Kopen en vasthouden',r.vasthouden],['Simpele boekregel',r.boekregel],['Bot zonder boekregels',r.zonder_regels]];
 if(r.willekeurig!=null)R.push(['Willekeurige bot (middelste)',r.willekeurig]);if(r.indexfonds)R.push(['Indexfonds S&P 500',r.indexfonds]);
 h+=`<h3>${esc(p.naam)}, ${dat(r.van,true)} tot ${dat(r.tot,true)}</h3>`+grafiek(r.lijn,p.naam,true)+`<div class="schuif"><table><tr><th>Aanpak</th><th>€ 50 werd</th></tr>${R.map(x=>`<tr><td>${esc(x[0])}</td><td>${eur(x[1])}</td></tr>`).join('')}</table></div>`;
 h+=`<p class="klein">Laatste 12 maanden: bot ${pct(r.jaar_bot)}, vasthouden ${pct(r.jaar_vasthouden)}. In ${r.kwartalen_beter} van de ${r.kwartalen} periodes van 3 maanden was de bot beter. Richting goed: ${deel(r.raak,1)} (marge ${deel(r.raak_marge,1)}). Altijd "omhoog" zeggen gaf ${deel(r.altijd_omhoog,1)}. Grootste daling: bot ${pct(r.daling_bot,0)}, vasthouden ${pct(r.daling_vasthouden,0)}. Aankopen: ${r.kopen}.</p>`});
 return h+'<p class="klein zacht">Bij aandelen en memecoins valt de test te mooi uit: de lijst bestaat uit namen die nu nog groot zijn. Memecoins die verdwenen, zitten er niet in.</p></section>'}
let h='<h1>Tradingbot met nepgeld</h1>';
if(D.bijgewerkt){const u=new Date(D.bijgewerkt);h+=`<p class="zacht">Bijgewerkt op ${u.toLocaleString('nl-NL',{day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'})}. Elk potje begon met ${eur(D.start)}.</p>`;
 if(Date.now()-u>40*36e5)h+='<div class="melding"><b>De bot heeft al meer dan een dag niet gedraaid.</b> Kijk op GitHub bij Actions of er iets misging.</div>'}
h+=D.potjes.map(potje).join('');if(D.test&&Object.keys(D.test.potjes).length)h+=test(D.test);
h+='<p class="klein zacht">Dit is een experiment, geen koopadvies. Aandelen tellen de koersbeweging in dollars, zonder wisselkoers. Kosten zijn een schatting.</p>';
m.innerHTML=h;const alles=()=>grafieken.forEach(g=>teken(...g));alles();let q;addEventListener('resize',()=>{clearTimeout(q);q=setTimeout(alles,150)});
</script></body></html>
"""

if __name__ == "__main__":
    maak()
