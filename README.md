<img src="gateway/smsgw/web/icon.svg" width="72" alt="">

# SMS Gateway voor Raspberry Pi

Een sms-gateway op een **Raspberry Pi Zero 2 W** met het **Mcuzone RPi0_CAT1/EU**-bordje (4G Cat.1-EU,
Ethernet, USB). Binnenkomende sms'jes worden als JSON naar één of meer webhooks gestuurd, net als de
[Android-app](https://github.com/Bonzo261/sms-gateway-sbl). Alles beheer je via een webinterface.

Gebouwd om samen te werken met **SBL Logistiek Portaal**
([GitHub](https://github.com/Bonzo261/sbl-logistiek-portaal) ·
[Docker Hub](https://hub.docker.com/r/bonzo261/sbl-logistiek-portaal)), maar ook algemeen bruikbaar.

## Wat zit erin
- **Regels** zoals in de Android-app: *Alle sms*, *Van bepaald nummer / afzender* of *Bevat bepaald woord*.
  Elke regel heeft een eigen webhook, een optionele header en een optioneel JSON-sjabloon (`{{message}}`, `{{from}}`, …).
- **Betrouwbare aflevering**: wachtrij in SQLite. Bij een fout wordt het opnieuw geprobeerd met oplopende
  wachttijd (30 s tot max. 1 uur, 20 pogingen), ook na een herstart. HTTP 4xx (behalve 408/429) wordt niet herhaald.
- **Sms versturen** via de webinterface of via de API (`POST /api/v1/send` met API-sleutel).
- **Wifi instellen** vanuit de webinterface: netwerken zoeken, verbinden (ook verborgen netwerken) en vergeten.
  Wifi uitzetten of het actieve netwerk vergeten terwijl je via wifi verbonden bent (of zonder netwerkkabel)
  vraagt eerst om bevestiging. Staat de wifi 5 minuten uit zonder netwerkkabel, dan zet de gateway hem vanzelf weer aan.
- **4G als back-up-internet**: valt Ethernet of wifi weg, of werkt het internet daarachter niet, dan gaat het
  verkeer automatisch via de SIM-kaart. Zo blijven sms'jes doorgestuurd worden. Zie hieronder.
- **Heartbeat** naar Uptime Kuma, Healthchecks.io, Home Assistant, …
- **Webinterface**: overzicht met signaal en provider, berichtenlog met afleverstatus per regel,
  regels beheren en testen, instellingen. Werkt op telefoon en desktop, licht en donker.
- **Robuust**: hardware-watchdog, automatische herstart van ModemManager als de modem 10 minuten
  wegvalt, SIM-pincode automatisch invullen, logboek begrensd om de SD-kaart te sparen.

Techniek: Python 3 (alleen standaardbibliotheek, geen pip nodig) + ModemManager. ModemManager regelt de
AT-commando's, de SIM en het samenvoegen van lange sms'jes.

## Installeren

### Route A: kant-en-klaar image (via GitHub Actions)
1. Fork of clone deze repository (of gebruik hem direct).
2. Optioneel: maak onder *Settings → Secrets and variables → Actions* een secret `PI_PASSWORD` aan
   (wachtwoord voor SSH) en eventueel een variabele `PI_USERNAME` (standaard `beheer`).
   **Zonder secret is het SSH-wachtwoord `smsgateway`. Wijzig het dan na de eerste keer inloggen met `passwd`.**
3. Ga naar *Actions → Build Raspberry Pi image → Run workflow*. Na ca. 30–45 minuten staat het image
   onder *Artifacts* (een tag zoals `v1.0.0` pushen maakt er een Release van).
4. Flash het `.img.xz`-bestand met **Raspberry Pi Imager** (*Use custom*). Wifi kun je in Imager instellen;
   met de Ethernet-poort van het Mcuzone-bordje is dat niet nodig.

### Route A+: via Raspberry Pi Imager, met wifi, SSH en Raspberry Pi Connect vooraf ingesteld
Bij een los image-bestand (*Use custom*) biedt Raspberry Pi Imager geen instellingen aan. Daarom publiceert elke
release ook een **Imager-lijst** (`os_list.json`). Laad je die in Imager, dan kun je zoals bij Raspberry Pi OS
vooraf de hostnaam, gebruiker, wifi, SSH en **Raspberry Pi Connect** instellen.

1. Open Raspberry Pi Imager (versie 2.0 of nieuwer) → **App Options** → **Content Repository** → **Edit**.
2. Kies **Use custom URL** en vul in:
   `https://github.com/Bonzo261/sms-gateway-pi/releases/latest/download/os_list.json`
3. Klik op **Apply & Restart**, kies je Raspberry Pi en daarna **SMS Gateway**.
4. Vul bij de instellingen je wifi, gebruiker en eventueel Raspberry Pi Connect in en schrijf de kaart.

Via de opdrachtregel kan het ook: `rpi-imager --repo https://github.com/Bonzo261/sms-gateway-pi/releases/latest/download/os_list.json`.
Terug naar de gewone lijst: in hetzelfde menu weer de standaardrepository kiezen.

De lijst ontstaat alleen bij een release (een tag zoals `v1.1.0`), niet bij een handmatig gestarte build.

### Route B: op een gewone Raspberry Pi OS Lite
1. Flash **Raspberry Pi OS Lite (64-bit)** met Raspberry Pi Imager. Stel daar de hostnaam (`sms-gateway`),
   gebruiker, SSH en eventueel wifi in.
2. Log in via SSH en voer uit:
   ```bash
   sudo apt install -y git
   git clone https://github.com/Bonzo261/sms-gateway-pi.git
   cd sms-gateway-pi && sudo ./install.sh
   ```

### Eerste keer
1. Plaats de nano-SIM (pincode het liefst uit) en sluit de 4G-antenne aan **voordat** je de stroom aansluit.
2. Open **http://sms-gateway.local** (of het IP-adres) en log in met wachtwoord **`smsgateway`**.
3. Wijzig het wachtwoord onder *Instellingen*.
4. Controleer onder *Overzicht* of de modem, de provider en het signaal zichtbaar zijn.
5. Maak een regel aan en tik op ▶ om een testbericht naar de webhook te sturen.

## Bijwerken
In de webinterface: *Instellingen → Software-update → Controleren op updates → Nu bijwerken*.
De gateway haalt de nieuwste versie van `main` op GitHub, installeert die en controleert of hij daarna goed
opstart. Lukt dat niet, dan wordt automatisch de vorige versie teruggezet. Je instellingen, regels en berichten
blijven bewaard. Het logboek van de laatste update staat onder *Update-log*.

Via SSH kan het ook: `sudo systemctl start sms-gateway-update` (logboek: `/var/lib/sms-gateway/update.log`).

**Eenmalig** voor installaties van vóór deze functie (de knop bestaat daar nog niet):
```bash
git clone https://github.com/Bonzo261/sms-gateway-pi.git   # of: cd sms-gateway-pi && git pull
cd sms-gateway-pi && sudo ./install.sh
```

## Koppelen met SBL Logistiek Portaal
Maak een regel aan met:

| Veld | Waarde |
|---|---|
| Naam | SBL |
| Wanneer doorsturen | Alle sms |
| Webhook-URL | `https://<jouw-sbl-server>/api/v1/berichten` |
| Header-naam | `Authorization` |
| Header-waarde | `Bearer <jouw API-sleutel>` |
| JSON-sjabloon | `{"tekst": "{{message}}"}` (link *Voorbeeld: SBL*) |

## Sms versturen via een portaal (optioneel)
Een portaal zoals SBL Logistiek Portaal kan sms'jes laten versturen zonder dat het zelf naar de gateway hoeft te bellen. De gateway vraagt elke paar seconden of er iets in de wachtrij staat, verstuurt het en meldt het resultaat terug. Zo werkt het ook als de gateway achter wifi of 4G staat zonder vast adres.

1. Zet in het portaal *Sms versturen* aan (Beheer, Koppelingen). Daar staan een URL en een sleutel.
2. Open in de gateway *Instellingen → Sms versturen via een portaal*, vul die twee gegevens in en zet de schakelaar aan.
3. Onder het kopje staat wanneer de gateway het portaal voor het laatst heeft gecontroleerd.

Standaard staat dit uit. De berichten verschijnen ook in het berichtenlog van de gateway en worden na de bewaartermijn (Instellingen) verwijderd.

## Payloads
Standaard (zonder sjabloon), gelijk aan de Android-app:
```json
{
  "type": "sms", "from": "+31612345678", "message": "Hallo!",
  "timestamp": 1764169200000, "received_at": "2026-11-26T16:00:00+01:00",
  "subscription_id": -1, "sim_slot": 0, "rule": "SBL", "device": "sms-gateway", "test": false
}
```
Heartbeat:
```json
{
  "type": "heartbeat", "timestamp": 1764169200000, "sent_at": "2026-11-26T16:00:00+01:00",
  "interval_minutes": 15, "device": "sms-gateway", "platform": "raspberry-pi", "version": "1.0.0",
  "forwarding_enabled": true, "active_rules": 2, "sms_permission": true,
  "modem": {"present": true, "state": "registered", "signal": 64, "operator": "KPN", "registration": "home", "access_tech": "lte"},
  "cpu_temp": 48.2, "uptime_s": 86400, "pending_deliveries": 0
}
```

## Verstuur-API
```bash
curl -X POST http://sms-gateway.local/api/v1/send \
  -H "Authorization: Bearer <API-sleutel>" -H "Content-Type: application/json" \
  -d '{"to": "+31612345678", "message": "Hallo!"}'
# → {"ok": true, "id": 42, "status": "queued"}
```
- `to` mag ook een lijst zijn (max. 100). In plaats van `message` mag ook `tekst` worden gebruikt.
- Status opvragen: `GET /api/v1/messages/42` (zelfde header) → `queued`, `sending`, `sent` of `failed`.
- Gezondheid (zonder sleutel): `GET /api/v1/health`.

De API-sleutel staat onder *Instellingen*. Zet de gateway niet direct open op internet. Gebruik je eigen
netwerk, een VPN (bv. Tailscale/WireGuard) of een reverse proxy met https.

## 4G als back-up-internet
Staat standaard aan (*Instellingen → 4G als back-up-internet*). De 4G-verbinding krijgt een lagere voorrang
(route-metric 700) dan Ethernet (100) en wifi (600), dus normaal gaat er geen verkeer over je bundel.
De internetcheck van NetworkManager (`/etc/NetworkManager/conf.d/50-sms-gateway-connectivity.conf`) geeft een
verbinding zonder werkend internet een strafmetric, zodat 4G het dan ook overneemt als de kabel er nog in zit.
Op het *Overzicht* zie je bij *Internet via* welke verbinding actief is.

- Je SIM heeft een databundel nodig. Het verbruik van webhooks en heartbeat is klein (enkele MB per maand).
- Vereist je provider een specifieke APN, vul die dan in bij de 4G-instellingen.
- De gateway herkent beide soorten modules: als netwerkkaart (RNDIS/ECM, bv. `usb0`) of als modem in
  NetworkManager (dan maakt de gateway een verbinding `sms-gateway-4g` aan).

## Problemen oplossen
Voer uit en bekijk de uitvoer (of stuur die mee met je vraag):
```bash
sudo sms-gateway-doctor
```
- **"Geen modem gevonden"**: kijk of de module in `lsusb` staat en of er `/dev/ttyUSB*` of `/dev/ttyACM*` is.
  ModemManager onderzoekt sommige onbekende modules niet automatisch. Maak dan met de USB-ID uit `lsusb`
  (bijv. `1e0e:9011`) het bestand `/etc/udev/rules.d/77-mm-cat1.rules` aan:
  ```
  ACTION=="add|change", SUBSYSTEM=="usb", ATTRS{idVendor}=="1e0e", ATTRS{idProduct}=="9011", ENV{ID_MM_DEVICE_PROCESS}="1"
  ```
  en voer `sudo udevadm control --reload && sudo systemctl restart ModemManager` uit.
- **Status "SIM vergrendeld"**: vul de pincode in onder *Instellingen*, of zet de pincode uit in een telefoon.
- **Wel signaal, geen sms**: test met een sms vanaf je eigen telefoon en bekijk
  `journalctl -u sms-gateway -u ModemManager -f`.
- **Testen zonder modem**: `python3 -m smsgw --backend simulator --port 8080 --db /tmp/test.db` (vanuit `gateway/`).
  Op de pagina *Versturen* kun je dan sms'jes "ontvangen".

## Bestanden
```
gateway/smsgw/        de gateway (Python) + webinterface (web/)
system/               systemd-service, polkit-regel, watchdog, setup- en diagnosescript
install.sh            installatie op Raspberry Pi OS Lite
image/stage-smsgw/    pi-gen-stage voor het kant-en-klare image
.github/workflows/    GitHub Actions-workflow die het image bouwt
```

## Huisstijl
De gateway volgt de huisstijl van SBL StemBureauLogistiek, zie [HUISSTIJL.md](HUISSTIJL.md).

## Licentie

GNU Affero General Public License v3.0 of later (AGPL-3.0-or-later), net als het SBL Logistiek Portaal. Je mag de software vrij gebruiken en aanpassen; wie aangepaste versies verspreidt of als dienst aanbiedt, moet de aangepaste broncode ook beschikbaar stellen. De volledige tekst staat in [`LICENSE`](LICENSE). Het lettertype Fira Sans heeft de SIL Open Font License, zie [OFL-FiraSans.txt](gateway/smsgw/web/fonts/OFL-FiraSans.txt).
