Car Stealing Game - Trainer Overlay
===================================

Start: double-click CheatMenu.exe (asks for admin once; standalone, no Python needed).
It keeps hotkeys.json in the same folder. CheatMenu.bat still works if Python is installed.
Start the game first or after; the overlay attaches to CarStealingGame.exe on its own and
snaps to the top-left corner of the game window. When the launcher closes and hands off to
the real game process/window, the overlay re-attaches and comes back by itself.
Drag it by the header; the × closes it.

It is a borderless panel over the top-left of the game: click rows to use them, drag by the header.
  - It hides itself when you Alt+Tab away and comes back when the game is focused.
  - Clicking rows/buttons hands keyboard focus straight back to the game, so the game stays
    playable and Alt+Tab keeps working. Only the vehicle model box holds focus while you type.
  - The – button in the header collapses the panel to just the header; + expands it.
  - It dims to 58% when the mouse is away and goes solid on hover.
  - × closes it.

  PROTECTION
    God Mode            click row to toggle, shows ON/OFF        hotkey Ctrl+Shift+G
    Never Wanted        click row to toggle, shows ON/OFF        hotkey Ctrl+Shift+N
  COMBAT
    Infinite Ammo       reserve ammo never runs out (Online)     hotkey Num1
    No Reload           clip never runs dry, keeps firing        hotkey Num3
  PLAYER
    Infinite Stamina    sprint stamina stays full               hotkey Ctrl+Shift+S
    Infinite Ability/Focus  special ability meter stays full    hotkey Ctrl+Shift+F
    Faster Health Healing   health ramps quickly back to max    hotkey Ctrl+Shift+H
    Unlimited Supplements   snack / drink stock never runs out  hotkey Ctrl+Shift+U
  VEHICLE
    Spawn Vehicle       type a model name or 0x hash, then SPAWN
    Category            pick Super, Sports, Muscle, SUVs, Off-road, Motorcycles,
                        Sedans, Coupes, Compacts, Vans, Commercial, Emergency,
                        Military, Aircraft, Helicopters or Boats
    model               pick a model from that category
    Repair Vehicle      repairs the car you are in and fills body + engine health  hotkey Num7
    Clean Vehicle       sets dirt level to 0 on the car you are in   hotkey Num9
    Keys (numpad)       8 / 2 change category only (the model stays as shown until 4 / 6 or the
                        dropdown picks one), 4 / 6 change model, 5 spawns the shown model
                        (click the key cells on the Keys or row cells to rebind; also works with NumLock off)
  WORLD
    Weather             pick preset, SET
    Natural Weather     clears weather override
  HOTKEYS
    Menu show / hide    Home (built-in default; the key shown next to "menu key" in the header)
    Defaults: Ctrl+Shift+letter for protection and player (G/N/S/F/H/U), Home for the
    menu; combat and vehicle controls use the numpad cluster (1/3 ammo/noreload,
    7/9 repair/clean, 8/2 category, 4/6 model, 5 spawn).
    Hotkeys only fire while the game window is focused. When the panel is hidden (menu key),
    active cheats keep running and every hotkey still works except Spawn Vehicle (Num5),
    which is muted while hidden by default. The "Spawn When Hidden" row in the VEHICLE
    section switches that ON/OFF (default OFF = no spawning while hidden); the menu key
    always shows/hides the panel.

    Rebind: click any key cell (in a row or the header), then press the new key or combo.
      Esc cancels capture. Backspace clears a row hotkey (the menu key cannot be cleared).
      A combo already used by another action is rejected. Changes save immediately to
      hotkeys.json next to cheatmenu.pyw; you can also edit that file by hand
      (e.g. "Ctrl+Shift+G", "F8", "Insert"; "" clears a row hotkey).

How it works:
  Every built-in cheat is a state variable in the game's .data section. In GTA Online
  the game's own command handlers refuse to write those variables; this overlay writes
  them directly from outside the process with WriteProcessMemory. Nothing is injected
  and no code or constant data is changed, so the anticheat's code hash baseline is
  untouched (see RESEARCH_ONLINE.md for the anticheat details).

Notes:
  - Only one overlay runs at a time: launching CheatMenu.exe again while it is already running
    shows a prompt. "Force close & start new" closes the running overlay and starts this one;
    "Cancel" (or Esc) keeps the running overlay and closes the new launch.
  - Vehicle Model takes a GTA V model name (adder, zentorno, police2 ...) or a 0x hash.
  - Category filters the model list; typing or pasting a model name/hash still works directly.
  - Infinite Ammo / No Reload flip the two ammo bits in the player ped's CPedInventory flags,
    the same bits the engine's SET_PED_INFINITE_AMMO / SET_PED_INFINITE_AMMO_CLIP set. The
    menu re-asserts them while ON, so a respawn or ped swap does not clear them.
  - Infinite Stamina keeps the ped's stamina object (CPed+0x10E8) current stamina (+0xF44)
    pinned to its max (+0xF48). Infinite Ability/Focus keeps each special ability object's
    charge on CPed+0x13D0/+0x13D8 at max (normalised when mode 2 uses +0x70). Ability
    objects only exist when the character has a special ability (Story mode); an Online
    freemode character has none, so the row is a safe no-op there.
  - Faster Health Healing raises the ped's health (CPed+0x2A0) by 8% of its max every tick
    (about 23 HP at 292 max) up to the max (CPed+0x2C0), and mirrors the new value into every
    node of the ped's health list (CPed+0x2B0, circular). It does nothing while health is 0
    (downed/dead) and works with God Mode on or off.
  - Unlimited Supplements keeps the character's snack stats (MP0/MP1 NO_BOUGHT_YUM_SNACKS,
    NO_BOUGHT_HEALTH_SNACKS, NO_BOUGHT_EPIC_SNACKS) at 99 or more, so P's & Q's, EgoChaser,
    Meteorite, eCola, Sprunk, Pisswasser and the rest of the snack menu never run out. The
    stats are found through the stat registry (RVA 0x594A5F8) and written in the game's
    encoded int form (value ^ low32(object + 0x10)); eating a snack drops the stock and the
    menu refills it within a tick. The object pointers refresh every 2 s and after any game
    restart.
  - Repair Vehicle runs the game's repair action, then fills body health (CVehicle+0x860) to
    its body max (+0x864) and engine health (+0x928) to the vehicle max (+0x2C0), because the
    game repair only brings body health to 1000 of 2000.
  - Addresses are for the CarStealingGame.exe update of 2026-12-31 (86,635,008 bytes);
    a game update can move them.
  - Overhead: the menu re-scans the process list once a second (not every tick), so it
    uses roughly 1% of one CPU core (<0.1% total) and does not measurably change game FPS.
