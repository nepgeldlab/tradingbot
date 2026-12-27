"""
Tradingbot 2.0: een experiment met NEPGELD. Er wordt nooit echt iets gekocht of verkocht.

  python bot.py dag    voorspellen en nephandelen (GitHub doet dit elke nacht)
  python bot.py test   de aanpak testen op oude koersen (duurt een paar minuten)

De instellingen staan hieronder. Verander ze niet tijdens een meting:
een aanpassing is een nieuwe versie met een nieuwe start.
"""
import csv
import json
import math
import sys
import time
import urllib.request
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

warnings.filterwarnings("ignore", category=FutureWarning)

# ------------------------------------------------------------------ instellingen
STARTGELD = 50.0
VOORUIT = 10           # koopt en verkoopt op de verwachting voor zoveel dagen (een dag is te kort voor de kosten)
HERTRAIN = 30          # elke 30 dagen kiest de bot opnieuw welk model mag meedoen
LEERDAGEN = 1000       # hoeveel dagen geschiedenis het model gebruikt
MIN_LEERDAGEN = 400

# strategie: "ai" of "boekregel" (koop de sterkste stijger zolang die boven zijn 50-daags gemiddelde ligt)
POTJES = {
    "bitcoin": dict(
        naam="Bitcoin", strategie="boekregel", soort="crypto", activa=["BTC"], max_posities=1,
        max_deel=1.0, kosten=0.003, noodrem=0.25),
    "aandelen": dict(
        naam="Amerikaanse aandelen", strategie="boekregel", soort="aandelen", max_posities=3,
        max_deel=1 / 3, kosten=0.002, noodrem=0.25,
        activa=["AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "BRK-B", "JPM", "V",
                "UNH", "XOM", "JNJ", "PG", "HD", "KO", "PEP", "COST", "WMT", "DIS",
                "NFLX", "AMD", "INTC", "CSCO", "BA", "CAT", "MCD", "NKE", "PFE", "T"]),
    "memecoins": dict(
        naam="Memecoins", strategie="boekregel", soort="crypto", max_posities=1,
        max_deel=0.5, kosten=0.005, noodrem=0.40,
        activa=["DOGE", "SHIB", "PEPE", "BONK", "FLOKI", "WIF"]),
}
KRAKEN = {"BTC": "XBTEUR", "DOGE": "XDGEUR"}  # de rest heet daar gewoon NAAM + EUR
INDEXFONDS = "SPY"

MAP = Path(__file__).resolve().parent
DATA = MAP / "data"
STAND = DATA / "stand.json"
VOORSPELLINGEN = DATA / "voorspellingen.csv"
WAARDE = DATA / "waarde.csv"
TRANSACTIES = DATA / "transacties.csv"
TESTUITSLAG = DATA / "test.json"


# ------------------------------------------------------------------ koersen ophalen
def lees_url(url, pogingen=3):
    for poging in range(pogingen):
        try:
            verzoek = urllib.request.Request(url, headers={"User-Agent": "tradingbot-experiment"})
            with urllib.request.urlopen(verzoek, timeout=30) as antwoord:
                return json.load(antwoord)
        except Exception:
            if poging == pogingen - 1:
                raise
            time.sleep(3 * (poging + 1))


def bitvavo(munt, alles):
    basis = f"https://api.bitvavo.com/v2/{munt}-EUR/candles?interval=1d&limit=1440"
    rijen = {int(k[0]): [float(x) for x in k[1:6]] for k in lees_url(basis)}
    while alles and rijen:
        oudste = min(rijen)
        nieuw = []
        for einde in (oudste - 1, oudste):  # de site is streng over het exacte tijdstip
            try:
                nieuw = [k for k in lees_url(f"{basis}&end={einde}", 1) if int(k[0]) < oudste]
                break
            except Exception:
                continue
        if not nieuw:
            break
        rijen.update({int(k[0]): [float(x) for x in k[1:6]] for k in nieuw})
        time.sleep(0.3)
    return rijen


def kraken(munt):
    paar = KRAKEN.get(munt, f"{munt}EUR")
    antwoord = lees_url(f"https://api.kraken.com/0/public/OHLC?pair={paar}&interval=1440")
    if antwoord.get("error"):
        raise ValueError(str(antwoord["error"]))
    reeks = next(v for k, v in antwoord["result"].items() if k != "last")
    # tijd, open, hoog, laag, slot, gemiddelde, volume, aantal
    return {int(k[0]) * 1000: [float(k[1]), float(k[2]), float(k[3]), float(k[4]), float(k[6])]
            for k in reeks}


