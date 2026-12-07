# VimanPath — বিমানপথ — विमानपथ

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24937954.svg)](https://doi.org/10.5281/zenodo.24937954)

**A learning aircraft tracker for Windows, in Assamese, English and Hindi.**

VimanPath shows the aircraft flying around you — on a radar-style map, in a list, and in your own sky ("look north-east, 25° up") — and explains every number in simple words. It decodes the real ADS-B radio messages that aircraft broadcast on 1090 MHz, and lets you take each message apart, bit by bit, in your own language.

As far as we know, it is the first aircraft tracker with an Assamese interface, and the first ADS-B learning tool in Assamese and Hindi.

It is the companion of [UpagrahaPath](https://github.com/amittalukdar-ai/UpagrahaPath), the Assamese satellite tracker: the same RTL-SDR dongle receives weather satellites there and aircraft here.

## Download

Get **VimanPath-1.0.1-windows.zip** from the [Releases page](https://github.com/amittalukdar-ai/VimanPath/releases), unzip it anywhere, and double-click **VimanPath.exe**. No installation and no Python needed. If Windows says "Windows protected your PC", click **More info → Run anyway** (the app is new and not signed by a company).

## How to cite

Talukdar, A. (2026). *VimanPath: a learning aircraft tracker in Assamese, English and Hindi* (Version 1.0.1) [Computer software]. Zenodo. https://doi.org/10.5281/zenodo.24937954

## Three ways to use it

1. **Practice sky** — pretend aircraft around your town, sent as real ADS-B messages. No radio, no internet. Start here.
2. **Your RTL-SDR dongle** — hear real aircraft on 1090 MHz with a small antenna, through the free program *dump1090 for Windows*.
3. **Internet** — real aircraft that volunteers' receivers hear (adsb.lol or The OpenSky Network), within their free daily limits. Pick the sky to watch in the **Watch** box at the top: your own station, or a busy airport such as Delhi, Kolkata or Mumbai. A receiver on your own network (for example a Raspberry Pi running readsb) also works.

A coloured badge under the title always tells you which one you are looking at: **PRETEND AIRCRAFT** (orange) for the practice sky, **LIVE** (green) for real aircraft.

## What you can do

- **Map** centred on your station, with rivers, towns and the airports of the North East; aircraft coloured by height, with trails.
- **Aircraft list** you can sort, with a ⓘ explanation for every column.
- **In my sky** — where to look: direction, height in the sky (in fists), and how many seconds later you will hear it.
- **Messages** — the raw 112-bit messages, decoded field by field in your language.
- **Radio** — step-by-step dongle setup with a checklist, a 20-second dongle test, gain and bias-tee; network receiver; internet settings with a daily usage counter.
- **Statistics** — messages per second, aircraft per minute, how far your antenna hears in each direction, and a logbook of the aircraft you saw (kept only on your computer).
- **Learn** — 12 short chapters with experiments (message decoder, radio horizon, height, speed, sky angle, squawk codes), 36 quiz questions and fun facts, in all three languages.
- **Alerts** when an aircraft passes close overhead.

## Safety and privacy (always on)

VimanPath is for learning about civil flying. It **only listens and shares nothing**.

- Military, government-special ("interesting"), PIA and LADD aircraft from the community aircraft database are never shown.
- Air-force call signs (for example IFC), Indian government registrations (VU-), serial-number call signs and military aircraft types are never shown.
- An Indian aircraft (address 800000–83FFFF) that the database does not know is shown only after it sends the call sign of a known airline or a civil VT- registration. Without the database, every aircraft must first send a civil call sign.
- Only positions that aircraft broadcast themselves are used. Multilateration (MLAT), radar re-broadcasts (TIS-B) and non-ICAO addresses are dropped. Military lists offered by some services are never requested.
- Hidden aircraft are not stored, logged, counted or drawn.

The filter is built on community data, so it can miss an aircraft that the database does not know yet.

## Getting started

1. Install **Python 3.12** from python.org (tick *Add python.exe to PATH*).
2. Double-click **`run.bat`**. The first start installs what the app needs (2–5 minutes, needs internet).
3. Choose your language and town, and start with the practice sky.
4. Click **Download** once to get the aircraft database (about 9 MB). It adds airline names, registrations and types, and makes the safety filter stronger.

To make a Windows program (`VimanPath.exe`) you can share, run **`build_exe.bat`** after the first start.

## Receiving real aircraft with an RTL-SDR dongle

1. An **RTL-SDR dongle**, for example the RTL-SDR Blog V3 with its dipole antenna kit.
2. **Antenna**: set the two short dipole arms to about **6.5 cm each** and mount them **vertically** (one arm up, one down), as high as you can, outside or at a window.
3. **Driver**: run [Zadig](https://zadig.akeo.ie/) once and install **WinUSB** for *Bulk-In, Interface (Interface 0)*. If you already did this for SatDump or UpagrahaPath, skip it.
4. **dump1090**: download *Dump1090 for Windows* by gvanem from [its releases page](https://github.com/gvanem/Dump1090/releases), unzip it anywhere, then press **Find dump1090** in the Radio tab.
5. Press **Test my dongle (20 seconds)**, then choose *My RTL-SDR dongle* at the top and press **Start**.

VimanPath writes its own settings file for dump1090 (your station as `homepos`, `location = false`, `aircrafts = NUL`, `silent = true`), so dump1090 never waits for its setup program, never stays silent on its network port, and never downloads its 82 MB database. It reads every message on TCP port 30002 and decodes it itself.

## Internet limits

- adsb.lol: 500 requests per day per internet address without a key (1,000 with a free key). Data under the ODbL 1.0 licence.
- The OpenSky Network: 400 credits per day without an account, 4,000 with one (OAuth2 client ID and secret). Free for non-commercial and educational use.

VimanPath asks every 30 seconds by default, pauses while the window is minimised, and waits when a service says *too many requests*. Over Assam there may be few volunteer receivers, so the internet sky can look empty: choose a busy place in the **Watch** box, such as Delhi airport. These are real aircraft, about one update behind.

## Is it legal in India?

This is not legal advice. Listening to broadcasts is passive, but India's Telecommunications Act, 2023 requires an authorisation to possess radio equipment unless an exemption applies. The Radio Equipment Possession Authorisation Rules, 2026 mainly cover businesses and list amateur station operators as exempt; they do not clearly mention hobbyists with receive-only equipment. If you are unsure, ask the WPC wing of the Department of Telecommunications in writing, or get an amateur radio licence. Never record or share the movements of military aircraft. The software itself only reads and decodes; using it with the internet sources needs no radio at all.

## What's new in 1.0.1

Friendlier for beginners:

- A **LIVE / PRETEND AIRCRAFT** badge under the title, so real and practice aircraft are never confused.
- A **Watch** box next to the source: switch the internet sky to Delhi, Kolkata, Mumbai and others in one click. The map moves at once, without a Save button.
- Internet data is now labelled **"Live from the internet: the sky over …"** (it used to say "Practice", which sounded pretend).
- When the map is empty, a short message says why (nothing running, no dump1090, listening, nothing near you on the internet) and offers one-click ways forward.
- The welcome window has three clear start buttons: practice sky, real aircraft over the internet, or your dongle.
- The Radio tab shows the source you use first and marks it "in use now"; the Save buttons in Radio and Settings stay visible.
- "Look up" and "In my sky" say "If you stood at Delhi airport…" when you watch a far-away sky.
- The aircraft list shows what each aircraft is doing next to its name, ↑/↓/level for climbing, and signal bars.
- Delhi, Kolkata, Mumbai, Chennai, Bengaluru and Hyderabad added to the list of places for your station.

## For developers

```
python main.py                 # run from source
python tests/test_core.py      # decoder, encoder, tracker, safety gate, parsers
python tests/test_sources.py   # pretend dump1090, network feed, internet service
python tests/test_ui.py        # the window: badge, place to watch, empty-map help, welcome, list
```

The decoder (`app/modes.py`) implements CRC-24, CPR (global and local), identity, airborne and surface position, velocity, status, autopilot targets and Mode S replies, following the public description of the messages. It reproduces the published example values and decodes a 172,000-message real recording with no position errors (set `VIMANPATH_TESTDATA` to a folder with `long_flight.csv` from gvanem/Dump1090's `testfiles` to run that test). `tests/fake_dump1090/dump1090` pretends to be dump1090 so the whole app can be tested without a dongle.

```
app/modes.py        message decoder and the bit-by-bit explanations
app/demo.py         the practice sky (encodes real ADS-B messages)
app/tracker.py      joins messages into aircraft, positions, trails and statistics
app/safety.py       the safety and privacy gate
app/aircraftdb.py   the downloaded aircraft database (SQLite)
app/sources.py      practice sky, dongle (dump1090), network receiver, internet
app/dump1090.py     finding dump1090, its settings file, its messages
app/widgets.py      radar map, sky view, charts
app/learn.py        lessons, ⓘ cards and quizzes; explorers.py = experiments
translations/       every screen text in as / en / hi
learn/              lessons, quizzes and facts in as / en / hi
data/               map outlines and rivers (Natural Earth, public domain)
tools/              how the map files were made
```

## Credits and licences

VimanPath is free software under the **MIT licence** (see `LICENSE`). Developed by Amit Talukdar, Dibrugarh, Assam, with AI assistance (Claude by Anthropic). Third-party software and data, and their licences, are listed in `THIRD_PARTY_LICENSES.txt`. No code from other trackers or decoders is included.

## Citation

If you use VimanPath in teaching or research, please cite it using `CITATION.cff`.
