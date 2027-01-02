GTA Online in Car Stealing Game v2.0 — research notes
========================================================
Sources: CarStealingGame.exe v2.0 strings + disassembly, launcher JS, old live session log
(CarStealingGame-20261229-135332.log, 41 min in Online).

1. Architecture
---------------
- Launcher (WebView2) + engine (CarStealingGame.exe). Online is launcher mode 4; the launcher
  starts the engine with the online switches and the engine talks to the Online services.
- Services: online.nigga.fish (HTTPS) + relay 13.143.254.43:61457; account.nigga.fish for
  sign-in and the server list. Official server: Car Stealing Online. Other listed servers
  (community / LAN, FiveM-API / RAGE:MP-API flavors) can host GTA Online in their play scope.
- Session flow seen in the log: signed in (account ticket valid 20 days) -> Online on (gamer) ->
  gates passed (Social Club stand-in, network access, network features, freemode lobby) ->
  tunables from server -> character stats synced ("safe to go online") -> freemode session
  via matchmaking -> periodic cloud saves -> leaving does save-before-leave.
- Not-synced stats block entry: "not safe to go online yet: Cloud Load Pending/Failed, Load
  in progress, Profile Stats not Synchronized, Not all stats are synched, Synchronized Failed".
- Host migration ("host change") and relay logic are in the engine; shop purchases and money
  records go through the server ("Online: shop purchases go through the server",
  "Online: money records not taken by the server (HTTP %lu)").

2. What Online blocks locally
-----------------------------
- Built-in cheat handlers check PG_ONLINE and refuse with
  "Cheats: %s refused in GTA Online.":
    * 0x60d0 action queue   -> "a cheat"
    * 0x6250 switch         -> "a cheat switch" (god / never wanted)
    * 0x63E0 vehicle spawn  -> "spawning a vehicle"
    * 0x6530 money          -> "setting money"
  The refusal is only in those command handlers; the state globals and the tick consumers
  (god/never at 0xE5ED, spawn at 0xD466, actions at 0xDE05) are the same code in both modes.
- Launcher hides its Cheats panel in Online (EngineHostNative pg_cheats_blocked).
- Mods: "Mods: off in GTA Online"; "Online: refused, player mods are loaded in this run.
  GTA Online needs a start without mods."
- PG_ENGINE_ARGS is ignored in GTA Online (no lab grant).

3. Anticheat (in-process, active only in Online)
------------------------------------------------
- On start: "Anticheat: on (reports to the Online server; module loads watched)."
  Baseline over code + constant data: 75 MB in 81 blocks (.text .rdata .pdata .reloc),
  252125 relocations, image d0bbd5919f4b47124c4c44205044422e-1; 78 ms.
- Checks / finding names found in the code:
    * block changed        — code/constant block hash differs from baseline (.data/.tls NOT in baseline)
    * thread-outside-modules — thread whose start address is outside known modules
    * "not reached"        — internal check sentinel
    * debugger             — IsDebuggerPresent / CheckRemoteDebuggerPresent / PEB BeingDebugged
    * module loads         — signed modules and overlay modules are logged as allowed
    * external writers     — handle check; allowed writers logged ("%s can write this process's
      memory (allowed)"). On this machine: "the system handle list hides kernel addresses here;
      handle check off." (check disabled by Windows handle-pointer hiding)
- Server game check: "Anticheat: game check renewal: HTTP 200 {"ok":true}" every ~5 min
  (8 in the 41-min session), answer to a server challenge ("challenge", "AnticheatAnswer").
  Failures: "Anticheat: no game check challenge (HTTP %lu)". Launcher has its own game check.
- Evidence: findings are sent to the Online server: "Anticheat: reported %zu finding(s) to the
  Online server: %s." JSON evidence fields: target, events, reasons, reason, detail, game,
  platform/build, dropped, shot; endpoint /cso/ac/evidence.
- Screenshots: server may ask ("Anticheat: the Online server asked for a screenshot (request %s)")
  or not ("Anticheat: no screenshot: %s").
- CPU log line every 60 s ("Anticheat: %.0f ms of CPU in %.0f s").
- Live log: 41 min Online, 8 renewals HTTP 200, 16 CPU lines, zero "reported ... finding(s)".

4. What this means for the external menu
----------------------------------------
- Our writes land only in .data globals (cheat block 0x4bdf950..0x4bdf9a8, god/never 0x4c469c8/c9,
  0x4c469d0, ability mode 0x5093d3c, holder 0x53ecb08) and heap stat objects (Online wallet) —
  not baseline-hashed; no code patch, no DLL, no thread in the game, no window inside the game
  process.
- So block-hash, thread, module-load and debugger checks have nothing to see. The writer handle
  check is off here, and even if on it only sees handles, not earlier writes.
- Mods are refused at start, PG_ENGINE_ARGS is ignored, and screenshots the server asks for are
  taken by the game (our window is a separate process, not part of the game frame).
- The state vars we write are consumed by the same tick code in Online; that is why the menu
  works where the game's own commands say no.
- Hotkeys are polled with GetAsyncKeyState inside the overlay process and only act while the
  game window is foreground — no keyboard hooks, no RegisterHotKey, nothing inside the game.

5. Online money (wallet stat write)
-----------------------------------
- Character stats live in a registry at RVA 0x5842EC8: header +0x08 = entries array ptr,
  +0x10 = u16 count (40263). Each entry is 16 bytes: {u32 joaat hash, pad, u64 stat object}.
- Wallet stat hashes (from the cash table at 0x5844DD0): MP0_WALLET_BALANCE 0x6ABBF55C,
  MP1_WALLET_BALANCE 0x98AA386C, BANK_BALANCE 0x901909F3.
- Each stat object is an obfuscated i64: +0x10..+0x1C value bits, +0x20 seed/check,
  +0x24 u32 mask. Decode: v = (d[0x10]&M | d[0x18]&~M) | ((d[0x14]&M | d[0x1C]&~M) << 32).
  The game re-keys seed/mask on every getter read (setter 0x220C6E0, getter 0x220C870).
- Write: read object, encode the new value with the current mask, write the 16 value bytes at
  +0x10..+0x1F, re-read and confirm it decodes to the new value; retry if the game re-keyed
  mid-write. Do not touch +0x20/+0x24 or the global RNG seed.
- Tested live: MP0 wallet 95379 -> 595379. Periodic cloud save ran at 19:23:28 and 19:26:32
  with the modified value, value held in memory, no "money records not taken" line, no
  anticheat findings, renewals HTTP 200. Restored to 95379 afterwards. The stale total stat
  (hash 0xCDD4522E) did not block the save.
- Story mode still uses the game's pending-money global 0x49B2088 (only consumed for
  Michael/Franklin/Trevor).