def haal_crypto(munten, alles=False):
    """Koersen per dag in euro. De laatste rij is de dag van nu: die heeft alleen een opening."""
    delen, prijs_nu, mislukt = {}, {}, []
    vandaag = pd.Timestamp(datetime.now(timezone.utc).date())
    for munt in munten:
        rijen = None
        for bron in (lambda: bitvavo(munt, alles), lambda: kraken(munt)):
            try:
                rijen = bron()
                if rijen:
                    break
            except Exception as fout:
                print(f"  {munt}: bron werkte niet ({fout})")
        if not rijen:
            mislukt.append(munt)
            continue
        df = pd.DataFrame.from_dict(rijen, orient="index",
                                    columns=["open", "hoog", "laag", "slot", "volume"])
        df.index = pd.to_datetime(df.index, unit="ms").normalize()
        df = df.sort_index()
        if df.index[-1] < vandaag - timedelta(days=1):
            print(f"  {munt}: koersen zijn verouderd")
            mislukt.append(munt)
            continue
        prijs_nu[munt] = float(df["slot"].iloc[-1])
        delen[munt] = df
    if not delen:
        raise RuntimeError("Geen enkele koers gevonden bij Bitvavo of Kraken")
    p = {v: pd.DataFrame({m: d[v] for m, d in delen.items()}) for v in ("open", "slot", "volume")}
    # Dagen zonder handel krijgen de laatste slotkoers. Daarna: de lopende dag is nog niet af.
    index = pd.date_range(p["open"].index.min(), vandaag)
    slot = p["slot"].reindex(index).ffill(limit=5)
    open_ = p["open"].reindex(index).fillna(slot.shift(1))
    volume = p["volume"].reindex(index)
    slot.loc[vandaag] = np.nan
    volume.loc[vandaag] = np.nan
    return dict(open=open_, slot=slot, volume=volume, prijs_nu=prijs_nu, mislukt=mislukt)


def haal_aandelen(namen, jaren):
    import yfinance as yf
    ny = datetime.now(ZoneInfo("America/New_York"))
    df, laatste_fout = None, None
    for poging in range(4):
        try:
            df = yf.download(list(namen), start=str((ny - timedelta(days=365 * jaren)).date()), interval="1d", auto_adjust=True,
                             progress=False, threads=False, group_by="column")
            goed = [n for n in namen if n in df["Close"] and df["Close"][n].notna().sum() > 100]
            if len(goed) >= 0.8 * len(namen):
                break
            laatste_fout = f"maar {len(goed)} van de {len(namen)} aandelen gevonden"
        except Exception as fout:
            laatste_fout = fout
        df = None
        time.sleep(20 * (poging + 1))
    if df is None:
        raise RuntimeError(f"Yahoo gaf geen bruikbare koersen: {laatste_fout}")
    df.index = pd.to_datetime(df.index).tz_localize(None).normalize()
    if df.index[-1].date() == ny.date() and ny.hour * 60 + ny.minute < 16 * 60 + 15:
        df = df.iloc[:-1]  # beursdag is nog bezig
    df = df[df["Close"][goed].notna().mean(axis=1) > 0.5]
    return dict(open=df["Open"][goed], slot=df["Close"][goed].ffill(limit=3),
                volume=df["Volume"][goed], prijs_nu={},
                mislukt=[n for n in namen if n not in goed])


def beurs_is_open():
    ny = datetime.now(ZoneInfo("America/New_York"))
    return ny.weekday() < 5 and 9 * 60 + 30 <= ny.hour * 60 + ny.minute < 16 * 60 + 15


# ------------------------------------------------------------------ wat het model ziet
BASIS = ["dag1", "dag2", "dag3", "week", "onrust_verschil", "markt1", "markt5"]
BOEKREGELS = ["trend20", "trend50", "momentum20", "momentum60", "rsi", "volume", "volume_richting"]


def kenmerken(p, markt=None):
    """Alles hier gebruikt alleen koersen tot en met de slotkoers van dezelfde dag."""
    slot, volume = p["slot"], p["volume"]
    r = np.log(slot / slot.shift(1))
    onrust = r.rolling(20, min_periods=15).std().clip(lower=0.002)
    stijging = r.clip(lower=0).ewm(alpha=1 / 14, min_periods=14).mean()
    daling = (-r.clip(upper=0)).ewm(alpha=1 / 14, min_periods=14).mean()
    v = np.log((volume + 1) / (volume.rolling(20, min_periods=10).mean() + 1)).clip(-3, 3)
    if markt is None:
        markt = r.mean(axis=1)
    m_onrust = markt.rolling(20, min_periods=15).std().clip(lower=0.002)

    def breed(s):
        return pd.DataFrame({k: s for k in slot.columns})

    k = {
        "dag1": r / onrust,
        "dag2": r.shift(1) / onrust,
        "dag3": r.shift(2) / onrust,
        "week": r.rolling(5).sum() / (onrust * 5 ** .5),
        "onrust_verschil": np.log(onrust / r.rolling(60, min_periods=40).std().clip(lower=0.002)),
        "markt1": breed(markt / m_onrust),
        "markt5": breed(markt.rolling(5).sum() / (m_onrust * 5 ** .5)),
        "trend20": np.log(slot / slot.rolling(20).mean()) / (onrust * 20 ** .5),
        "trend50": np.log(slot / slot.rolling(50).mean()) / (onrust * 50 ** .5),
        "momentum20": r.rolling(20).sum() / (onrust * 20 ** .5),
        "momentum60": r.rolling(60).sum() / (onrust * 60 ** .5),
        "rsi": stijging / (stijging + daling + 1e-9) - 0.5,
        "volume": v.fillna(0),
        "volume_richting": (v * np.sign(r)).fillna(0),
    }
    X = np.stack([k[n].reindex(slot.index).clip(-6, 6).to_numpy(float) for n in BASIS + BOEKREGELS], axis=2)
    # Doel: van de volgende opening tot de opening daarna. Dat is ook echt te verhandelen.
    doel = {h: (p["open"].shift(-1 - h) / p["open"].shift(-1) - 1).to_numpy(float) for h in (1, VOORUIT)}
    return X, doel, onrust.to_numpy(float)


