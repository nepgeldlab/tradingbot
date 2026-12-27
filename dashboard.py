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
@media(prefers-color-scheme:dark){:root{color-scheme:dark;--vlak:#191919;--achter:#101010;--tekst:#efefef;--zacht:#a3a3a3;--lijn:#333;--bot:#338ced;--houd:#e76624;--goed:#35c24a;--fout:#f27d7d}}
*{box-sizing:border-box}body{margin:0;background:var(--achter);color:var(--tekst);font:16px/1.5 system-ui,"Segoe UI",sans-serif}
main{max-width:960px;margin:0 auto;padding:28px 16px 60px}h1{font-size:26px;line-height:1.2;margin:0 0 4px}h2{font-size:18px;margin:0}h3{font-size:16px;margin:22px 0 6px}
p{margin:6px 0}.z{color:var(--zacht)}.k{font-size:14px}.op{color:var(--goed)}.neer{color:var(--fout)}
.totaal{font-size:20px;margin:18px 0 16px}.totaal .k{display:inline-block}.kaarten{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:14px}
.kaart,.paneel{background:var(--vlak);border:1px solid var(--lijn);border-radius:10px;padding:18px}
.kaart b.groot{display:block;font-size:30px;line-height:1.25;font-weight:650;margin-top:4px}
dl{margin:14px 0 0;font-size:14px}dt{color:var(--zacht);margin-top:8px}dd{margin:0}
.tabs{display:flex;flex-wrap:wrap;gap:6px;margin:28px 0 12px}.tabs button{font:inherit;font-size:15px;color:var(--tekst);background:none;border:1px solid var(--lijn);border-radius:8px;padding:8px 14px;min-height:44px;cursor:pointer}
.tabs button[aria-selected=true]{background:var(--tekst);color:var(--achter);border-color:var(--tekst)}
.vak{display:inline-block;width:14px;height:3px;border-radius:2px;margin-right:6px;vertical-align:middle}
.melding{border-left:4px solid var(--fout);padding:8px 12px;margin:12px 0;background:var(--achter)}
.schuif{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
th,td{text-align:right;padding:8px;border-bottom:1px solid var(--lijn)}td{white-space:nowrap}th{font-weight:600;color:var(--zacht);vertical-align:bottom}
th:first-child,td:first-child{text-align:left}td:first-child{font-weight:600;white-space:normal}
summary{cursor:pointer;color:var(--zacht);padding:10px 0;font-size:14px}.grafiek{position:relative;margin-top:10px;touch-action:pan-y}svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--zacht);font-size:12px;font-family:inherit}.tip{position:absolute;pointer-events:none;background:var(--vlak);border:1px solid var(--lijn);border-radius:6px;padding:6px 10px;font-size:13px;white-space:nowrap;display:none;top:0}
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
const verschil=x=>Math.abs(x)<.005?'<span class="z">Gelijk aan vasthouden</span>':x>0?`<span class="op">▲ ${eur(x)} beter dan vasthouden</span>`:`<span class="neer">▼ ${eur(-x)} slechter dan vasthouden</span>`;
const eind=p=>p.lijn[p.lijn.length-1];
let nr=0;const grafieken=[];
function grafiek(lijn,naam,wie,jaar){const id='g'+nr++;grafieken.push([id,lijn,wie,jaar]);const e=lijn[lijn.length-1];
 return `<div class="k z"><span class="vak" style="background:var(--bot)"></span>${wie} &nbsp; <span class="vak" style="background:var(--houd)"></span>Vasthouden</div><div class="grafiek" id="${id}" tabindex="0" role="img" aria-label="Waarde van ${esc(naam)}: ${wie} ${eur(e[1])}, vasthouden ${eur(e[2])}. Pijltjestoetsen tonen een dag."></div>`}
function teken(id,L,wie,jaar){const el=document.getElementById(id);if(!el.clientWidth)return;
 const W=el.clientWidth,H=220,l=52,r=12,t=12,b=26,w=L.flatMap(x=>[x[1],x[2]]).concat(jaar?[]:[D.start]);
 let lo=Math.min(...w),hi=Math.max(...w);const ru=Math.max((hi-lo)*.08,.5);lo=Math.max(0,lo-ru);hi+=ru;
 const ts=L.map(x=>+new Date(x[0])),x=i=>l+(L.length<2?.5:(ts[i]-ts[0])/(ts[ts.length-1]-ts[0]))*(W-l-r),y=v=>t+(hi-v)/(hi-lo)*(H-t-b);
 const ruw=(hi-lo)/4,e=10**Math.floor(Math.log10(ruw)),st=[1,2,5,10].map(k=>k*e).find(k=>k>=ruw);let s='';
 for(let v=Math.ceil(lo/st)*st;v<=hi;v+=st)s+=`<line x1="${l}" x2="${W-r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--lijn)"/><text x="${l-6}" y="${y(v)+4}" text-anchor="end">€ ${v.toLocaleString('nl-NL',{maximumFractionDigits:st<1?1:0})}</text>`;
 [0,L.length-1].forEach((i,k)=>{if(k&&L.length<2)return;s+=`<text x="${L.length<2?x(0):k?W-r:l}" y="${H-6}" text-anchor="${L.length<2?'middle':k?'end':'start'}">${dat(L[i][0],jaar)}</text>`});
 [[2,'--houd'],[1,'--bot']].forEach(([k,c])=>{s+=L.length<2?`<circle cx="${x(0)}" cy="${y(L[0][k])}" r="4.5" fill="var(${c})" stroke="var(--vlak)" stroke-width="2"/>`:`<path d="M${L.map((q,i)=>x(i).toFixed(1)+','+y(q[k]).toFixed(1)).join('L')}" fill="none" stroke="var(${c})" stroke-width="2" stroke-linejoin="round"/>`});
 el.innerHTML=`<svg viewBox="0 0 ${W} ${H}" aria-hidden="true">${s}<line class="kr" y1="${t}" y2="${H-b}" stroke="var(--zacht)" visibility="hidden"/></svg><div class="tip"></div>`;
 const kr=el.querySelector('.kr'),tip=el.querySelector('.tip');let nu=L.length-1;
 const toon=i=>{nu=i;const px=x(i);kr.setAttribute('x1',px);kr.setAttribute('x2',px);kr.setAttribute('visibility','visible');tip.style.display='block';tip.innerHTML=`${dat(L[i][0],true)}<br>${wie} <b>${eur(L[i][1])}</b><br>Vasthouden <b>${eur(L[i][2])}</b>`;const br=tip.offsetWidth;tip.style.left=(px+12+br>W?px-12-br:px+12)+'px'};
 const weg=()=>{kr.setAttribute('visibility','hidden');tip.style.display='none'};
 el.onpointermove=e=>{const p=e.clientX-el.getBoundingClientRect().left;let q=0;L.forEach((_,i)=>{if(Math.abs(x(i)-p)<Math.abs(x(q)-p))q=i});toon(q)};el.onpointerleave=weg;el.onblur=weg;
 el.onkeydown=e=>{const s=e.key=='ArrowLeft'?-1:e.key=='ArrowRight'?1:0;if(s){e.preventDefault();toon(Math.min(L.length-1,Math.max(0,nu+s)))}}}
function meldingen(p){return (p.fout?`<div class="melding"><b>Laatste keer overgeslagen.</b> ${esc(p.fout)}</div>`:'')+(p.gestopt?`<div class="melding"><b>Noodrem.</b> Gestopt op ${dat(p.gestopt,true)} na meer dan ${deel(p.noodrem)} verlies.</div>`:'')}
function kaart(p){let h=`<div class="kaart"><h2>${esc(p.naam)}</h2>`;
 if(!p.lijn.length)return h+meldingen(p)+'<p class="z">Nog geen resultaten.</p></div>';
 const e=eind(p),o=p.orders||{kopen:[],verkopen:[]},v=p.voorspellingen,top=v.length?v.reduce((a,b)=>b[1]>a[1]?b:a):null;
 h+=`<b class="groot">${eur(e[1])}</b><div class="k">${verschil(e[1]-e[2])}</div>${meldingen(p)}<dl><dt>Heeft nu</dt><dd>${p.bezit.length?lijst(p.bezit.map(b=>esc(b[0]))):'Alleen geld'}</dd>`;
 if(p.soort=='aandelen'&&(o.kopen.length||o.verkopen.length))h+=`<dt>Volgende beursdag</dt><dd>${[o.verkopen.length?'Verkoopt '+lijst(o.verkopen.map(esc)):'',o.kopen.length?'Koopt '+lijst(o.kopen.map(esc)):''].filter(Boolean).join('. ')}</dd>`;
 if(top)h+=`<dt>${v.length>1?'Hoogste kans op stijging volgens de AI':'Kans op stijging volgens de AI'}</dt><dd>${esc(top[0])}: ${deel(top[1])}</dd>`;
 return h+'</dl></div>'}
const kop='<tr><th>Naam</th><th>Kans op stijging, volgende dag</th><th>Meestal tussen</th><th>Verwacht over 10 dagen</th><th>Eerder goed</th></tr>';
const rijen=v=>v.map(x=>`<tr><td>${esc(x[0])}</td><td>${deel(x[1])}</td><td>${pct(x[3])} tot ${pct(x[4])}</td><td>${pct(x[5])}</td><td>${x[6][1]?x[6][0]+' van '+x[6][1]:'nog geen'}</td></tr>`).join('');
const tabel=(k,r)=>`<div class="schuif"><table>${k}${r}</table></div>`;
function potje(p){if(!p.lijn.length)return '<p class="z">Nog geen resultaten.</p>';
 const e=eind(p),v=p.voorspellingen.slice().sort((a,b)=>b[1]-a[1]);
 let h=`<p>De bot heeft ${eur(e[1])}, vasthouden zou ${eur(e[2])} zijn. ${p.bezit.length?'In bezit: '+lijst(p.bezit.map(b=>`${esc(b[0])} (${eur(b[1])})`))+'. ':''}In kas: ${eur(p.geld)}.</p>`+grafiek(p.lijn,p.naam,'Bot');
 h+=`<h3>Wat de AI verwacht</h3><p class="k z">${p.strategie=='boekregel'?'Alleen om te bekijken: de bot handelt op de simpele boekregel. ':''}Rond de 50% is een muntje opgooien.${p.raak&&p.raak[1]?` Tot nu toe zat de AI ${deel(p.raak[0]/p.raak[1])} van de keren goed (${p.raak[2]} ${p.raak[2]==1?'dag':'dagen'}).`:''}</p>`+tabel(kop,rijen(v.slice(0,6)));
 if(v.length>6)h+=`<details><summary>Toon de andere ${v.length-6}</summary>${tabel(kop,rijen(v.slice(6)))}</details>`;
 if(p.transacties.length)h+=`<details><summary>Laatste transacties</summary>${tabel('<tr><th>Datum</th><th>Actie</th><th>Naam</th><th>Bedrag</th></tr>',p.transacties.map(x=>`<tr><td>${dat(x[0],true)}</td><td>${esc(x[1])}</td><td>${esc(x[2])}</td><td>${eur(x[3])}</td></tr>`).join(''))}</details>`;
 return h+`<details><summary>Waarde per dag</summary>${tabel('<tr><th>Datum</th><th>Bot</th><th>Vasthouden</th></tr>',p.lijn.slice(-60).reverse().map(x=>`<tr><td>${dat(x[0],true)}</td><td>${eur(x[1])}</td><td>${eur(x[2])}</td></tr>`).join(''))}</details>`}
function test(T){const P=D.potjes.filter(p=>T.potjes[p.sleutel]),R=k=>P.map(p=>T.potjes[p.sleutel][k]);
 const rij=(n,k)=>`<tr><td>${n}</td>${R(k).map(x=>`<td>${x==null?'geen':eur(x)}</td>`).join('')}</tr>`;
 let h='<p>Wat zou € 50 in het verleden zijn geworden? Dit zegt weinig over later.</p>'+tabel(`<tr><th>Aanpak</th>${P.map(p=>`<th>${esc(p.naam)}<br>sinds ${T.potjes[p.sleutel].van.slice(0,4)}</th>`).join('')}</tr>`,rij('Boekregel','boekregel')+rij('AI','bot')+rij('Vasthouden','vasthouden')+rij('Willekeurig handelen','willekeurig'));
 h+='<p class="k z">Bij aandelen en memecoins valt dit te mooi uit: de lijst bestaat uit namen die nu nog groot zijn. De noodrem telt niet mee.</p><details><summary>Grafieken en details van de AI</summary>';
 P.forEach(p=>{const r=T.potjes[p.sleutel];h+=`<h3>${esc(p.naam)}</h3>`+grafiek(r.lijn,p.naam,'AI',true)+`<p class="k">Laatste 12 maanden: AI ${pct(r.jaar_bot)}, vasthouden ${pct(r.jaar_vasthouden)}. Richting goed: ${deel(r.raak,1)}. Grootste daling: AI ${pct(r.daling_bot,0)}, vasthouden ${pct(r.daling_vasthouden,0)}. Zonder boekregels had de AI ${eur(r.zonder_regels)}.</p>`});
 return h+'</details>'}
const vol=D.potjes.filter(p=>p.lijn.length);let h='<h1>Tradingbot met nepgeld</h1>';
if(D.bijgewerkt){const u=new Date(D.bijgewerkt);h+=`<p class="z k">Bijgewerkt op ${u.toLocaleString('nl-NL',{day:'numeric',month:'long',hour:'2-digit',minute:'2-digit'})}. Elk potje begon met ${eur(D.start)}.</p>`;
 if(Date.now()-u>40*36e5)h+='<div class="melding"><b>De bot heeft al meer dan een dag niet gedraaid.</b> Kijk op GitHub bij Actions of er iets misging.</div>'}
if(vol.length==D.potjes.length){const a=vol.reduce((s,p)=>s+eind(p)[1],0),b=vol.reduce((s,p)=>s+eind(p)[2],0);h+=`<p class="totaal">Samen: <b>${eur(a)}</b> van ${eur(D.start*vol.length)}. <span class="k">${verschil(a-b)}</span></p>`}
h+=`<div class="kaarten">${D.potjes.map(kaart).join('')}</div>`;
const T=D.potjes.map(p=>[p.naam,potje(p)]);if(D.test&&Object.keys(D.test.potjes).length)T.push(['Test op oude koersen',test(D.test)]);
h+=`<div class="tabs" role="tablist" aria-label="Details">${T.map((t,i)=>`<button role="tab" id="t${i}" aria-controls="p${i}">${esc(t[0])}</button>`).join('')}</div>`+T.map((t,i)=>`<section class="paneel" role="tabpanel" id="p${i}" aria-labelledby="t${i}">${t[1]}</section>`).join('');
m.innerHTML=h+'<p class="k z">Dit is een experiment, geen koopadvies. Aandelen tellen de koersbeweging in dollars, zonder wisselkoers. Kosten zijn een schatting.</p>';
const alles=()=>grafieken.forEach(g=>teken(...g)),knop=[...document.querySelectorAll('.tabs button')];
const kies=i=>{knop.forEach((k,j)=>{k.setAttribute('aria-selected',i==j);k.tabIndex=i==j?0:-1;document.getElementById('p'+j).hidden=i!=j});alles()};
knop.forEach((k,i)=>{k.onclick=()=>kies(i);k.onkeydown=e=>{const s=e.key=='ArrowLeft'?-1:e.key=='ArrowRight'?1:0;if(s){const n=(i+s+knop.length)%knop.length;kies(n);knop[n].focus()}}});
document.querySelectorAll('details').forEach(d=>d.ontoggle=alles);kies(0);let q;addEventListener('resize',()=>{clearTimeout(q);q=setTimeout(alles,150)});
</script></body></html>
"""

if __name__ == "__main__":
    maak()
