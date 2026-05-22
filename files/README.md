# NETWATCH — WiFi Monitor Web

En komplett webbsida som loggar wifi-hastighet, ping och signalstyrka över tid. Allt körs lokalt i en enda Flask-app: en URL, ingen separat dashboard.

## Snabbstart

```bash
pip install flask speedtest-cli
python app.py
```

Öppna **http://localhost:5000** i webbläsaren.

## Vad du kan göra i webbsidan

- **RUN TEST NOW** – kör en speedtest direkt
- **START AUTO** – starta automatisk loggning (välj intervall i dropdown)
- **24H / 7D / 30D / ALL** – byt tidsfönster i grafen
- **WIPE DATA** – nollställ databasen
- **Heatmap** – visar vilken veckodag + timme som har sämst wifi
- **Worst offenders** – topplistan över de 10 sämsta mätningarna
- **Log** – realtidslista över alla mätningar

Sidan uppdaterar sig själv automatiskt – status varje 3:e sekund, grafer varje 30:e.

## Filer

```
app.py                 # Flask-server + speedtest-logger + Pi-stöd (allt i en fil)
templates/index.html   # Frontend
static/style.css       # CRT/terminal-tema
static/app.js          # UI-logik, Chart.js, heatmap
wifi_data.db           # SQLite-databas (skapas automatiskt)
```

## Plattform

Funkar på **Mac, Windows, Linux och Raspberry Pi**. Loggern detekterar OS:et automatiskt och använder rätt kommando för wifi-info (`airport` på Mac, `netsh` på Win, `iwconfig` på Linux/Pi).

## Raspberry Pi

### Med LED-indikator (valfritt)
Koppla 3 LEDs med 220Ω motstånd:

| LED  | GPIO | Pin | Tröskel              |
|------|------|-----|----------------------|
| 🟢  | 17   | 11  | ≥50 Mbps             |
| 🟡  | 27   | 13  | 10–50 Mbps           |
| 🔴  | 22   | 15  | <10 Mbps eller fel   |

```bash
pip install RPi.GPIO
python app.py
```

Topbar i webbsidan visar `gpio:on` när LEDs är aktiva.

### Kör vid uppstart (systemd)
Skapa `/etc/systemd/system/netwatch.service`:

```ini
[Unit]
Description=NETWATCH wifi monitor
After=network-online.target

[Service]
Type=simple
User=pi
WorkingDirectory=/home/pi/wifi-web
ExecStart=/usr/bin/python3 /home/pi/wifi-web/app.py --autostart --interval 900
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now netwatch
```

### Nå sidan från andra enheter
Appen lyssnar på `0.0.0.0:5000` – öppna `http://<pi-ip>:5000` från valfri enhet på nätet.

## Kommandoradsflaggor

```bash
python app.py --port 8080            # annan port
python app.py --autostart            # starta auto-loggning direkt
python app.py --autostart --interval 600   # var 10:e minut
```

## Datalagring

Allt sparas lokalt i `wifi_data.db` (SQLite). ~1 KB per mätning. Inget skickas någonstans utöver speedtest-anropet självt.
