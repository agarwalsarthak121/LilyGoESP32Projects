# T-Display-S3 desk dashboard

A Wi-Fi desk dashboard for the **LilyGO T-Display-S3** (ESP32-S3, 1.9" 320×170 screen), written in **CircuitPython 10**. It rotates through weather, your Zerodha portfolio, market indices, live cricket and top news, and turns into a dim analog clock at night.

| | |
|---|---|
![Retro terminal look](docs/theme-terminal.png)

*(The default **retro terminal** look. There are five more: glass cards, neon, minimal e-ink, aura and the original grey classic; see [Looks](#looks-themes). Previews are from the desktop simulator with sample data.)*

## Screens

| Screen | What it shows | Data source |
|---|---|---|
| **Weather** | Temperature, feels-like, low/high, humidity, wind, PM2.5, and an analog clock with smooth hands, the date and how much of the day has gone | [Open-Meteo](https://open-meteo.com) forecast + air quality (no key) |
| **Portfolio** | Today's P&L (holdings plus open and closed positions) and total P&L, invested and current value, stock count, and a ticker of the biggest movers and today's positions P&L | [Kite Connect](https://kite.trade) Personal API (free) |
| **Markets** | SENSEX, NIFTY 50, NASDAQ, S&P 500 with change and open/closed state | Yahoo Finance chart feed (India), [FMP](https://financialmodelingprep.com) free API (US) |
| **Cricket** | Live scores for up to 6 matches you follow, one at a time (8 s each): teams, score, overs, both batters; bowler, run rates, recent balls and last wicket on the ticker | Cricbuzz match data (no key; the match on screen every ~20 s). `CRICKET_SOURCE = "rss"` switches back to the ESPNcricinfo feed |
| **News** | Top 10 India headlines, one at a time in large text, with source and a progress bar | Google News India RSS (falls back to The Hindu, then Times of India) |
| **To-do** | Your task list: due dates (overdue in red), high-priority marks, ticked-off tasks | Managed at `/todo` on your phone, kept on the board |
| **Ask AI** | Your question and Gemini's answer, in the biggest type that fits; stays until you ask again | Gemini API (your key); asked at `/ask` on your phone |
| **My stocks** | The holdings and open positions you pick: price (LTP), LTP, your P&L, today's change (▲/▼ and %) and its stop-loss/target, in large type, three per page | Kite holdings and positions; picked at `/stocks` on your phone |
| **Holdings heatmap** | A tile per stock, sized by value, coloured by today's move | Kite holdings |
| **Stat of the day** | A player's international numbers this year plus career line; a cricket fact when offline | ESPNcricinfo Statsguru |
| **Trivia** | An India quiz question; the answer lights up after 30 s | `trivia_india.txt` on the board (241 questions, add your own) |
| **Internet** | Ping graph, router ping, Wi-Fi signal, board speed test, router uptime, outage log | Ping, Cloudflare speed test, router UPnP |
| **Pet** | Sheru, an Indian indie dog whose mood follows today's P&L; feed him with BOOT | Kite + NVM |
| **Night clock** | Large dim analog clock, date, temperature (23:00–07:00 by default) | — |
| **Animations** | Nine screensavers: matrix rain, fire, starfield, aurora, fireworks, mystify, pipes, Game of Life and a bouncing clock. For night mode (`NIGHT_SCREEN`) or played on demand from `/anim` or with BOOT | — |

## Looks (themes)

Pick the look on the board's **Settings** page (or `/theme`, which lists them all); the board restarts to switch. `THEME` in `settings.toml` sets it too. Six looks:

| Look | `THEME` | Style |
|---|---|---|
| **Retro terminal** (default) | `terminal` | Its own screens, laid out like a text-mode terminal (below) |
| **Glass cards** | `glass` | Its own screens as frosted phone-style widgets on gradients tinted per screen |
| **Neon / cyberpunk** | `neon` | Its own screens as a heads-up display: glowing numbers, brackets, segmented meters |
| **Minimal e-ink** | `eink` | Its own screens as calm typography: big type, hairline rules, one teal accent |
| **Aura** | `aura` | A different visual language per screen (below) |
| **Classic** | `classic` | The original grey look |

| Retro terminal | Glass cards |
|---|---|
| ![Retro terminal](docs/theme-terminal.png) | ![Glass cards](docs/theme-glass.png) |
| **Neon / cyberpunk** | **Minimal e-ink** |
| ![Neon](docs/theme-neon.png) | ![E-ink](docs/theme-eink.png) |

### Retro terminal

Not a recolour: every screen is rebuilt as a 53 x 13 text-mode terminal (the board's own 6 x 12 pixel font) under an inverse-video status bar, with a `desk:~$` command line, ASCII bars, phosphor line graphs, big blocky pixel numbers, a blinking cursor and scanlines. Gains are bright green, losses red, warnings amber, and the night clock and status bar turn dim amber.

| Screen | Layout |
|---|---|
| **DESK** (new) | `status --all`: one line each for weather and AQI, today's P&L, NIFTY/SENSEX, the cricket score, open to-dos, the top headline and the internet, plus today's at-desk strip from the presence sensor (one cell per 30 minutes) |
| Weather | `weather --town`: big temperature, condition, feels/low/high, humidity, wind, pressure, AQI band, a 24-hour temperature graph, room temperature |
| Portfolio | `kite pnl --today`: big P&L, total, invested/current, the five biggest movers with centred +/- bars, positions |
| My stocks | `kite ls --picked`: a table of symbol, LTP, day %, P&L and stop-loss/target, 10 per page |
| Holdings | `du -h ~/holdings`: every holding by value with a weight bar coloured by today's move |
| Markets | `quote --indices`: each index's value and % change in double-size type, open/closed |
| Cricket | `score --live`: both teams' scores in double size (the batting side marked), batters, bowler, run rates, recent balls, last wicket, the equation |
| News | `tail -f /var/log/news`: the headline typed out in double size, then the next two |
| To-do, Trivia, Stat, Ask AI, Advisor, Teji | `todo ls`, `quiz --india` with a countdown bar, `statsguru`, `ask gemini` with the answer typed out, `advisor --pick`, `teji --calls` |
| Pet | `cat ~/sheru`: an ASCII dog that wags with the market, its mood, words and a belly bar |
| Clock | Huge blocky time, seconds, the date, weather, how much of the day has gone, `uptime` |

The DESK screen is added to the front of your screen order once; Settings can move or drop it. The terminal screens read the same data as the other looks (the original screens keep fetching in the background), and the animations and rebalance alert keep their own look.

### Glass cards, neon and minimal e-ink

Each has its own screen layouts too (the same screens and the DESK overview as the terminal, built in its own style):

- **Glass cards**: frosted rounded widgets on deep gradients tinted per screen. DESK is four widgets (weather with an AQI meter, today's P&L, markets, the cricket score or your to-dos); weather has a hero card with a 24-hour area graph and three small cards; the portfolio shows movers as a bar chart around a midline; holdings are a treemap of tiles sized by value; the clock is an analog dial beside the time; Ask AI is a chat with bubbles.
- **Neon / cyberpunk**: a `SYS//` heads-up display on black and purple with a floor grid, bright corner brackets, numbers with a magenta "chromatic" shadow, segmented meters for AQI, P&L and index moves, a `>> INCOMING` news screen that decrypts line by line, and a scrolling news marquee on DESK.
- **Minimal e-ink**: black and soft white with hairline rules and lots of space. DESK reads like a note ("Good evening." then "24° and fog", "+₹2,270 today", "NIFTY is up"); weather is one huge temperature and three quiet columns; the clock is just the time and the day.

The looks live in their own files (`ui_common.py` plus `ui_terminal.py`, `ui_glass.py`, `ui_neon.py`, `ui_eink.py`, next to `code.py`), and the board loads only the one in use. If its file is missing, that look falls back to its colours on the aura screens. The night clock dims in every look, and the animations and the rebalance alert keep their own look.

### `aura`

Each screen borrows a different, well-known visual language, so you can tell them apart from across the room:

| Screen | Idea | Details |
|---|---|---|
| Weather | **Living sky**, after weather apps like CARROT where the background *is* the forecast | The gradient follows time of day (dawn, day, dusk, night) and conditions (cloud, fog, rain, storm, snow). Frosted-glass cards, a drawn weather symbol, and a Swiss station clock. PM2.5 is coloured by air-quality band. |
| Portfolio | **Mood dial** | A red-to-green dial (a preview of the servo P&L gauge project) whose needle eases to today's % move; the whole backdrop glows green or red with the day. |
| Markets | **Trading terminal**, after the Bloomberg Terminal's amber-on-black | One row per index: open/closed dot, value, % change, absolute change and a centred change bar (full bar = 2 %). |
| Cricket | **Broadcast scorebug** | Team-colour blocks (countries and IPL sides), a big score, a red dot for the batting side and a LIVE pill, on a mown-pitch backdrop. |
| News | **TV lower third** | Red TOP STORY tag, big white headline with a red rule, source and progress dots. |
| Clock | **Station clock** | White Swiss-railway face with the red "lollipop" seconds hand by day; dim warm amber at night so the room isn't lit blue. |

| | |
|---|---|
| ![Weather at dusk](docs/aura-weather-dusk.png) | ![Station clock](docs/aura-clock.png) |

### `classic`

The original grey look:

| | |
|---|---|
| ![Weather](docs/classic-weather.png) | ![Portfolio](docs/classic-port.png) |
| ![Markets](docs/classic-markets.png) | ![Cricket](docs/classic-cric.png) |
| ![News](docs/classic-news.png) | ![Night clock](docs/classic-night.png) |

## More screens

| | |
|---|---|
| ![To-do](docs/extra-todo.png) | ![Holdings heatmap](docs/extra-heat.png) |
| ![My stocks](docs/extra-stocks.png) | ![Stat of the day](docs/extra-stat.png) |
| ![Trivia](docs/extra-trivia.png) | ![Internet health](docs/extra-net.png) |
| ![Pet](docs/extra-pet.png) | ![Matrix rain](docs/extra-matrix.png) |
| ![Fire](docs/extra-fire.png) | ![Starfield](docs/extra-stars.png) |

- **To-do:** open `http://<board-ip>:8080/todo` to add tasks (with an optional due date and high priority), tick them off, edit, reorder, sort by priority and due date, and clear done ones. The board shows five at a time and pages through the rest every 6 seconds (BOOT for the next page). Due dates read "Today", "Tomorrow", a weekday, a date, or "3d late" in red. The list is kept on the board (NVM). Phone shortcuts can add tasks with `/todo/add?t=Buy+milk` (optional `&p=1` for high priority, `&d=2026-11-20` for a due date), and `/todo.json` returns the list. The screen font is English letters only, so other scripts show as "?" on the board (they're kept on the web page).
- **Ask AI:** put `GEMINI_API_KEY = "..."` in `settings.toml` (a key from Google AI Studio; it is only read from that file and never shown on the web pages), copy `google_roots.pem` next to `code.py` (CircuitPython's built-in certificate list doesn't cover Google's API servers; without the file the page reports `MBEDTLS_ERR_X509_FATAL_ERROR`), restart, then open `/ask` ("Ask AI" on the home page), type a question and press Ask. The board asks Gemini for a plain-text answer of at most 420 characters, jumps to the Ask AI screen and shows it in the largest of four type sizes that fits. The answer stays there, also after a restart, until you ask something else or press clear. The first question puts the screen in the rotation (after Weather); with no answer yet it is skipped. `GEMINI_MODEL` picks the model (default `gemini-flash-latest`). If Google refuses, the page shows its message and the board keeps the previous answer.
- **My stocks:** open `http://<board-ip>:8080/stocks` (or "My stocks" on the home page) and tap **+ Add** next to the holdings or open positions you want; ▲ ▼ reorder them, ✕ removes one, and there's Add all, Sort A-Z, Remove closed and Remove all. Positions are the ones on Kite's Positions page: intraday (MIS), F&O (NRML) and delivery shares bought today (CNC, which move to holdings the next day). On the board they carry the product in amber under the symbol, and an option or future whose full name doesn't fit drops its expiry (`NIFTY 24000 CE`). A position's P&L is worked out like Kite's (sell value − buy value + quantity × LTP), and a short shows a negative quantity. A picked position that has been closed is hidden on the board and marked "position closed" on the page. Each stock takes two lines in large type: the symbol and your total P&L in ₹ on the first; on the second its stop-loss and target (if set), today's change (per share and in %, or just the % when the line is full) and the LTP. Open positions also carry their product (MIS, NRML, CNC) in amber. A green ▲ means the stock is up today, a red ▼ down, a grey bar unchanged; the header adds up today's ₹ move across your picks. Three stocks fit on a page; with more, the board flips pages every 6 seconds (BOOT for the next page) and stays on the screen long enough to show them all. Prices refresh every `KITE_EVERY` seconds (5) while this screen is up in market hours. Picking your first stock turns the screen on (after Portfolio) if it was off. The picks are kept on the board (up to 30), survive restarts and the Settings reset, and can also be set as `STOCK_PICKS` in `settings.toml` (positions as `SYMBOL:PRODUCT`). Skipped in the rotation until you log in to Kite.
- **Stop-loss and target alerts (My stocks):** on `/stocks` every picked stock has Stop-loss and Target boxes; fill in either or both and press Set (empty both to remove). Type your [ntfy](https://ntfy.sh) topic in the Alerts box at the top once and press "Send a test" (install the ntfy app on your phone and subscribe to the same topic). When the price reaches a level, the board sends one notification ("RELIANCE: stop-loss hit", with the price, today's move and your P&L) and the row shows `SL HIT` in red or `TGT HIT` in green until you set the alert again. Before that, the row's second line shows the levels in amber (`SL 2800  T 3100`). For a short position the stop-loss sits above the price and the target below. A level that would trigger straight away is refused. Prices are checked whenever they refresh: every `KITE_EVERY` seconds (5) while My stocks is on screen in market hours, otherwise about once a minute; nothing is checked while you're logged out of Kite or the board is off. If a notification can't be sent the alert stays armed and is retried a minute later. Alerts and the topic are kept on the board (also over restarts and the Settings reset); `NTFY_TOPIC` and `NTFY_SERVER` can also go in `settings.toml`. Anyone who knows an ntfy topic name can read it, so keep it unguessable.
- **Buzzer (sounds):** wire a passive buzzer module (the blue MH-FMD "low level triggered" kind) with three female-to-female jumpers: **VCC → 3V** (not 5V: at 5 V the 3.3 V signal can't switch it off fully and it hums), **GND → G**, **I/O → 1** (GPIO 1). No soldering if the board has its header pins. It plays a falling alarm (twice) when a stop-loss is hit, a rising tune for a target, a siren when a wicket falls in a match you follow (Cricbuzz source), and a two-note chime when the Kite login runs out. Settings → Sound switches each one on or off, mutes the buzzer, allows sound in night mode (off by default), changes the pin (`BUZZER_PIN`, restart) and has links to try every sound. For a buzzer that sounds on HIGH instead, set `BUZZER_ACTIVE = "high"` in `settings.toml`. A sound holds the board for up to 2.5 seconds.
- **Holdings heatmap:** a squarified treemap of your Kite holdings (up to 16 tiles; the rest fold into "+N MORE"). Skipped in the rotation until you log in.
- **Cricket:** scores come from Cricbuzz's match data (free, no key), the same data its match page shows: score and overs per innings, both batters with runs and balls (the striker has a *), and on the ticker the match status, run rates, the bowler's figures, recent balls and the last wicket. It's not an official API, so it can change; `/cricket/debug` shows what the board last got. Open `/cricket` ("Cricket matches" on the home page) and tap **+ Follow** on each match you want; ✕ stops one, **show** jumps the board to it. With more than one, the cricket screen shows each for `CRICKET_MATCH_SECONDS` (8) with "2/3" in the corner, BOOT skips to the next, and it stays up long enough to show them all. The followed matches survive restarts; one that has left the live feed (finished) for 30 minutes is dropped. `CRICKET_TEAM` takes several teams (`India, Mumbai Indians`) and follows their new matches automatically, but not one you stopped following. One feed read refreshes every match; overs and batters are fetched for the match on screen.
- **Stat of the day:** one player per day from `STAT_PLAYERS` (Cricinfo player ids). Shows this year's runs or wickets, five key numbers and the career line, refreshed every 6 hours. If Statsguru can't be read it shows a cricket fact instead; `/stat/debug` on the board's web page shows what it got.
- **Trivia:** 241 India questions in `trivia_india.txt` — history, geography, polity, science and ISRO, sports, culture, cinema, food, economy and Uttar Pradesh — shuffled so none repeats until all have been asked. Add your own as `CATEGORY|Question|Right answer|Wrong|Wrong|Wrong` lines. The bar counts down, then the right answer turns green for 8 seconds; the screen stays up for the whole question when auto-rotating. `TRIVIA_SOURCE = "world"` switches to Open Trivia DB (mostly US/UK questions) and `"mix"` alternates.
- **Internet:** pings `PING_HOST` (1.1.1.1) every 5 s while showing (every minute otherwise) and the router, Wi-Fi signal strength, a download speed test every 30 minutes (BOOT runs one now; up to 1 MB from CacheFly, then Cloudflare or Tele2 if that fails; retried after 2 minutes if all fail; it measures the board's own speed, which is far below your line's), the router's uptime if it answers UPnP (many do; otherwise "n/a"), and the last outage.
- **Pet:** Sheru, a desi indie dog with a red collar. His tail wags faster the better the day, his tongue comes out when we're up, and on a red day his ears go back and his tail tucks (thrilled above +1.5%, worried below −1.5%). He gets hungry after 8 hours without roti (his steel bowl appears), and sleeps curled up at night. His birthday, last meal and meal count survive restarts. Feed him with BOOT or at `/pet`.
- **Animations:** set `NIGHT_SCREEN` (Settings → Night mode) to `matrix`, `fire`, `stars`, `plasma`, `fireworks`, `mystify`, `pipes`, `life`, `bounce` or `cycle` (a different one every 20 minutes). To play one whenever you like, open `/anim` ("Animations" on the home page), choose how long (1 minute to 1 hour, or until you stop it) and press Play; Stop is on the same page. On the board, BOOT on the weather, portfolio, markets or clock screen starts a random animation for 5 minutes, BOOT again moves to the next one, and KEY stops it. When it ends the board goes back to the normal rotation, or to the night screen at night. They can also go in `SCREEN_ORDER`.

  ![Animations](docs/extra-animations.png)

**Profit bell:** the buzzer rings once when a stock in My stocks goes above **₹1,000 profit** (Settings → Sound; change the amount or untick it). It rings again only after that stock's profit has dropped below 90% of the amount, so a P&L hovering around the line doesn't keep ringing, and stocks already above it when the board starts stay quiet. It also sends an ntfy notification to your phone (untick *...and send a notification* to turn that off). Target and stop-loss alerts are unchanged.

## Room sensors (second ESP32, optional)

A second ESP32 on the same Wi-Fi with a DHT22, an LDR light sensor and a touch pad, serving its readings at `http://192.168.1.16` (change the address at **http://board:8080/room**). Every 5 s the LilyGO reads it: it tries the usual JSON addresses (`/data`, `/api`, `/json`, `/sensors`, ...) and falls back to reading the values off the board's page.

- **Weather screen:** the second line shows the room, e.g. *Room 21.2° 72%* (low/high moves onto the *Feels* line).
- **Dark room:** when the light sensor says Dark, the LED ring becomes the night light (night-light colour and brightness), even in the day. Switch on the LED ring page. A number reading needs a rule on `/room`, e.g. `>3000`.
- **Touch gestures:** the room board sends single tap / double tap / long press to `/room/tap` the moment they happen (sketch in [`room-sensors/`](../room-sensors)); the 5-second reading catches any that got lost.
  - **Single tap → next screen**, **double tap → previous screen** (like the KEY button: the first tap only wakes a sleeping screen, and at night it wakes the other screens for 60 s), **long press → auto-rotate on/off** (saved, same as `/rotate`).
  - The LED ring confirms: 1 white blink, 2 white blinks, and a green glow (auto-rotate on) or red glow (off). Switch the blink off on the LED ring page. `/room` shows the last gesture and counts.
- If the board stops answering, the LilyGO backs off (10 s, 20 s, 40 s ... up to 5 minutes between tries) and the weather screen goes back to low/high.

![Weather screen with room readings](docs/weather-room.png)

## LED ring (optional)

A 16-LED WS2812B (NeoPixel) ring: **5V → 5V side pin 1**, **GND → any G** (3V side pin 3 is free), **DI → GPIO 13 (5V side pin 5)**. DO stays empty. No library needed (uses the built-in `neopixel_write`).

- **Normally:** a soft green/red glow for today's P&L — or pick a minutes clock, a light while you're at the desk, slow rainbow, spinning comet, fireplace, ocean waves, twinkling stars, breathing colour, solid colour (colour picker), or off.
- **One-off effects to try:** rainbow, party strobe, police, heartbeat, sparkle.
- **Brightness:** − / + buttons and 5–60% presets at the top of `/leds`, applied at once.
- **Flashes:** red for a wicket, green spin for the profit bell, gold/red for target/stop-loss, blue breathing for the break reminder, a warm wipe when you sit down.
- **Night light:** in night mode the ring glows warm amber at its own, much lower brightness (default 5%, with − / + and 1–20% presets on `/leds`), even when you're away from the desk. Colour picker, preview button, and a switch to turn it off. Wicket/alert flashes stay off at night unless you tick *Also flash at night*.
- In the day it's dark while you're away. Brightness capped at 25% (max 60%): 16 LEDs at full white draw about 1 A.
- **http://board:8080/leds** — try every effect, pick the idle mode, switch events on/off.

## Presence sensor (optional)

A Waveshare HMMD mmWave radar (24 GHz) tells the board whether you're at the desk.
No soldering: jumper wires from its 5-pin header to the LilyGO's **left header**, counting pins from the USB end:

| Sensor | LilyGO pin |
|---|---|
| 3V3 | 1 (3V) |
| GND | 2 (G) |
| OT2 | 5 (GPIO 16) |
| TX | 9 (GPIO 44) |
| RX | 6 (GPIO 21), optional. Not GPIO 43: the ESP32-S3 prints boot messages there, which freezes the sensor |

Point the gold antenna side at your chair. What it does:

- The screen turns off after **AWAY_MINUTES** (default 5) with nobody there, and comes back the moment you sit down. A button press wakes it too; that first press doesn't change the screen.
- After you've been away a while, the pet says hello.
- The clock screen shows **AT DESK 3H 20M**, today's desk time.
- Every **BREAK_MINUTES** of one sitting (default 60), the pet suggests a stretch and the buzzer plays a soft chime.
- No beeps while you're away (ntfy alerts still go out).

**Range:** radar sees through walls and several metres out, so movement elsewhere in the room or the next room can keep it saying "someone there". On `/presence`, tap **Only notice people up to 1.4 m** (or set *Only notice people up to* in Settings) so only someone in your chair counts. This is sent to the sensor over its RX wire (white, GPIO 21) at every start, because the sensor forgets it when the power goes off. *Sensor absence delay* sets how many seconds it waits before reporting nobody.
If the sensor ever goes quiet (stuck in configuration mode), the board notices: it closes configuration again and, if needed, restarts the sensor. This happens after every settings change and at start-up, and there is an **Unstick it** link on `/presence`. If it is still silent, unplug the USB for 10 seconds.

**Range rule:** the sensor's Range reading decides who counts. **100 or less** counts as you at the desk, **200 or more** as someone elsewhere in the room (away), and in between keeps the last decision so it doesn't flicker. Change or turn it off in Settings.

**Daily summary:** at **23:00** (Settings → *Daily desk summary to ntfy at*; blank = off) the board sends your ntfy topic a summary of the day: time at the desk, time away between your first arrival and 23:00, number of sittings and the longest one, and break reminders. The day's numbers are saved every 10 minutes, so a restart keeps them. `/presence/summary` shows today's so far and can send it now.

**Desk timeline:** the board records which 5-minute slots you were at the desk (90 s or more of the slot), and keeps the last 35 days in its memory. **http://board:8080/desk** shows today's sittings, a day-by-day timeline (green = at the desk, grey = away, blank = no data), an hour-of-day profile, weekday averages and plain-English insights for the last 7 or 30 days: average desk time (and vs the week before), usual start and finish, most active hours, the quietest hour inside your usual day, busiest/lightest weekday and the longest sitting. `/desk.csv` downloads a row per day. Today is left out of the averages until it's over.

![Desk timeline](docs/desk-timeline.png)

**Fixed objects:** something right next to the sensor (a wireless charger, cables) can read as a person all the time, at the same distance. A person's reading always wobbles, so a reading that stays within 2 for *Ignore a reading that hasn't moved for* seconds (default 60) is learnt as a fixed object and ignored. A reading outside that band counts as a person again at once.

**http://board:8080/presence** is a live test page. It shows the OT2 pin, the sensor's serial lines, the distance, and when the screen will turn off. The screen never turns off until the sensor has seen someone at least once, so an unplugged sensor can't blank the screen.

## Buttons

- **KEY** (GPIO14): next screen. At night it wakes the other screens for 60 seconds.
- **BOOT** (GPIO0) does something on some screens: next page (To-do, My stocks), next match (Cricket), next headline (News), reveal the answer, then next question (Trivia), next player (Stat), feed (Pet), run a speed test now (Internet).

## Install

1. Flash **CircuitPython 10.x** for the LilyGO T-Display-S3 (from [circuitpython.org](https://circuitpython.org/board/lilygo_tdisplay_s3/)).
2. Copy `code.py`, the `ui_*.py` files, `trivia_india.txt`, `fonts/` and `lib/` from this folder to the `CIRCUITPY` drive (or upload them through the web workflow at `http://<board-ip>/code/`).
3. Copy `settings.toml.example` to the board as `settings.toml` and fill in your Wi-Fi, town and API keys.
4. The board restarts and the screens appear. Its IP address is printed on the serial console.

## Board web page (port 8080)

Open `http://<board-ip>:8080` on a phone or laptop on the same Wi-Fi:

| Page | Use |
|---|---|
| `/` | Kite login link, paste-the-redirect-URL form, links to everything below |
| `/todo` | Add, tick off, edit, reorder and clear to-do tasks |
| `/anim` | Play an animation now, for a set time or until stopped |
| `/presence` | Live presence-sensor test: OT2 pin, serial lines, distance, desk time |
| `/ask` | Ask Gemini a question; the answer goes on the Ask AI screen |
| `/stocks` | Pick the holdings and open positions for the My stocks screen, set stop-loss/target alerts and the ntfy topic, reorder or remove them; shows each one's LTP, today's move and P&L |
| `/settings` | **Settings**: turn screens on/off, reorder them, jump to one; auto-rotate and seconds per screen; night mode on/off, hours, night screen and brightness; theme and day brightness; news, trivia, cricket, weather town, pet name, ping host |
| `/kite` | Where the Kite login lands (via the https redirect page) |
| `/cricket` | Follow or stop following live matches (up to 6), jump the board to one, or stop following all |
| `/cricket/debug` | Raw details of the cricket feed, for troubleshooting |
| `/rotate?on=0` / `?on=1` | Turn auto-rotate off / on |
| `/pet` | See when the pet last ate and feed it from your phone |
| `/debug` | Recent errors, speed test and router-uptime results, memory: send a screenshot if something isn't working |
| `/stat/debug` | What the Stat of the day screen got from Statsguru |
| `/theme` | Switch between the six looks: retro terminal, glass cards, neon, minimal e-ink, aura, classic (saved on the board, restarts it); "Use settings.toml" goes back to the `THEME` setting |

### Daily Kite login

Kite access tokens expire every morning (around 07:30 IST). Kite only accepts an **https** redirect URL, so the login goes through a tiny GitHub Pages page ([kite-redirect](https://github.com/agarwalsarthak121/kite-redirect)) that forwards the `request_token` to the board:

1. In your Kite developer app, set the redirect URL to the GitHub Pages URL.
2. Each morning open `http://<board-ip>:8080`, tap **Login with Kite**, and sign in.
3. If the forward fails, copy the URL you land on and paste it into the form on the board's page.

## Settings

Most settings can be changed from your phone at `http://<board-ip>:8080/settings`. Changes are saved on the board (in NVM), survive restarts, and win over `settings.toml`; most apply instantly, and the page says when one needs a restart (theme, weather town, trivia source, pet name, number of headlines). Changing the town looks up its latitude and longitude for you. "Reset" forgets everything set on the page and goes back to `settings.toml`. API keys and the Wi-Fi password stay in `settings.toml` only.

`settings.toml` holds the defaults; see [`settings.toml.example`](settings.toml.example) for every key. The most useful ones:

| Key | Default | Meaning |
|---|---|---|
| `THEME` | `terminal` | `terminal` (retro green screen), `glass` (frosted cards), `neon` (cyberpunk), `eink` (minimal), `aura` (a different style per screen) or `classic` (the original grey look) |
| `SCREEN_ORDER` | `weather,ask,todo,portfolio,stocks,heatmap,markets,cricket,stat,news,trivia,net,pet` | Which screens rotate, in order (also available: `clock`, `matrix`, `fire`, `stars`) |
| `GEMINI_API_KEY` | (none) | Key for the Ask AI screen (settings.toml only) |
| `GEMINI_MODEL` | `gemini-flash-latest` | Gemini model for Ask AI |
| `NTFY_TOPIC` | (none) | ntfy topic for stop-loss/target notifications (easier: set it at `/stocks`) |
| `NTFY_SERVER` | `https://ntfy.sh` | ntfy server, if you run your own |
| `BUZZER_PIN` | `1` | GPIO for the buzzer's I/O pin, or `off` (also in Settings → Sound) |
| `BUZZER_ACTIVE` | `low` | `low` for buzzer modules that sound when the pin is LOW (MH-FMD), `high` for the others |
| `STOCK_PICKS` | (none) | What My stocks shows, comma separated: holdings by Kite symbol, positions as `SYMBOL:PRODUCT` (`RELIANCE,M&M,NIFTY25NOV24000CE:NRML`); easier to pick at `/stocks` |
| `NIGHT_SCREEN` | `clock` | What shows at night: `clock`, `matrix`, `fire`, `stars`, `plasma`, `fireworks`, `mystify`, `pipes`, `life`, `bounce` or `cycle` |
| `STAT_PLAYERS` | Kohli, Rohit, Bumrah, Gill | `id:Name` or `id:Name:bowl`, comma separated (the id is in the player's Cricinfo URL) |
| `STAT_CLASS` | `11` | `11` all internationals, `1` Tests, `2` ODIs, `3` T20Is |
| `TRIVIA_SECONDS` / `TRIVIA_SOURCE` | `30` / `india` | Time to think; `india` (the file), `world` (Open Trivia DB) or `mix` |
| `PET_NAME` / `PING_HOST` | `Sheru` / `1.1.1.1` | Pet's name; what the Internet screen pings |
| `SCREEN_SECONDS` | `15` | Seconds per screen |
| `AUTO_ROTATE` | on | `off` = change screens only with the KEY button |
| `NEWS_SECONDS` / `NEWS_PER_VISIT` | `6` / `10` | Seconds per headline / headlines per visit |
| `NIGHT_HOURS` | `23-7` | Night clock hours (`""` turns it off) |
| `DAY_BRIGHTNESS` / `NIGHT_BRIGHTNESS` | `0.6` / `0.05` | Backlight levels |
| `WATCHDOG` | on | `off` disables the 2-minute hang watchdog (handy while debugging) |

## How it works

- One main loop does everything: fetches data on timers, serves the web page, reads the buttons, and animates the clock hands and tickers. Nothing may block for long, so network calls have short timeouts and finished sockets are freed straight away.
- `adafruit_httpserver` is patched in `code.py` so a browser's empty "preconnect" socket can't freeze the board (the stock library loops forever on a 0-byte read).
- Fonts are Inter, converted to bitmap PCF fonts with [`tools/mkfont.py`](../tools/mkfont.py).
- The aura backgrounds are one 320×170 bitmap per screen with a 32-colour palette (16 gradient shades plus 16 darker "glass" shades for the cards), ordered-dithered so there's no banding. Changing the sky or the P&L mood only rewrites the palette, which is instant.
- Refresh rates are tuned to the free API limits: weather every 10 min, Kite every 5 s on screen in market hours, cricket every ~20 s for the match on screen (Cricbuzz), Indian indices every 60 s on screen, US indices every 12 min (FMP allows 250 calls a day), news every 15 min.

## Outages and power cuts

The dashboard is built to look after itself:

| What happens | What the board does |
|---|---|
| **Power cut** (the board boots before the router) | Shows "Waiting for Wi-Fi" and keeps retrying, then starts normally. |
| **Wi-Fi drops** (router restart) | Shows a red **NO WI-FI** badge and reconnects (after 10 s, 20 s, 40 s, then every minute). If the router hands out a new IP, the web page moves to it. After 20 minutes without Wi-Fi it restarts itself in case the Wi-Fi chip is stuck. |
| **Internet down, Wi-Fi fine** | After two failed requests it checks a tiny Google test page. If that fails too, it shows **OFFLINE**, stops trying the data sources (so the clock never freezes), and re-checks every 30 s. Screens keep their last values. |
| **Back online** | Every screen refreshes at once and the badge disappears. |
| **Unexpected error** | Logged and skipped. More than 10 errors in a minute restarts the board. If `code.py` ever stops with an error, CircuitPython restarts it. |
| **Total hang** | The chip's watchdog resets the board after 2 minutes. Set `WATCHDOG = "off"` while debugging over the serial REPL. |
| **Kite login** | Kept on the board (NVM) until it expires around 07:30, so a restart mid-day doesn't log you out. |

Requests time out after 8 seconds. Tip: reserve the board's IP address in your router so the web page's address never changes.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Portfolio shows `--` | Do the daily Kite login at `http://<board-ip>:8080` |
| Page at port 8080 won't open | Make sure your phone is on the same Wi-Fi; wait a few seconds and retry. After a router restart the board may have a new IP (shown in the Portfolio ticker and on the serial console) |
| Red OFFLINE / NO WI-FI badge | The board noticed an outage; it clears itself when the connection is back |
| `no module named ...` on the serial console | Copy the whole `lib/` folder again |
| News says "News failed" | The error names the feed and HTTP status; it retries every 2 minutes |
| Cricket score but no overs/batters | You're on the Cricinfo feed (`CRICKET_SOURCE = "rss"`), which often has only scores: remove that line to use Cricbuzz |
| Cricket screen says "Cricbuzz said HTTP …" | Cricbuzz refused the board for now; it retries by itself. `/cricket/debug` shows what came back |

## Credits

- Weather layout inspired by [VolosR/tDisplayS3WeatherStation](https://github.com/VolosR/tDisplayS3WeatherStation).
- Libraries in `lib/` are from [Adafruit](https://github.com/adafruit) (MIT licence).
- Fonts generated from [Inter](https://rsms.me/inter/) (SIL Open Font Licence).
