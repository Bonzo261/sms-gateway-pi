# Huisstijl SMS Gateway

De SMS Gateway (Android-app en Raspberry Pi) hoort bij **SBL StemBureauLogistiek** en volgt de
[SBL-huisstijl](https://github.com/Bonzo261/sbl-logistiek-portaal/blob/main/docs/HUISSTIJL.md).
Dit document beschrijft alleen wat specifiek is voor de gateway. Wijzig je iets, doe dat dan in
**beide** repositories: [sms-gateway-sbl](https://github.com/Bonzo261/sms-gateway-sbl) (Android) en
[sms-gateway-pi](https://github.com/Bonzo261/sms-gateway-pi) (Raspberry Pi).

## Pictogram
Zelfde opbouw als het SBL-pictogram (marine vlak, route-blauwe lijn, oranje cirkel met wit vinkje),
maar de route begint bij een **wit sms-wolkje met drie puntjes**: een sms die netjes wordt afgeleverd.

| Bestand | Gebruik |
|---|---|
| `icon.svg` | afgeronde variant (web, favicon, inlogscherm) |
| `favicon-32.png`, `icon-192.png`, `icon-512.png`, `apple-touch-icon.png` | PNG-varianten |
| `ic_launcher_fg.xml` + `ic_bg` (Android) | app-icoon (adaptive icon) |

Op een marine achtergrond krijgt het pictogram een dunne route-blauwe rand (`#7fb2ff`, 40% dekking).

## Naam
**SMS Gateway**, met waar ruimte is de toevoeging *Onderdeel van SBL StemBureauLogistiek*.

## Kleuren
Gelijk aan SBL:

| Naam | Hex | Gebruik in de gateway |
|---|---|---|
| Marine | `#0b2a5b` | kop/zijbalk, titels, standaardknoppen, statusblok |
| Marine hover | `#15397a` | knop bij aanwijzen |
| Diep marine | `#071a3b` | inlogscherm, achtergrond in donkere modus |
| Oranje | `#ff7a1a` | lijn onder/naast de kop, actief menu-item, focusrand |
| Oranje tekst | `#b8520a` | oranje als tekst/icoon op licht (contrast) |
| Route-blauw | `#7fb2ff` | signaalbalkjes, randen op donker |
| Achtergrond | `#f3f6fb` | pagina |
| Succes / Gevaar / Waarschuwing | `#15803d` / `#b91c1c` / `#f59e0b` | alleen voor status, niet decoratief |

**Donkere modus** (heeft SBL zelf niet): achtergrond diep marine `#071a3b`, vlakken `#0d2450`–`#1d3a70`,
primaire kleur licht marine `#a9c4ff`, oranje accent ongewijzigd.

## Vormen
- Kop: marine met een **oranje lijn van 4 px** (web: zijbalk rechts, op mobiel onder de kop; Android: onder de kop).
- Kaarten: wit, 1 px rand `#dbe3ef`, hoek 12 px, lichte schaduw.
- Knoppen en invoervelden: hoek 9 px. Standaard marine; oranje alleen voor één hoofdactie.

## Lettertype
**Fira Sans** (400, 500, 700), SIL Open Font License 1.1 (`OFL-FiraSans.txt`). Web: `.woff` uit SBL;
Android: dezelfde letters omgezet naar `.ttf` in `res/font/`.