# ------------------------------------------------------------------ het model
def simpel():
    return make_pipeline(StandardScaler(), LogisticRegression(C=0.02, max_iter=300))


def zwaar():
    return HistGradientBoostingClassifier(max_iter=80, learning_rate=0.04, max_leaf_nodes=6,
                                          min_samples_leaf=100, l2_regularization=20, random_state=0)


def logverlies(y, p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return -np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))


class Voorspeller:
    """Simpel model, met een zwaarder model erbij als dat aantoonbaar helpt.

    'gewicht' bepaalt hoeveel het model mag afwijken van het gewone gemiddelde. Vindt het model
    geen voordeel op koersen die het nog niet kende, dan is het gewicht 0 en koopt de bot niets.
    """

    def __init__(self, X, doel, onrust, dag, kolommen, vooruit, keuze=None):
        # Op dag 'dag' (na sluiting) zijn alleen uitkomsten t/m rij dag-1-vooruit bekend.
        self.kolommen, self.schaal, self.vooruit = kolommen, vooruit ** 0.5, vooruit
        a, b = max(0, dag - LEERDAGEN), dag - vooruit
        x, y, d = self._plat(X[a:b], doel[vooruit][a:b], onrust[a:b])
        self.n = len(y)
        self.keuze = keuze or self._kies(x, y, d, b - a)
        op = (y > 0).astype(int)
        self.basis = op.mean()
        self.modellen = [simpel().fit(x, op)] + ([zwaar().fit(x, op)] if self.keuze["zwaar"] else [])
        self.omhoog, self.omlaag = y[y > 0].mean(), -y[y <= 0].mean()
        self.laag, self.hoog = np.quantile(y, [0.1, 0.9])

    def _plat(self, X, doel, onrust):
        z = np.clip(doel / (onrust * self.schaal), -4, 4)
        goed = np.isfinite(z) & np.isfinite(X[:, :, self.kolommen]).all(axis=2)
        dagen = np.broadcast_to(np.arange(len(X))[:, None], z.shape)
        return X[goed][:, self.kolommen], z[goed], dagen[goed]

    def _kies(self, x, y, d, n):
        """Oefen op het oudste deel, controleer op de nieuwste 25%."""
        grens = int(n * 0.75)
        oefen, controle = d < grens - self.vooruit - 1, d >= grens
        op = (y > 0).astype(int)
        keuze = dict(gewicht=0.0, zwaar=False)
        if oefen.sum() < 200 or controle.sum() < 60:
            return keuze
        basis = op[oefen].mean()
        p1 = simpel().fit(x[oefen], op[oefen]).predict_proba(x[controle])[:, 1]
        p2 = zwaar().fit(x[oefen], op[oefen]).predict_proba(x[controle])[:, 1]
        beste = logverlies(op[controle], np.full(controle.sum(), basis))
        for is_zwaar, p in ((False, p1), (True, (p1 + p2) / 2)):
            for g in (0.25, 0.5, 0.75, 1.0):
                verlies = logverlies(op[controle], basis + g * (p - basis))
                if verlies < beste - 1e-5:
                    beste, keuze = verlies, dict(gewicht=g, zwaar=is_zwaar)
        return keuze

    def voorspel(self, x, onrust):
        """Geeft per munt of aandeel: kans op stijging, verwachte beweging, lage en hoge kant."""
        x = x[:, self.kolommen]
        goed = np.isfinite(x).all(axis=1) & np.isfinite(onrust)
        kans = np.full(len(x), np.nan)
        if goed.any():
            ruw = np.mean([m.predict_proba(x[goed])[:, 1] for m in self.modellen], axis=0)
            kans[goed] = self.basis + self.keuze["gewicht"] * (ruw - self.basis)
        z = kans * self.omhoog - (1 - kans) * self.omlaag
        onrust = onrust * self.schaal
        midden = self.basis * self.omhoog - (1 - self.basis) * self.omlaag
        return pd.DataFrame(dict(kans=kans, verwacht=z * onrust,
                                 laag=(self.laag + z - midden) * onrust,
                                 hoog=(self.hoog + z - midden) * onrust))


