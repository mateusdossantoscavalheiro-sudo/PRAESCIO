<div align="center">

<img src="praescio/assets/icon.ico" alt="PRAESCIO Logo" width="140" />

# PRAESCIO

*From Latin **praescio** — "to know beforehand."*

**A 2D Top-Down Survival Horror where the monster doesn't cheat — it learns.**

[![Version](https://img.shields.io/badge/version-1.6.0-2ea44f?style=for-the-badge)](https://github.com/mateusdossantoscavalheiro-sudo/PRAESCIO/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Pygame-CE](https://img.shields.io/badge/Pygame--CE-2.5%2B-1e293b?style=for-the-badge)](https://pyga.me/)
[![Languages](https://img.shields.io/badge/Languages-EN%20%7C%20PT--BR%20%7C%20ES%20%7C%20DE-6366f1?style=for-the-badge)](#-surviving-the-shift)
[![License: MIT](https://img.shields.io/badge/License-MIT-f59e0b?style=for-the-badge)](LICENSE)

<br />

[![Download Latest Release](https://img.shields.io/badge/⬇_DOWNLOAD_FOR_WINDOWS-PRAESCIO.exe-dc2626?style=for-the-badge&logo=windows&logoColor=white)](https://github.com/mateusdossantoscavalheiro-sudo/PRAESCIO/releases/latest)
[![Download for Linux](https://img.shields.io/badge/⬇_DOWNLOAD_FOR_LINUX-PRAESCIO--linux-f59e0b?style=for-the-badge&logo=linux&logoColor=white)](https://github.com/mateusdossantoscavalheiro-sudo/PRAESCIO/releases/latest)

<br />

[What is PRAESCIO?](#-what-is-praescio) •
[Why It's Different](#-why-its-different) •
[How the Dual-AI Learns](#-how-the-dual-ai-learns) •
[Surviving the Shift](#-surviving-the-shift) •
[Play / Build](#-download--play)

</div>

---

## 🔦 What is PRAESCIO?

You are locked inside a pitch-black industrial facility for the night shift: **`00:00 AM` to `06:00 AM`**.

Keep the generator alive, finish your facility tasks, survive toxic gas leaks, and outsmart a predator powered by a **live Dual-AI Neural Network**.

> **Zero GPS cheating.**  
> The Entity never reads your `(x, y)` position. Every hunt begins only from what it genuinely **sees** (grid raycast vision and your flashlight beam) or **hears** (sound waves muffled by walls).  
> Every habit you form — sprinting, camping the generator, relying on vents or cameras — becomes a weapon it learns to turn against you.

---

## ⚡ Why It's Different

| Feature | What It Means in Gameplay |
| :--- | :--- |
| 🧠 **Live Dual-AI Machine Learning** | A **Volatile AI** (`8 → 6 → 6` MLP neural network) adapts to your playstyle in real time during each run, while a **Global AI** consolidates persistent meta-memory via Transfer Learning across generations. |
| 👁️ **100% Honest Senses** | Raycast line-of-sight, flashlight cone detection, and physical acoustic propagation with wall muffling. Break sight, stay quiet, and you can truly lose it. |
| 🎭 **Psychological Warfare** | When the Entity learns you flee from noise, it can deploy **Sound Lures** — faking a sound on one side of a corridor to herd you straight into an ambush, cut through vents, force padlocked doors, or sabotage your favorite cameras. |
| 🏗️ **Zero-Broken-Map Procedural Layouts** | Every night generates a new facility from **4 architectural topologies** (`Double Grid`, `Perimeter Ring`, `Asymmetric Wing`, `H-Bunker`) with random mirroring and mandatory **BFS reachability validation**. |
| 🚪 **1st-Person Locker Stealth** | Hiding isn't a free pause button. Control your rising heartbeat with rhythm timing — and if the Entity peers through the slats, physically dodge its line of sight in a first-person stealth minigame. |
| 🎧 **48 Spatial Stereo SFX** | Directional, distance-attenuated audio lets you read the facility with your ears before your flashlight ever touches the threat. |

---

## 🧠 How the Dual-AI Learns

```mermaid
flowchart LR
    A["👁️ Honest Senses<br/>Raycast Sight · Flashlight · Muffled Sound"] --> B["⚡ Volatile AI<br/>Online 8→6→6 MLP<br/>Policy Gradient Backprop"]
    B --> C{"🎯 Tactical Decision<br/>Hunt · Track · Guard G1<br/>Cut Route · Set Trap · Patrol"}
    C -->|Reward / Penalty| B
    C -->|Player Captured| D["🧬 Global AI<br/>EMA Transfer Learning<br/>Persistent Cross-Run Memory"]
    D -.->|Accelerated Priors<br/>Next Generation| B
```

<details>
<summary><b>🔬 Click to expand: Inside the 8 → 6 → 6 Neural Network & Behavioral Profiling</b></summary>

<br />

The Entity's brain is built from scratch in pure Python (zero heavy ML dependencies) across two cooperating layers:

1. **Volatile AI (`praescio/brain/local_agent.py`)**
   - **8 Sensory & Habit Inputs:** `SIGHT`, `SOUND`, `TRAIL`, `OUTAGE`, `HAB_LGT` (flashlight/sprint reliance), `HAB_G1` (generator camping), `HAB_VNT` (vent/CCTV reliance), and `SEARCH` pressure.
   - **6 Tactical Actions:** `HUNT SIGHT`, `TRACK SOUND`, `GUARD GENERATOR`, `CUT ROUTE` (uses vents as shortcuts), `SET TRAP` (Sound Lure ambush or camera/vent sabotage), and `SEARCH MAP`.
   - Updates its weights online via **Policy Gradient reinforcement** based on whether its decisions lead to new clues, visual contact, or wasted time.

2. **Global AI (`praescio/brain/global_agent.py`)**
   - When the Entity catches you, the Volatile AI's successful patterns are consolidated into `global_memory.json` using **Exponential Moving Average (EMA) Transfer Learning**.
   - Future runs start with an Entity that already suspects your favorite tactics — forcing you to keep evolving.

3. **Live Behavioral Profiler (`praescio/brain/telemetry.py`)**
   - Tracks your playstyle silently during the shift (e.g., noisy sprinter, generator camper, vent runner, camera watcher) to feed honest habit priors without ever revealing your coordinates.

</details>

---

## 🕒 Surviving the Shift

Every night lasts **7 minutes and 30 seconds** (`00:00 AM` → `06:00 AM`). To make it to dawn, you'll balance **5 rotating facility tasks** against escalating threats:

- **Facility Tasks:** Repair Electrical Panels, Collect Confidential Folders, Clean Oil Spills with the Squeegee, Turn Valves in Sequence, and Incinerate Trash Bags.
- **Power & Blackouts:** Keep the **Generator (G1)** running through timed skill-check QTEs — when power fails, darkness closes in and the Entity grows bolder.
- **Toxic Gas Leaks:** Starting at `02:00 AM` (and via rare sabotage on later nights), gas floods the facility. Manage your **Gas Mask** filter and restore ventilation before suffocation sets in.
- **Tactical Toolkit:** Combine the **Flashlight**, **Tactical Radar**, **CCTV Tablet & Security Terminal**, **Ventilation Ducts**, **Padlocks**, **Repair Kits**, and **Fuses** to stay one step ahead.

<details>
<summary><b>🎮 Click to expand: Default Controls (All Remappable In-Game)</b></summary>

<br />

| Action | Default Key |
| :--- | :---: |
| Move | `W` `A` `S` `D` |
| Sprint *(loud — drains stamina)* | `Left Shift` |
| Interact / Pick Up / Use | `E` |
| Toggle Flashlight | `F` |
| Equip / Remove Gas Mask | `G` |
| Open CCTV Tablet | `C` |
| Drop Held Item | `Q` |
| Minigame Action / Heartbeat | `Space` |
| Select Inventory Slot | `1` – `5` / Mouse Wheel |
| Pause Menu | `Esc` |

*Every control can be freely rebound in **Settings → Controls**.*

</details>

<details>
<summary><b>🌍 Multi-Language & Player-Friendly</b></summary>

<br />

- **3 Built-in Languages:** Switch anytime between **English**, **Português (BR)**, and **Español** — every menu, HUD prompt, minigame, interactive flowchart, and Devlog entry updates instantly.
- **Automatic Update Alerts:** The main menu quietly checks GitHub Releases in the background and notifies you whenever a newer version is available.
- **Safe, Isolated Saves:** Your night progress, settings, and Global AI memory are stored cleanly outside the game folder:
  - **Windows:** `%LOCALAPPDATA%\PRAESCIO`
  - **Linux / macOS:** `~/.local/share/PRAESCIO`
  - Updating `PRAESCIO.exe` never wipes your progress or your Entity's learned memory.
- **Built-in Encyclopedia & Devlog:** Explore interactive architecture flowcharts in **About** and trace the project's full **12-milestone evolution** right from the main menu.

</details>

---

## 🚀 Download & Play

### Option 1 — Play Instantly on Windows (Recommended)

No Python installation required:

1. Go to the [**Latest Release**](https://github.com/mateusdossantoscavalheiro-sudo/PRAESCIO/releases/latest).
2. Download **`PRAESCIO.exe`**.
3. Double-click to play — headphones strongly recommended. 🎧

---

### Option 2 — Run from Source (Windows / Linux / macOS)

Requires **Python 3.10+** and **`pygame-ce`**:

```bash
# 1. Clone the repository
git clone https://github.com/mateusdossantoscavalheiro-sudo/PRAESCIO.git
cd PRAESCIO

# 2. Install pygame-ce
pip install pygame-ce

# 3. Launch the game
python praescio/main.py
```

<details>
<summary><b>🐧 Click to expand: Download & Run on Linux</b></summary>

<br />

1. Download **`PRAESCIO-linux`** from the [latest GitHub Release](https://github.com/mateusdossantoscavalheiro-sudo/PRAESCIO/releases/latest).
2. Open a terminal in the folder where you downloaded it and run:

```bash
chmod +x PRAESCIO-linux
./PRAESCIO-linux
```

*(Automated Linux builds are produced on every `v*` release tag via GitHub Actions in `.github/workflows/release-linux.yml`.)*

</details>

<details>
<summary><b>📦 Click to expand: Build the Standalone Windows .exe Yourself</b></summary>

<br />

Make sure `pyinstaller` and `pygame-ce` are installed, then run the bundled build script from the repository root:

```bat
build_exe.bat
```

The standalone executable will be generated at `dist\PRAESCIO.exe` with all sprites, sounds, and custom icons embedded.

</details>

<details>
<summary><b>📂 Click to expand: Project Architecture</b></summary>

<br />

```text
PRAESCIO/
├── praescio/
│   ├── main.py                # Core game loop, input, rendering & shift orchestration
│   ├── config.py              # Constants, balance tuning & resource/save path resolvers
│   ├── brain/
│   │   ├── local_agent.py     # Volatile AI: online 8→6→6 MLP + Policy Gradient learning
│   │   ├── global_agent.py    # Global AI: persistent EMA Transfer Learning across runs
│   │   └── telemetry.py       # Silent behavioral profiling & route heatmaps
│   ├── entities/
│   │   ├── player.py          # Movement, stamina, inventory, flashlight & noise emission
│   │   └── enemy.py           # The Entity: honest senses, pathfinding & tactical behaviors
│   ├── world/
│   │   ├── map.py             # Procedural 4-topology generator + BFS validation
│   │   ├── interactables.py   # Generator, doors, padlocks, lockers, vents & CCTV
│   │   ├── minigames.py       # Generator QTE, door forcing, heartbeat & 1st-person locker stealth
│   │   ├── night_manager.py   # Escalating nights & rotating facility task objectives
│   │   ├── lighting.py        # Dynamic darkness, room masking & flashlight cone
│   │   ├── sound_system.py    # 48 spatial stereo SFX, ambience & distance attenuation
│   │   ├── sprites.py         # Pixel-art sprite & keycap prompt loader
│   │   ├── ui.py              # HUD, radar, CCTV overlay & popups
│   │   ├── menu.py            # Main menu, settings, interactive About & 12-stage Devlog
│   │   ├── i18n.py            # Full EN / PT-BR / ES / DE localization engine
│   │   ├── save_manager.py    # Persistent run saves, settings & remappable keybinds
│   │   ├── clock.py           # 00:00 AM – 06:00 AM shift clock
│   │   └── updater.py         # Non-blocking GitHub Releases update checker
│   └── assets/                # Pixel-art sprites, keycap icons, 48 SFX & window/exe icons
├── .github/workflows/
│   └── release-linux.yml      # GitHub Actions automated Linux build
├── build_exe.bat              # PyInstaller Windows build script
└── LICENSE                    # MIT License
```

</details>

---

## 📄 License & Credits

Created by **[Mateus dos Santos Cavalheiro](https://github.com/mateusdossantoscavalheiro-sudo)** and released under the **[MIT License](LICENSE)**.

<div align="center">

<br />

*If the lights flicker and you hear footsteps on the other side of the corridor...*  
**Are you sure it didn't want you to hear them?**

⭐ **Star the repository** if you enjoyed surviving (or feeding) the Entity!

</div>