6. Stamina, special ability and vehicle health (heap writes)
-----------------------------------------------------------
- Local CPed = [0x5323C08] -> +8.
- Stamina: CPed+0x10E8 -> stamina object; float current at +0xF44, float max at +0xF48.
  RESET_PLAYER_STAMINA copies max to current; RESTORE_PLAYER_STAMINA adds pct*max clamped;
  GET_PLAYER_SPRINT_STAMINA_REMAINING returns max-current. Infinite Stamina writes current=max.
- Special ability: CPed+0x13D0 (slot 0) and +0x13D8 (slot 1) -> CSpecialAbility*; null while
  in a vehicle (rebuilt by 0x142AF80 when on foot). Floats +0x30 target charge, +0x34 current
  charge, +0x3C max charge; normalized getter 0x106FCD0 = +0x34/+0x3C (or +0x70 when global
  i32 0x4FCAE2C == 2). FILL_METER core 0x106FA50 sets +0x30=max. Infinite Ability/Focus pins
  +0x30 and +0x34 to +0x3C each tick (and +0x70=1.0 in mode 2).
- Vehicle: CPed+0x15D8 -> CVehicle*. Body health float +0x860, body max +0x864, engine health
  float +0x928, base/max health +0x2C0. Game repair action (SET_VEHICLE_ENGINE_HEALTH(1000) +
  SET_VEHICLE_FIXED) leaves body health at 1000/2000; after the action completes the menu
  writes body=+0x864 and engine=+0x2C0. Live-tested: 1000/2000 -> 2000/2000 held for 2 s.

7. 2026-12-30 game update (new exe, 86,433,792 bytes) — re-derived addresses
------------------------------------------------------------------------------
- Cheat block moved from 0x4bbd8xx to 0x4bdf950: lock +0x00, action state +0x08 (ACT_PENDING
  0x4bdf958), action id +0x0c (0x4bdf95c), value +0x10 (0x4bdf960), ts +0x18 (0x4bdf968),
  cheat mirrors +0x20/+0x21 (0x4bdf970 god / 0x4bdf971 never), override mask +0x24 (0x4bdf974,
  bit0 god, bit1 never); spawn lock 0x4bdf978, state 0x4bdf990, model 0x4bdf994, flag 0x4bdf998,
  ts 0x4bdf9a0.
- Cheat tick (0xE5ED) consumes the mask: bit0 -> apply(0, [0x4bdf970]) sets SET_PLAYER_INVINCIBLE
  and writes god switch 0x4c469c9; bit1 -> apply(1, [0x4bdf971]) saves max wanted to 0x4c469d0,
  SET_MAX_WANTED_LEVEL(0)+CLEAR_PLAYER_WANTED_LEVEL and writes never switch 0x4c469c8 (restores
  the saved max wanted when switched off). The overlay writes the mirror then ORs the mask bit.