# ------------------------------------------------------------------ handelsregels
def nieuw_potje():
    return dict(geld=STARTGELD, bezit={})


def kies_orders(bezit, v, cfg, heeft_voordeel=True):
    """v: voorspelling voor de komende VOORUIT dagen, per naam. Geeft (verkopen, kopen)."""
    if not heeft_voordeel:
        return list(bezit), []
    drempel = 2 * cfg["kosten"]  # een keer kopen plus een keer verkopen
    winst = v["verwacht"]
    # Verkopen kost ook geld. Dus pas als het verwachte verlies groter is dan de kosten.
    # Zonder voorspelling (ontbrekende koers) blijft een positie gewoon staan.
    verkopen = [a for a in bezit if a in winst.index and winst[a] < -drempel]
    houden = [a for a in bezit if a not in verkopen]
    kandidaten = [a for a in winst.sort_values(ascending=False).index
                  if a not in bezit and winst[a] > drempel and v["kans"][a] > 0.5]
    vrij = cfg["max_posities"] - len(houden)
    kopen = kandidaten[:max(0, vrij)]
    if vrij <= 0 and kandidaten:  # alleen ruilen als dat de extra kosten waard is
        zwakste = min(houden, key=lambda a: winst.get(a, np.inf) if np.isfinite(winst.get(a, np.nan)) else np.inf)
        w = winst.get(zwakste, np.nan)
        if np.isfinite(w) and winst[kandidaten[0]] > w + drempel:
            verkopen.append(zwakste)
            kopen = kandidaten[:1]
    return verkopen, kopen


def waarde(potje, prijs):
    return potje["geld"] + sum(n * prijs[a] for a, n in potje["bezit"].items())


def voer_uit(potje, verkopen, kopen, prijs, laatste, cfg):
    """Handelt tegen 'prijs'. 'laatste' is de prijs om de rest van het bezit te waarderen."""
    gedaan = []

    def bekend(a):
        return a in prijs and np.isfinite(prijs[a]) and prijs[a] > 0

    for a in verkopen:
        if a in potje["bezit"] and bekend(a):
            n = potje["bezit"].pop(a)
            potje["geld"] += n * prijs[a] * (1 - cfg["kosten"])
            gedaan.append(("verkoop", a, prijs[a], n * prijs[a]))
    totaal = potje["geld"] + sum(n * (prijs[a] if bekend(a) else laatste[a])
                                 for a, n in potje["bezit"].items())
    for a in kopen:
        bedrag = min(potje["geld"], totaal * cfg["max_deel"])
        if bekend(a) and a not in potje["bezit"] and bedrag > 1 \
                and len(potje["bezit"]) < cfg["max_posities"]:
            potje["bezit"][a] = bedrag * (1 - cfg["kosten"]) / prijs[a]
            potje["geld"] -= bedrag
            gedaan.append(("koop", a, prijs[a], bedrag))
    return gedaan


# ------------------------------------------------------------------ test op oude koersen
def leer_beide(X, doel, onrust, dag, kolommen, keuzes=None):
    """Een model voor morgen (om te volgen) en een model voor 10 dagen (om op te handelen)."""
    keuzes = keuzes or {}
    return {h: Voorspeller(X, doel, onrust, dag, kolommen, h, keuzes.get(str(h))) for h in (1, VOORUIT)}


def loop_test(p, X, doel, onrust, cfg, start, kolommen):
    namen = list(p["slot"].columns)
    O, C = p["open"].to_numpy(float), p["slot"].ffill().to_numpy(float)
    n = len(C)
    potje, curve, koop_n, dagen_bezit = nieuw_potje(), [], 0, 0
    model, kansen = None, np.full(onrust.shape, np.nan)
    actief = 0
    for t in range(start, n - 1):
        if (t - start) % HERTRAIN == 0:
            model = leer_beide(X, doel, onrust, t, kolommen)
        kansen[t] = model[1].voorspel(X[t], onrust[t])["kans"]
        v = model[VOORUIT].voorspel(X[t], onrust[t])
        v.index = namen
        voordeel = model[VOORUIT].keuze["gewicht"] > 0
        actief += voordeel
        verkopen, kopen = kies_orders(potje["bezit"], v, cfg, voordeel)
        gedaan = voer_uit(potje, verkopen, kopen, dict(zip(namen, O[t + 1])), dict(zip(namen, C[t])), cfg)
        koop_n += sum(g[0] == "koop" for g in gedaan)
        dagen_bezit += len(potje["bezit"])
        curve.append(waarde(potje, dict(zip(namen, C[t + 1]))))
    d = doel[1][start:n - 1]
    k = kansen[start:n - 1]
    ok = np.isfinite(d) & np.isfinite(k)
    # Per dag gemiddeld, want aandelen bewegen vaak tegelijk en tellen dan niet als los bewijs.
    raak = np.where(ok, (k > 0.5) == (d > 0), np.nan)
    per_dag = np.nanmean(raak[ok.any(axis=1)], axis=1)
    return dict(curve=np.array(curve), kopen=koop_n, dagen_bezit=dagen_bezit, actief=float(actief / (n - 1 - start)),
                raak=float(per_dag.mean()), raak_marge=float(1.96 * per_dag.std() / len(per_dag) ** .5),
                altijd_omhoog=float((d[ok] > 0).mean()))


