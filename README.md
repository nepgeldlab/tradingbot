# Tradingbot met nepgeld

Een experiment: doet een AI het beter dan gewoon kopen en vasthouden? Er zijn drie potjes van € 50 nepgeld: bitcoin, Amerikaanse aandelen en memecoins. Er wordt nooit echt iets gekocht of verkocht.

## Instellen (eenmalig)

1. Maak een gratis account op github.com.
2. Klik rechtsboven op **+** en dan **New repository**. Kies een naam, zet hem op **Public** en klik op **Create repository**.
3. Klik op **uploading an existing file**. Pak het zipbestand uit en sleep alles uit de map naar de pagina, ook de map `.github`. Klik op **Commit changes**.
4. Controleer of `.github/workflows/bot.yml` in de lijst staat. Zo niet: klik op **Add file**, **Create new file**, typ `.github/workflows/bot.yml` als naam en plak de inhoud van dat bestand erin.
5. Ga naar **Settings**, **Pages** en zet **Source** op **GitHub Actions**.
6. Ga naar **Actions**, klik links op **Tradingbot** en dan op **Run workflow**. Kies **test** en start. Dit duurt een paar minuten.
7. Doe stap 6 nog een keer met **dag**. Daarna draait de bot elke nacht vanzelf.

Je dashboard staat op `https://JOUWNAAM.github.io/NAAM-VAN-JE-REPOSITORY/`. Het adres staat ook bij **Settings**, **Pages**.

## Zo werkt de bot

- Elke nacht om 00:17 UTC haalt hij koersen op, leert hij opnieuw en voorspelt hij de volgende dag.
- Kopen en verkopen doet hij op een tweede voorspelling, voor 10 dagen. Alleen als die meer oplevert dan de kosten.
- Een simpel model doet altijd mee. Een zwaarder model alleen als het beter scoort op koersen die het niet kende.
- Vindt hij geen bruikbaar patroon, dan koopt hij niets.
- Een potje stopt na 25% verlies, memecoins na 40%.
- Crypto wordt verhandeld tegen de prijs van dat moment, aandelen tegen de eerstvolgende opening van de beurs.
- Een gemiste dag wordt niet achteraf ingevuld.

## Bestanden

- `bot.py`: de bot, met bovenin de instellingen
- `dashboard.py`: maakt de pagina
- `data/`: alle voorspellingen, transacties en standen (ontstaat vanzelf)

Opnieuw beginnen? Verwijder de map `data`.