- PLAYER_HOLDER 0x53ecb08 (PLAYER_PED_ID native handler 0x1831dc0 reads [holder+8]);
  ABILITY_MODE 0x5093d3c (normalized getter 0x1072ee0: mode==2 -> +0x70 else +0x34/+0x3c).
- CPed/CPedInventory/stamina/ability/vehicle heap offsets unchanged; live-probed stamina 100/100
  at +0xf44/+0xf48, inventory flags at +0x78, action queue 1->2. Live-toggled god 0->1->0,
  never 0->1->0 (saved max wanted 5).

8. 2026-12-31 game update (new exe, 86,635,008 bytes, SHA-256 d9111db2...e2c88a) — re-derived
----------------------------------------------------------------------------------------------
- Cheat block moved to 0x4c121a0 (same layout): lock +0x00, action state 0x4c121a8, action id
  0x4c121ac, value 0x4c121b0, ts 0x4c121b8, mirrors 0x4c121c0 god / 0x4c121c1 never, mask
  0x4c121c4; spawn lock 0x4c121c8, state 0x4c121e0, model 0x4c121e4, flag 0x4c121e8, ts 0x4c121f0.
- Switch order swapped vs the previous build: GOD 0x4c82e19 (apply ecx=0 path, SET_PLAYER_INVINCIBLE),
  NEVER 0x4c82e18 (apply ecx=1 path, GET/SET_MAX_WANTED_LEVEL + CLEAR_PLAYER_WANTED_LEVEL), saved
  max wanted 0x4c82e20. Apply function 0x3a7c0; cheat tick/log around 0xefe0-0xf5c0.
- PLAYER_HOLDER 0x542ad08 (PLAYER_PED_ID handler reads [holder+8]; also read at 0x333655);
  ABILITY_MODE 0x50d1f3c (normalized getter 0x1095799: mode==2 -> +0x70 else +0x34/+0x3c).
- CPed/CPedInventory/stamina/ability/vehicle heap offsets unchanged. Live-verified: god 0->1->0,
  never 0->1->0 (saved max wanted 5), weather action queue 1->2, spawn via Num5 (vehicle ptr
  set), repair 400/300 -> 1000/1000 body/engine, clean done, ammo/noreload flags 1/2, stamina
  10 -> 100 pinned while ON.

9. 2027-01-02: int stats and health (Fast Heal, Unlimited Supplements)
------------------------------------------------------------------------
- Stat registry moved: old header RVA 0x5842EC8 is zero in the current build. New header RVA
  0x594A5F8, same layout: +0x08 qword entries ptr, +0x10 u16 count (40263). Entries sorted
  ascending by u32 hash, 16 bytes each {u32 joaat hash, u32 pad, u64 stat object}. Snack stats
  are character stats registered once per character prefix (MP0_/MP1_):
    MP0_YUM 0xbc03b022, MP0_HEALTH 0xb1cd3636, MP0_EPIC 0x7d0f7413
    MP1_YUM 0x808a6262, MP1_HEALTH 0x4a91252c, MP1_EPIC 0x9d616537
  (hashes match the MP0/MP1 values in mpstatscharactermappingdata.xml items 1276-1278).
- Snack stats are 0x20-byte int objects (vtable RVA 0x40AB3A8) and are NOT wallet-obfuscated.
  Getter 0x2234d90 / setter 0x2228750: when flag byte RVA 0x594C298 == 0 the u32 at object
  +0x10 stores value ^ low32(object + 0x10); if the flag is nonzero the value is plain.
  No per-read re-keying: the key is the object address itself, so decode/encode is one XOR.
  Verified live in Online: eating P's & Q's dropped YUM 27 -> 26 -> 25 ... (stored 0x9839834B ->
  0x9839834A -> ...), EgoChaser HEALTH 15 -> 14 (stored 0x983983BF -> 0xBE), EPIC 5 -> 4, and
  the decoded values matched the on-screen SNACKS counts. +0x08/other bytes are stale string
  pool residue, not value data.
- Fast heal: CPed +0x2A0 float current health, +0x2C0 float max health (292 in Online), +0x2B0
  qword head of a circular doubly-linked health-mirror list (node: f32 value +0, prev +8, next
  +0x10; tail next and head prev point at ped +0x2A0, which acts as sentinel; 27 nodes seen).
  Writing +0x2A0 makes the game copy the new value into all nodes within one game tick
  (100 -> 27 nodes 100.000 within 0.4 s); writing a single node is overwritten from +0x2A0.
  The overlay ramps +0x2A0 toward max (+8% of max per 60 ms tick, ~25 HP) and mirrors the
  same value into every list node. Health regenerates naturally at ~4.2 HP/s when damaged,
  which is why the ramp is a real speed-up; God Mode stays independent of the heal loop.