def vasthouden(p, start, kosten):
    """Koopt op de eerste dag alles gelijk verdeeld en doet daarna niets meer."""
    O, C = p["open"].to_numpy(float), p["slot"].ffill().to_numpy(float)
    er = np.isfinite(O[start + 1]) & np.isfinite(C[start + 1])
    n = np.where(er, STARTGELD / er.sum() * (1 - kosten) / O[start + 1], 0)
    return np.nansum(C[start + 1:] * n, axis=1)


def boekregel_orders(p):
    """Maakt een functie die per dag de orders van de simpele boekregel geeft."""
    slot = p["slot"].ffill(limit=5)
    namen = list(slot.columns)
    boven = (slot > slot.rolling(50).mean()).to_numpy()
    stijging = np.nan_to_num((slot / slot.shift(20) - 1).to_numpy(float), nan=-9)
    plek = {a: j for j, a in enumerate(namen)}

    def orders(t, bezit, cfg):
        verkopen = [a for a in bezit if not boven[t, plek[a]]]
        rang = [namen[j] for j in np.argsort(-stijging[t]) if boven[t, j] and stijging[t, j] > 0]
        vrij = cfg["max_posities"] - len(bezit) + len(verkopen)
        return verkopen, [a for a in rang if a not in bezit][:vrij]
    return orders


def boekregel(p, cfg, start):
    namen = list(p["slot"].columns)
    O, C = p["open"].to_numpy(float), p["slot"].ffill().to_numpy(float)
    orders = boekregel_orders(p)
    potje, curve = nieuw_potje(), []
    for t in range(start, len(C) - 1):
        voer_uit(potje, *orders(t, potje["bezit"], cfg), dict(zip(namen, O[t + 1])), dict(zip(namen, C[t])), cfg)
        curve.append(waarde(potje, dict(zip(namen, C[t + 1]))))
    return np.array(curve)


def willekeurig(p, cfg, start, uitslag, aantal=300):
    """Bots die gokken maar ongeveer even vaak en even lang handelen als de echte bot."""
    O, C = p["open"].to_numpy(float), p["slot"].ffill().to_numpy(float)
    namen = list(p["slot"].columns)
    dagen = len(uitslag["curve"])
    if uitslag["kopen"] == 0:
        return None
    m = cfg["max_posities"]
    stop = min(1.0, uitslag["kopen"] / max(1, uitslag["dagen_bezit"]))
    vrij = max(1, m * dagen - uitslag["dagen_bezit"])
    begin = min(1.0, uitslag["kopen"] / vrij)
    eind = []
    for seed in range(aantal):
        r = np.random.default_rng(seed)
        potje = nieuw_potje()
        for t in range(start, len(C) - 1):
            verkopen = [a for a in potje["bezit"] if r.random() < stop]
            plek = m - len(potje["bezit"])
            aantal_kopen = int((r.random(plek) < begin).sum()) if plek else 0
            if not verkopen and not aantal_kopen:
                continue
            kan = [j for j in range(len(namen)) if np.isfinite(O[t + 1, j]) and namen[j] not in potje["bezit"]]
            kopen = [namen[j] for j in r.permutation(kan)[:aantal_kopen]]
            voer_uit(potje, verkopen, kopen, dict(zip(namen, O[t + 1])), dict(zip(namen, C[t])), cfg)
        eind.append(waarde(potje, dict(zip(namen, C[-1]))))
    return np.sort(eind)


