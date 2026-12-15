# LilyGO ESP32 Projects

Hobby builds on the **LilyGO T-Display-S3** (ESP32-S3, 16 MB flash, 8 MB PSRAM, 1.9" 320×170 screen).

## Projects

| Project | Status | What it is |
|---|---|---|
| [**T-Display desk dashboard**](t-display-dashboard/) | Working | Rotating Wi-Fi dashboard in CircuitPython: weather with an analog clock, Zerodha P&L, your picked stocks (LTP, day move, P&L), a to-do board, SENSEX/NIFTY/NASDAQ/S&P 500, live cricket, top India news, a holdings heatmap, cricket stat of the day, trivia, internet health, a portfolio pet dog and night screensavers. Six looks, switchable from its Settings page: **retro terminal**, **glass cards**, **neon**, **minimal e-ink**, **aura** and **classic** |
| "Hey Jarvis" voice assistant | Planned | Wake word on the ESP32-S3 (INMP441 mic, MAX98357A amp), with speech-to-text → Claude → text-to-speech through a small relay server |
| Analog P&L gauge | Planned | A servo needle on a printed dial showing today's portfolio P&L |
| Cricket alerts | Planned | Sounds for wickets, fours and sixes through the I2S amp |
| Presence-aware screen | Planned | LD2410C mmWave sensor wakes the screen when someone is at the desk |

![Weather screen, aura look](t-display-dashboard/docs/aura-weather.png) ![Portfolio screen, aura look](t-display-dashboard/docs/aura-portfolio.png)

## Ideas backlog

FIRE progress, a price tracker, quote of the day, current book and reading progress, calendar and to-dos.

## Repository layout

```
t-display-dashboard/      the dashboard: code.py, fonts/, lib/, settings.toml.example
  docs/                   screen previews
tools/
  mkfont.py               TTF/OTF -> BDF bitmap font generator (then bdftopcf -> .pcf)
  simulator/              run code.py on a desktop with fake hardware and sample data
```

The Kite login redirect page lives in its own repo: [kite-redirect](https://github.com/agarwalsarthak121/kite-redirect) (GitHub Pages).

## Secrets

Wi-Fi passwords and API keys go only in `settings.toml` on the board. That file is git-ignored; use [`settings.toml.example`](t-display-dashboard/settings.toml.example) as the template.

## Desktop simulator

Preview screens and test the code without the board:

```bash
pip install adafruit-blinka-displayio blinka-displayio-pygamedisplay pygame
SHOW=news OUT=news.png python tools/simulator/harness.py      # render one screen to a PNG
python tools/simulator/dryrun.py                              # real web server on 127.0.0.1:8080
SHOW=pet python tools/simulator/strict.py                      # like harness.py, but drawing outside a bitmap fails as on the board
```

Useful variables for `harness.py`: `SHOW` (weather, port, markets, cric, news, clock), `THEME` (terminal, glass, neon, eink, aura, classic), `SHOTS=<dir>` (one PNG per screen plus a contact sheet; `ONLY=weather,clock` limits it), `FAKE_HOUR` (e.g. 23 for night mode), `WCODE` and `ISDAY` (Open-Meteo weather code and day/night, to preview skies), `LOGIN=1` (fake Kite login with holdings and positions; `POS_FAIL=1` makes the positions call fail, `NO_POS=1` returns none), `STEPS`, `OUT`.

Outage testing: `WIFI_BOOT_FAILS=3` (router slower than the board), `WIFI_DOWN=100-250` and `NEWIP=1` (Wi-Fi drop between loop steps, new IP after), `NET_DOWN=100-400` (internet down, Wi-Fi fine), `FASTCLOCK=1` (each loop step counts as 1 s of board time), `NVMFILE=nvm.bin` (keep the board's NVM between runs, e.g. to test the saved Kite login), `EVAL='...'` (run code inside the dashboard at step 9).

## Making fonts

```bash
python tools/mkfont.py Inter-Bold.otf 24 all news24.bdf && bdftopcf -o news24.pcf news24.bdf
```

Modes: `digits`, `money` (digits plus ₹ and signs), `all` (printable ASCII plus ° and ₹).

## room-sensors

Second board (ESP32, Arduino): DHT22, LDR and touch pad, feeding the dashboard over Wi-Fi. See [room-sensors/README.md](room-sensors/README.md).

## teji-mandi

Google Apps Script that watches the "Teji Mandi Stocks Recommendation" mails in Gmail every 5 minutes and relays today's new calls to a private Adafruit IO feed, which the dashboard reads (`/teji` page). A mail with "Teji Mandi" and "Rebalance" in its subject (e.g. "Teji Mandi Flagship Portfolio Rebalance Available - Execute Now") is relayed as a critical alert: the board sounds an alarm every 2 minutes (5 times, also at night), strobes the LED ring red and white, shows a flashing red REBALANCE screen and sends an urgent ntfy push, until a board button or the touch pad is pressed. Test it with `sendRebalTest` in the script or "Test rebalance alert" on `/teji`. Set `SENDER`, `AIO_USER` and `AIO_KEY` at the top before running `setup`. See the comment at the top of [teji_mandi_watch.gs](teji-mandi/teji_mandi_watch.gs).