def test_potje(sleutel, p, markt=None):
    cfg = POTJES[sleutel]
    X, doel, onrust = kenmerken(p, markt)
    start = MIN_LEERDAGEN + 60
    # Begin pas als er genoeg geschiedenis is van minstens een munt of aandeel.
    eerste = int(np.argmax(np.isfinite(X).all(axis=2).any(axis=1)))
    start = max(start, eerste + MIN_LEERDAGEN)
    if start > len(X) - 120:
        raise RuntimeError("Te weinig oude koersen voor een zinvolle test")
    alles = list(range(X.shape[2]))
    uit = loop_test(p, X, doel, onrust, cfg, start, alles)
    zonder = loop_test(p, X, doel, onrust, cfg, start, alles[:len(BASIS)])
    houd = vasthouden(p, start, cfg["kosten"])
    boek = boekregel(p, cfg, start)
    gok = willekeurig(p, cfg, start, uit)
    datums = p["slot"].index[start + 1:]
    c = uit["curve"]

    def daling(x):
        return float((x / np.maximum.accumulate(x) - 1).min())

    def laatste_jaar(x):
        i = int(np.searchsorted(datums, datums[-1] - pd.Timedelta(days=365)))
        return float(x[-1] / x[max(0, i - 1)] - 1)

    blok = 63 if cfg["soort"] == "aandelen" else 91
    grenzen = list(range(0, len(c) - blok, blok))
    kwartalen = [(c[g + blok] / c[g], houd[g + blok] / houd[g]) for g in grenzen]
    stap = max(1, len(c) // 250)
    kies = sorted(set(range(0, len(c), stap)) | {len(c) - 1})
    return dict(
        van=str(datums[0].date()), tot=str(datums[-1].date()), dagen=len(c),
        bot=float(c[-1]), vasthouden=float(houd[-1]), boekregel=float(boek[-1]),
        zonder_regels=float(zonder["curve"][-1]),
        willekeurig=float(np.median(gok)) if gok is not None else None,
        beter_dan_gok=float((gok < c[-1]).mean()) if gok is not None else None,
        jaar_bot=laatste_jaar(c), jaar_vasthouden=laatste_jaar(houd),
        daling_bot=daling(c), daling_vasthouden=daling(houd),
        raak=uit["raak"], raak_marge=uit["raak_marge"], raak_zonder=zonder["raak"],
        altijd_omhoog=uit["altijd_omhoog"], kopen=uit["kopen"], actief=uit["actief"],
        kwartalen=len(kwartalen), kwartalen_beter=int(sum(a > b for a, b in kwartalen)),
        kwartalen_noodrem=int(sum(c[g:g + blok + 1].min() / c[g] <= 1 - cfg["noodrem"] for g in grenzen)),
        lijn=[[str(datums[i].date()), round(float(c[i]), 2), round(float(houd[i]), 2)] for i in kies])


def haal_potje(sleutel, alles=False):
    """Geeft (koersen, marktbeweging). Memecoins kijken ook naar bitcoin."""
    cfg = POTJES[sleutel]
    if cfg["soort"] == "aandelen":
        return haal_aandelen(cfg["activa"] + ([INDEXFONDS] if alles else []), 10 if alles else 6), None
    if sleutel == "memecoins":
        p = haal_crypto(["BTC"] + cfg["activa"], alles)
        if "BTC" not in p["slot"]:
            raise RuntimeError("Bitcoinkoers ontbreekt, die is nodig voor de memecoins")
        markt = np.log(p["slot"]["BTC"] / p["slot"]["BTC"].shift(1))
        munten = [m for m in p["slot"].columns if m != "BTC"]
        begin = p["slot"][munten].dropna(how="all").index[0]
        for k in ("open", "slot", "volume"):
            p[k] = p[k].loc[begin:, munten]
        return p, markt.loc[begin:]
    return haal_crypto(cfg["activa"], alles), None


def doe_test():
    uitslag, fouten = dict(gemaakt=nu_tekst(), potjes={}), []
    for sleutel, cfg in POTJES.items():
        print(f"\n{cfg['naam']}")
        try:
            p, markt = haal_potje(sleutel, alles=True)
            extra = None
            if INDEXFONDS in p["slot"]:
                extra = p["slot"][INDEXFONDS]
                for k in ("open", "slot", "volume"):
                    p[k] = p[k].drop(columns=INDEXFONDS)
            r = test_potje(sleutel, p, markt)
            if extra is not None:
                deel = extra.loc[r["van"]:]
                r["indexfonds"] = float(STARTGELD * deel.iloc[-1] / deel.iloc[0])
            uitslag["potjes"][sleutel] = r
            druk_test(r)
        except Exception as fout:
            print(f"  mislukt: {fout}")
            fouten.append(f"Test {cfg['naam']}: {fout}")
    if not uitslag["potjes"]:
        return fouten
    DATA.mkdir(exist_ok=True)
    uitslag["fouten"] = fouten
    TESTUITSLAG.write_text(json.dumps(uitslag, indent=1), encoding="utf-8")
    return fouten


def druk_test(r):
    gok = "bot kocht nooit" if r["willekeurig"] is None else \
        f"EUR {r['willekeurig']:.2f}, bot beter dan {r['beter_dan_gok']:.0%} van de gokkers"
    print(f"  {r['van']} t/m {r['tot']}, start EUR {STARTGELD:.0f}, {r['kopen']} aankopen\n"
          f"  bot                     EUR {r['bot']:.2f}\n"
          f"  kopen en vasthouden     EUR {r['vasthouden']:.2f}\n"
          f"  simpele boekregel       EUR {r['boekregel']:.2f}\n"
          f"  bot zonder boekregels   EUR {r['zonder_regels']:.2f}\n"
          f"  willekeurig             {gok}\n"
          f"  richting goed           {r['raak']:.1%} (marge {r['raak_marge']:.1%}), "
          f"altijd 'omhoog' zeggen: {r['altijd_omhoog']:.1%}\n"
          f"  kwartalen beter dan vasthouden: {r['kwartalen_beter']} van {r['kwartalen']}")


# ------------------------------------------------------------------ dagelijkse nephandel
def nu_tekst():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def schrijf(pad, kop, rijen):
    nieuw = not pad.exists()
    with pad.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if nieuw:
            w.writerow(kop)
        w.writerows(rijen)


VKOP = ["datum", "potje", "naam", "kans", "verwacht", "laag", "hoog", "verwacht10", "uitkomst"]


def corrigeer_splitsing(rekening, slot):
    """Na een aandelensplitsing of dividend verandert de hele koersreeks. Pas het aantal stukken aan."""
    for potje in (rekening["bot"], rekening["houd"]):
        for a in potje["bezit"]:
            ref = rekening["ijkpunt"].get(a)
            if ref and a in slot and pd.Timestamp(ref[0]) in slot.index:
                nu = slot.at[pd.Timestamp(ref[0]), a]
                if np.isfinite(nu) and nu > 0:
                    potje["bezit"][a] *= ref[1] / nu


def dag_potje(sleutel, rekening, p, markt, prijs_nu):
    """Verwerkt een nieuwe afgesloten dag. Geeft een korte tekst terug."""
    cfg = POTJES[sleutel]
    crypto = cfg["soort"] == "crypto"
    slot = p["slot"]
    af = slot.dropna(how="all")
    dag = af.index[-1]
    if rekening.get("laatste_dag") and dag <= pd.Timestamp(rekening["laatste_dag"]):
        return "geen nieuwe afgesloten dag"
    t = slot.index.get_loc(dag)
    namen = list(slot.columns)
    laatste = {a: float(x) for a, x in slot.ffill().loc[dag].items()}
    log = []

    if not crypto:
        corrigeer_splitsing(rekening, slot)
        # Orders van de vorige keer: uitgevoerd tegen de eerste opening na dat besluit.
        if rekening.get("wacht"):
            w = rekening["wacht"]
            later = slot.index[slot.index > pd.Timestamp(w["na"])]
            if len(later):
                opening = {a: float(x) for a, x in p["open"].loc[later[0]].items()}
                log += [(str(later[0].date()), *g) for g in
                        voer_uit(rekening["bot"], w["verkopen"], w["kopen"], opening, laatste, cfg)]
                if not rekening["houd"]["bezit"]:
                    koop_alles(rekening, opening, cfg)
                rekening["wacht"] = None

    # Model: elke dag opnieuw leren, elke 30 dagen opnieuw kiezen welk model mag meedoen.
    X, doel, onrust = kenmerken(p, markt)
    keuze = rekening.get("keuze")
    if keuze and (dag - pd.Timestamp(keuze["datum"])).days >= HERTRAIN:
        keuze = None
    model = leer_beide(X, doel, onrust, t, list(range(X.shape[2])), keuze and keuze["modellen"])
    if min(m.n for m in model.values()) < 200:
        raise RuntimeError("Te weinig geschiedenis om van te leren")
    rekening["keuze"] = keuze or dict(datum=str(dag.date()),
                                      modellen={str(h): m.keuze for h, m in model.items()})
    morgen = model[1].voorspel(X[t], onrust[t])
    v = model[VOORUIT].voorspel(X[t], onrust[t])
    morgen.index = v.index = namen
    voordeel = model[VOORUIT].keuze["gewicht"] > 0

    prijzen = {**laatste, **{a: x for a, x in prijs_nu.items() if a in namen}} if crypto else laatste
    if any(a not in laatste or not np.isfinite(laatste[a])
           for a in [*rekening["bot"]["bezit"], *rekening["houd"]["bezit"]]):
        raise RuntimeError("Er mist een koers van iets dat de bot bezit")

    # Noodrem: gemeten vanaf het startbedrag.
    if not rekening.get("gestopt") and waarde(rekening["bot"], prijzen) <= STARTGELD * (1 - cfg["noodrem"]):
        rekening["gestopt"] = str(dag.date())
    if rekening.get("gestopt"):
        verkopen, kopen = list(rekening["bot"]["bezit"]), []
    else:
        verkopen, kopen = kies_orders(rekening["bot"]["bezit"], v, cfg, voordeel)
        if cfg["strategie"] == "boekregel":
            verkopen, kopen = boekregel_orders(p)(t, rekening["bot"]["bezit"], cfg)

    if crypto:
        vandaag = str((dag + timedelta(days=1)).date())
        log += [(vandaag, *g) for g in voer_uit(rekening["bot"], verkopen, kopen, prijzen, prijzen, cfg)]
        if not rekening["houd"]["bezit"]:
            koop_alles(rekening, prijzen, cfg)
    else:
        rekening["wacht"] = dict(na=str(dag.date()), verkopen=verkopen, kopen=kopen)

    rekening["laatste_dag"] = str(dag.date())
    rekening["ijkpunt"] = {a: [str(dag.date()), laatste[a]] for a in
                           {*rekening["bot"]["bezit"], *rekening["houd"]["bezit"]}}
    rekening["prijzen"] = {a: prijzen[a] for a in namen if np.isfinite(prijzen[a])}
    rekening["orders"] = dict(verkopen=verkopen, kopen=kopen)
    schrijf(TRANSACTIES, ["datum", "potje", "actie", "naam", "prijs", "bedrag"],
            [[d, sleutel, actie, a, repr(pr), round(b, 2)] for d, actie, a, pr, b in log])
    schrijf(WAARDE, ["datum", "potje", "bot", "vasthouden"],
            [[str(dag.date()), sleutel, round(waarde(rekening["bot"], prijzen), 4),
              round(waarde(rekening["houd"], prijzen), 4)]])
    schrijf(VOORSPELLINGEN, VKOP,
            [[str(dag.date()), sleutel, a, round(r.kans, 4), round(r.verwacht, 5),
              round(r.laag, 4), round(r.hoog, 4),
              round(v.at[a, "verwacht"], 5), ""]
             for a, r in morgen.iterrows() if np.isfinite(r.kans)])
    return f"{len(kopen)} keer kopen, {len(verkopen)} keer verkopen"


def koop_alles(rekening, prijs, cfg):
    houd = rekening["houd"]
    goed = [a for a in prijs if np.isfinite(prijs[a]) and prijs[a] > 0]
    deel = houd["geld"] / len(goed)
    houd["bezit"] = {a: deel * (1 - cfg["kosten"]) / prijs[a] for a in goed}
    houd["geld"] = 0.0


def vul_uitkomsten(sleutel, p):
    """Schrijft bij oude voorspellingen op wat er echt gebeurde."""
    if not VOORSPELLINGEN.exists():
        return
    df = pd.read_csv(VOORSPELLINGEN)
    df["uitkomst"] = df["uitkomst"].astype(float)
    echt = p["open"].shift(-2) / p["open"].shift(-1) - 1
    for i in df.index[(df["potje"] == sleutel) & df["uitkomst"].isna()]:
        d, a = pd.Timestamp(df.at[i, "datum"]), df.at[i, "naam"]
        if d in echt.index and a in echt.columns and np.isfinite(echt.at[d, a]):
            df.at[i, "uitkomst"] = round(float(echt.at[d, a]), 5)
    df.to_csv(VOORSPELLINGEN, index=False)


def doe_dag():
    DATA.mkdir(exist_ok=True)
    stand = json.loads(STAND.read_text(encoding="utf-8")) if STAND.exists() else dict(
        gestart=nu_tekst(), potjes={k: dict(bot=nieuw_potje(), houd=nieuw_potje(), ijkpunt={}) for k in POTJES})
    fouten = []
    for sleutel, cfg in POTJES.items():
        if cfg["soort"] == "aandelen" and beurs_is_open():
            print(f"{cfg['naam']}: de beurs is nu open, dit potje wacht tot na sluiting")
            continue
        reserve = json.loads(json.dumps(stand["potjes"][sleutel]))
        try:
            p, markt = haal_potje(sleutel)
            vul_uitkomsten(sleutel, p)
            tekst = dag_potje(sleutel, stand["potjes"][sleutel], p, markt, p["prijs_nu"])
            stand["potjes"][sleutel]["fout"] = None
            print(f"{cfg['naam']}: {tekst}")
            if p["mislukt"]:
                print(f"  geen koers voor: {', '.join(p['mislukt'])}")
        except Exception as fout:
            stand["potjes"][sleutel] = {**reserve, "fout": str(fout)}
            fouten.append(f"{cfg['naam']}: {fout}")
            print(f"{cfg['naam']}: MISLUKT, dit potje slaat deze dag over ({fout})")
    stand["bijgewerkt"] = nu_tekst()
    STAND.write_text(json.dumps(stand, indent=1), encoding="utf-8")
    return fouten


if __name__ == "__main__":
    taak = sys.argv[1] if len(sys.argv) > 1 else "dag"
    if taak not in ("dag", "test"):
        sys.exit(__doc__)
    problemen = doe_test() if taak == "test" else doe_dag()
    import dashboard
    dashboard.maak()
    if problemen:
        # De resultaten zijn opgeslagen. Deze code laat GitHub je een seintje geven.
        (DATA / "fout.txt").write_text("\n".join(problemen), encoding="utf-8")
        print("\nLet op:\n- " + "\n- ".join(problemen))
    else:
        (DATA / "fout.txt").unlink(missing_ok=True)
