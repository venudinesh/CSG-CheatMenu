# External trainer menu for Car Stealing Game (Windows x64, Python 3.12, tkinter + ctypes).
# Writes the game's own .data cheat-state globals from outside the process:
# no injection, no code patching, no .text/.rdata writes.
import ctypes
import ctypes.wintypes as wt
import json
import os
import struct
import sys
import time
import tkinter as tk

PROC_NAME = "CarStealingGame.exe"

# RVAs from CarStealingGame.exe update 2026-12-30 (second build, 86,635,008 bytes; image base 0x140000000)
GOD = 0x4C82E19          # u8  god switch (apply ecx=0 path)
NEVER = 0x4C82E18        # u8  never-wanted switch (apply ecx=1 path)
MASK = 0x4C121C4         # u32 override bits: 1 = god, 2 = never
GOD_FLAG = 0x4C121C0     # u8  pending god value the cheat tick applies
NEVER_FLAG = 0x4C121C1   # u8  pending never-wanted value the cheat tick applies
ACT_PENDING = 0x4C121A8  # i32 action queue state (1 = queued, 2 = done, 3 = failed, 4 = timeout)
ACT_ACTION = 0x4C121AC   # i32 0 repair, 1 clean, 3 weather, 4 natural
ACT_VALUE = 0x4C121B0    # i32 hour (0-23) or weather index (0-6)
ACT_TS = 0x4C121B8       # f64 QPC seconds
SPAWN_STATE = 0x4C121E0  # i32 1 = queued
SPAWN_MODEL = 0x4C121E4  # u32 model hash (joaat)
SPAWN_FLAG = 0x4C121E8   # u8  spawn flag (1)
SPAWN_TS = 0x4C121F0     # f64 QPC seconds
PLAYER_HOLDER = 0x542AD08  # qword -> holder; [holder+8] = local CPed* (what PLAYER_PED_ID reads)
PED_INVENTORY = 0x10F0     # CPed* + this -> CPedInventory*
INV_FLAGS = 0x78           # CPedInventory byte: bit0 infinite ammo, bit1 infinite clip (no reload)
PED_STAMINA = 0x10E8       # CPed* + this -> stamina object*
STAMINA_CUR = 0xF44        # float current stamina (0..max)
STAMINA_MAX = 0xF48        # float max stamina
PED_ABILITY = 0x13D0       # CPed* + this -> special ability* slot 0 (slot 1 at +8); absent in vehicle
ABILITY_TARGET = 0x30      # float target charge
ABILITY_CHARGE = 0x34      # float current charge (normalized = charge / max)
ABILITY_MAX = 0x3C         # float max charge
ABILITY_CHARGE_MP = 0x70   # normalized charge when mode global 0x50D1F3C == 2
ABILITY_MODE = 0x50D1F3C   # i32 ability charge mode
PED_VEHICLE = 0x15D8       # CPed* + this -> CVehicle* while in a vehicle
VEH_BODY = 0x860           # float body health
VEH_BODY_MAX = 0x864       # float body health max
VEH_ENGINE = 0x928         # float engine health
VEH_HEALTH_MAX = 0x2C0     # float vehicle base/max health (also engine max)
PED_HEALTH = 0x2A0         # CPed* + this -> float current health
PED_HEALTH_MAX = 0x2C0     # CPed* + this -> float max health
PED_HEALTH_LIST = 0x2B0    # CPed* + this -> qword health-mirror list (node: f32 value +0, prev +8, next +0x10; circular, ped+PED_HEALTH is the sentinel prev)
STAT_REGISTRY = 0x594A5F8  # stats header: +0x08 qword entries ptr, +0x10 u16 count (entries sorted by u32 hash, 16 bytes each: u32 hash, pad, u64 stat object)
STAT_XOR_FLAG = 0x594C298  # u8: 0 -> int stat value is stored as value ^ low32(object + 0x10)
STAT_VALUE = 0x10          # int stat object value field (u32)
SUPPLEMENT_TARGET = 99     # snacks/sodas/food stock kept at least this high
SUPPLEMENT_HASHES = (0xbc03b022, 0xb1cd3636, 0x7d0f7413,   # MP0 NO_BOUGHT_YUM / HEALTH / EPIC_SNACKS
                     0x808a6262, 0x4a91252c, 0x9d616537)   # MP1 NO_BOUGHT_YUM / HEALTH / EPIC_SNACKS
APP_DIR = os.path.dirname(os.path.abspath(sys.executable if getattr(sys, "frozen", False) else __file__))
HOTKEY_FILE = os.path.join(APP_DIR, "hotkeys.json")
ICON_FILE = os.path.join(getattr(sys, "_MEIPASS", APP_DIR), "CheatMenu.ico")
# (mods, vk): mods 1 = Ctrl, 2 = Shift, 4 = Alt. Ctrl+Shift combos stay clear of game bindings.
DEFAULT_HOTKEYS = {
    "menu": (0, 0x24),          # Home
    "god": (3, 0x47),           # Ctrl+Shift+G
    "never": (3, 0x4E),         # Ctrl+Shift+N
    "ammo": (0, 0x61),          # Num1
    "noreload": (0, 0x63),      # Num3
    "stamina": (3, 0x53),       # Ctrl+Shift+S
    "ability": (3, 0x46),       # Ctrl+Shift+F
    "fastheal": (3, 0x48),      # Ctrl+Shift+H
    "supplements": (3, 0x55),   # Ctrl+Shift+U
    "repair": (0, 0x67),        # Num7
    "clean": (0, 0x69),         # Num9
    "vcat_up": (0, 0x68),       # Num8
    "vcat_down": (0, 0x62),     # Num2
    "vmodel_prev": (0, 0x64),   # Num4
    "vmodel_next": (0, 0x66),   # Num6
    "vspawn": (0, 0x65),        # Num5
}
HOTKEY_NAMES = {"menu": "menu", "god": "God Mode", "never": "Never Wanted", "ammo": "Infinite Ammo",
                "noreload": "No Reload", "stamina": "Infinite Stamina", "ability": "Infinite Ability/Focus",
                "fastheal": "Faster Health Healing", "supplements": "Unlimited Supplements",
                "repair": "Repair Vehicle", "clean": "Clean Vehicle",
                "vcat_up": "Category up", "vcat_down": "Category down", "vmodel_prev": "Model prev",
                "vmodel_next": "Model next", "vspawn": "Spawn Vehicle"}
VEHICLE_KEYS = ("vcat_up", "vcat_down", "vmodel_prev", "vmodel_next", "vspawn")

ACTIONS = {"repair": 0, "clean": 1, "weather": 3, "natural": 4}
WEATHERS = ["Clear", "Extra sunny", "Cloudy", "Overcast", "Rain", "Thunder", "Fog"]
VEHICLE_CATS = {
    "Super": ["adder", "zentorno", "t20", "osiris", "entityxf", "turismor", "xa21", "nero",
              "vagner", "italigtb", "italigtb2", "penetrator", "cyclone", "autarch", "tyrus",
              "entity2", "fura", "krieger", "zorrusso", "emerus", "s80", "deveste", "taipan",
              "torero", "cheetah", "bullet", "voltic", "reaper", "prototipo"],
    "Sports": ["banshee", "comet2", "elegy2", "furoregt", "jester", "jester2", "khamelion",
               "kuruma", "massacro", "massacro2", "ninef", "ninef2", "rapidgt", "rapidgt2",
               "surano", "bestiagts", "seven70", "omnis", "tropos", "ruston", "specter",
               "specter2", "pariah", "raiden", "revolter", "carbonizzare", "coquette",
               "drafter", "feltzer2", "flashgt", "futo", "jugular", "komoda", "locust",
               "neo", "neon", "penumbra", "sugoi", "vectre", "verlierer", "elegy", "sultan"],
    "Muscle": ["blade", "buccaneer", "buccaneer2", "dukes", "dominator", "dominator2",
               "dominator3", "gauntlet", "gauntlet2", "gauntlet3", "gauntlet4", "stallion",
               "vigero", "sabre", "sabre2", "ruiner", "ruiner2", "phoenix", "hotknife",
               "ratloader", "ratloader2", "slamvan", "slamvan2", "nightshade", "vamos",
               "lurcher", "faction", "faction2", "tampa", "tampa2", "impaler", "tulip",
               "coquette3", "deviant", "ellie", "yosemite", "clique", "hellion", "peyote2"],
    "SUVs": ["baller", "baller2", "baller3", "baller4", "baller5", "baller6", "cavalcade",
             "cavalcade2", "granger", "granger2", "mesa", "seminole", "seminole2", "fq2",
             "huntley", "landstalker", "patriot", "rebla", "rocoto", "dubsta", "dubsta2",
             "gresley", "habanero", "xls", "xls2", "bjxl", "novak", "toros", "dorado",
             "jubilee", "astron", "iwagen"],
    "Off-road": ["brawler", "dune", "rebel", "rebel2", "sandking", "sandking2", "kalahari",
                 "bodhi", "blazer", "blazer2", "blazer3", "blazer4", "blazer5", "everon",
                 "riata", "caracara", "caracara2", "barrage", "outlaw", "vagrant", "dubsta3",
                 "mesa3", "patriot3", "hellion", "kamacho", "trophytruck", "trophytruck2",
                 "draugur"],
    "Motorcycles": ["akuma", "bati", "bati2", "bf400", "carbonrs", "daemon", "daemon2",
                    "defiler", "double", "enduro", "esskey", "faggio", "faggio2", "faggio3",
                    "gargoyle", "hakuchou", "hakuchou2", "innovation", "lectro", "manchez",
                    "nemesis", "nightblade", "oppressor", "oppressor2", "pcj600", "ratbike",
                    "ruffian", "sanchez", "sanchez2", "sanctus", "shotaro", "sovereign",
                    "thrust", "vader", "vindicator", "vortex", "wolfsbane", "zombiea",
                    "zombieb", "deathbike", "bmx"],
    "Sedans": ["asea", "asea2", "asterope", "premier", "primo", "primo2", "fugitive",
               "intruder", "stanier", "stratum", "superdiamond", "washington", "warrener",
               "glendale", "regina", "tailgater", "schafter2", "schafter3", "schafter4",
               "emperor", "emperor2", "emperor3", "ingot", "dundreary"],
    "Coupes": ["cogcabrio", "exemplar", "felon", "felon2", "jackal", "oracle", "oracle2",
               "sentinel", "sentinel2", "windsor", "windsor2", "zion", "zion2"],
    "Compacts": ["blista", "blista2", "blista3", "issi", "issi2", "issi3", "issi4", "issi5",
                 "issi6", "panto", "praire", "rhapsody", "dilettante", "dilettante2",
                 "brioso", "brioso2", "asbo", "kanjo", "club", "weevil"],
    "Vans": ["burrito", "burrito2", "burrito3", "burrito4", "burrito5", "gburrito",
             "gburrito2", "speedo", "speedo2", "speedo4", "mule", "mule2", "mule3", "mule4",
             "pounder", "pounder2", "boxville", "boxville2", "boxville3", "boxville4",
             "pony", "pony2", "rumpo", "rumpo2", "rumpo3", "youga", "youga2", "youga3",
             "journeyman", "bison", "bison2", "bison3"],
    "Commercial": ["benson", "biff", "phantom", "phantom2", "phantom3", "packer", "hauler",
                   "hauler2", "mixer", "mixer2", "cutter", "dump", "dozer", "forklift",
                   "handler", "tractor", "tractor2", "tractor3", "scraper", "bus", "coach",
                   "airbus", "rentalbus", "taxi", "limo", "stretch", "towtruck", "towtruck2",
                   "flatbed", "trash", "trash2", "utillitruck", "utillitruck2",
                   "utillitruck3", "stockade", "mower"],
    "Emergency": ["police", "police2", "police3", "police4", "policeb", "policet", "fbi",
                  "fbi2", "sheriff", "sheriff2", "riot", "pranger", "ambulance", "firetruk",
                  "lguard"],
    "Military": ["rhino", "hydra", "lazer", "savage", "buzzard", "buzzard2", "valkyrie",
                 "valkyrie2", "hunter", "akula", "cargobob", "cargobob2", "cargobob3",
                 "cargobob4", "titan", "insurgent", "insurgent2", "insurgent3", "technical",
                 "technical2", "technical3", "apc", "halftrack", "barrage", "chernobog",
                 "khanjali", "thruster", "vetir", "squaddie", "avenger", "bombushka",
                 "volatol", "molotok", "nokota", "pyro", "rogue", "starling", "tula",
                 "mogul", "alkonost", "seabreeze", "strikeforce"],
    "Aircraft": ["plane", "shamal", "luxor", "luxor2", "nimbus", "dodo", "mallard", "velum",
                 "velum2", "besra", "mammatus", "duster", "cuban800", "titan", "lazer",
                 "hydra", "bombushka", "volatol", "avenger", "alkonost", "seabreeze",
                 "strikeforce", "rogue", "starling", "tula", "mogul", "pyro", "molotok",
                 "nokota"],
    "Helicopters": ["buzzard", "buzzard2", "savage", "valkyrie", "valkyrie2", "hunter",
                    "akula", "annihilator", "frogger", "frogger2", "maverick", "maverick2",
                    "swift", "swift2", "supervolito", "supervolito2", "volatus", "cargobob",
                    "cargobob2", "cargobob3", "cargobob4", "skylift", "havok", "seasparrow",
                    "seasparrow2", "seasparrow3", "conada"],
    "Boats": ["dinghy", "dinghy2", "dinghy3", "dinghy4", "dinghy5", "seashark", "seashark2",
              "seashark3", "jetski", "marquis", "squalo", "toro", "toro2", "predator",
              "speeder", "speeder2", "suntrap", "tug", "avisa", "kosatka", "longfin",
              "patrolboat", "submersible", "submersible2"],
}

BG = "#0b0d10"
PANEL = "#12151b"
ROW = "#151920"
HOVER = "#1f2632"
TEXT = "#e6ebf2"
DIM = "#6f7b8c"
ACCENT = "#5aa9e6"
GREEN = "#6fe08c"
GOLD = "#f0b54a"

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
user32 = ctypes.WinDLL("user32", use_last_error=True)

k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.OpenProcess.restype = wt.HANDLE
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.CloseHandle.restype = wt.BOOL
k32.ReadProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.ReadProcessMemory.restype = wt.BOOL
k32.WriteProcessMemory.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
k32.WriteProcessMemory.restype = wt.BOOL
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.QueryPerformanceCounter.argtypes = [ctypes.POINTER(ctypes.c_int64)]
k32.QueryPerformanceCounter.restype = wt.BOOL
k32.QueryPerformanceFrequency.argtypes = [ctypes.POINTER(ctypes.c_int64)]
k32.QueryPerformanceFrequency.restype = wt.BOOL
psapi.EnumProcessModules.argtypes = [wt.HANDLE, ctypes.POINTER(ctypes.c_void_p), wt.DWORD, ctypes.POINTER(wt.DWORD)]
psapi.EnumProcessModules.restype = wt.BOOL
psapi.GetModuleFileNameExW.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.LPWSTR, wt.DWORD]
psapi.GetModuleFileNameExW.restype = wt.DWORD


class RECT(ctypes.Structure):
    _fields_ = [("left", wt.LONG), ("top", wt.LONG), ("right", wt.LONG), ("bottom", wt.LONG)]


WNDENUMPROC = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
user32.EnumWindows.argtypes = [WNDENUMPROC, wt.LPARAM]
user32.EnumWindows.restype = wt.BOOL
user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
user32.GetWindowThreadProcessId.restype = wt.DWORD
user32.IsWindowVisible.argtypes = [wt.HWND]
user32.IsWindowVisible.restype = wt.BOOL
user32.IsWindow.argtypes = [wt.HWND]
user32.IsWindow.restype = wt.BOOL
user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wt.BOOL
user32.GetForegroundWindow.restype = wt.HWND
user32.SetForegroundWindow.argtypes = [wt.HWND]
user32.SetForegroundWindow.restype = wt.BOOL
user32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
user32.ShowWindow.restype = wt.BOOL
user32.GetParent.argtypes = [wt.HWND]
user32.GetParent.restype = wt.HWND
user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
user32.GetWindowLongW.restype = ctypes.c_long
user32.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, ctypes.c_long]
user32.SetWindowLongW.restype = ctypes.c_long
user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetKeyState.argtypes = [ctypes.c_int]
user32.GetKeyState.restype = ctypes.c_short
k32.GetCurrentProcessId.restype = wt.DWORD
k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
k32.CreateMutexW.restype = wt.HANDLE
k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.c_void_p]
k32.Process32FirstW.restype = wt.BOOL
k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.c_void_p]
k32.Process32NextW.restype = wt.BOOL
k32.TerminateProcess.argtypes = [wt.HANDLE, wt.UINT]
k32.TerminateProcess.restype = wt.BOOL
user32.MessageBoxW.argtypes = [wt.HWND, wt.LPCWSTR, wt.LPCWSTR, wt.UINT]
user32.MessageBoxW.restype = ctypes.c_int


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


def find_pids(name):
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    if snap in (0, -1, None):
        return []
    pids = []
    try:
        e = PROCESSENTRY32W()
        e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not k32.Process32FirstW(snap, ctypes.byref(e)):
            return pids
        while True:
            if e.szExeFile.lower() == name.lower():
                pids.append(e.th32ProcessID)
            if not k32.Process32NextW(snap, ctypes.byref(e)):
                return pids
    finally:
        k32.CloseHandle(snap)


def find_pid(name):
    pids = find_pids(name)
    return pids[0] if pids else None


def game_window(pid):
    wins = []

    @WNDENUMPROC
    def cb(hwnd, lparam):
        wpid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if wpid.value == pid and user32.IsWindowVisible(hwnd):
            r = RECT()
            if user32.GetWindowRect(hwnd, ctypes.byref(r)):
                w, h = r.right - r.left, r.bottom - r.top
                if w >= 400 and h >= 300:
                    wins.append((w * h, r.left, r.top, hwnd))
        return True

    user32.EnumWindows(cb, 0)
    if not wins:
        return None
    wins.sort(reverse=True)
    return wins[0]


def best_game_pid(pids):
    best, best_area = None, 0
    for pid in pids:
        win = game_window(pid)
        if win and win[0] > best_area:
            best, best_area = pid, win[0]
    return best


def qpc_freq():
    f = ctypes.c_int64()
    k32.QueryPerformanceFrequency(ctypes.byref(f))
    return f.value


def qpc_seconds(freq):
    c = ctypes.c_int64()
    k32.QueryPerformanceCounter(ctypes.byref(c))
    return c.value / freq


def joaat(text):
    h = 0
    for ch in text.strip().lower().encode("ascii", "ignore"):
        h = (h + ch) & 0xFFFFFFFF
        h = (h + (h << 10)) & 0xFFFFFFFF
        h ^= h >> 6
    h = (h + (h << 3)) & 0xFFFFFFFF
    h ^= h >> 11
    h = (h + (h << 15)) & 0xFFFFFFFF
    return h


VK_NAMES = {0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x13: "Pause", 0x14: "CapsLock", 0x20: "Space",
            0x21: "PageUp", 0x22: "PageDown", 0x23: "End", 0x24: "Home", 0x25: "Left", 0x26: "Up", 0x27: "Right",
            0x28: "Down", 0x2D: "Insert", 0x2E: "Delete", 0x90: "NumLock", 0x91: "ScrollLock",
            0x6A: "Num*", 0x6B: "Num+", 0x6D: "Num-", 0x6E: "Num.", 0x6F: "Num/",
            0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/", 0xC0: "`", 0xDB: "[", 0xDC: "\\",
            0xDD: "]", 0xDE: "'"}
for _i in range(1, 25):
    VK_NAMES[0x6F + _i] = f"F{_i}"
for _i in range(10):
    VK_NAMES[0x60 + _i] = f"Num{_i}"
VK_BY_NAME = {n.lower(): v for v, n in VK_NAMES.items()}
VK_BY_NAME.update({"pgup": 0x21, "pgdn": 0x22, "ins": 0x2D, "del": 0x2E})


def vk_name(vk):
    if 0x41 <= vk <= 0x5A or 0x30 <= vk <= 0x39:
        return chr(vk)
    return VK_NAMES.get(vk, f"VK{vk:02X}")


def vk_from_name(name):
    n = name.strip().upper()
    if len(n) == 1 and (n.isalpha() or n.isdigit()):
        return ord(n)
    return VK_BY_NAME.get(name.strip().lower().replace(" ", ""))


def hk_text(hk):
    if not hk:
        return "—"
    mods, vk = hk
    parts = [name for bit, name in ((1, "Ctrl"), (2, "Shift"), (4, "Alt")) if mods & bit]
    parts.append(vk_name(vk))
    return "+".join(parts)


def parse_hotkey(text):
    parts = [p.strip().lower() for p in str(text).split("+") if p.strip()]
    mods, key = 0, None
    for p in parts:
        if p in ("ctrl", "control"):
            mods |= 1
        elif p == "shift":
            mods |= 2
        elif p in ("alt", "menu"):
            mods |= 4
        else:
            vk = vk_from_name(p)
            if vk is None or key is not None:
                return None
            key = vk
    if key is None or key in (0x10, 0x11, 0x12, 0x5B, 0x5C):
        return None
    return (mods, key)


# With NumLock off the numpad reports as arrows/Home/End; accept those too for Num bindings.
NUMPAD_ALT = {0x60: 0x2D, 0x61: 0x23, 0x62: 0x28, 0x63: 0x22, 0x64: 0x25, 0x65: 0x0C,
              0x66: 0x27, 0x67: 0x24, 0x68: 0x26, 0x69: 0x21}


def key_down(vk):
    if user32.GetAsyncKeyState(vk) & 0x8000:
        return True
    alt = NUMPAD_ALT.get(vk)
    return bool(alt and not (user32.GetKeyState(0x90) & 1) and user32.GetAsyncKeyState(alt) & 0x8000)


def mods_down():
    return ((1 if user32.GetAsyncKeyState(0x11) & 0x8000 else 0) |
            (2 if user32.GetAsyncKeyState(0x10) & 0x8000 else 0) |
            (4 if user32.GetAsyncKeyState(0x12) & 0x8000 else 0))


def stat_int_word(stored, obj):
    # Symmetric: the game stores int stats as value ^ low32(object + 0x10) when STAT_XOR_FLAG == 0.
    return (stored ^ ((obj + STAT_VALUE) & 0xFFFFFFFF)) & 0xFFFFFFFF


class Game:
    def __init__(self):
        self.h = None
        self.pid = None
        self.base = None
        self.freq = qpc_freq()

    def attached(self):
        return self.h is not None

    def attach(self):
        pids = find_pids(PROC_NAME)
        if not pids:
            return False
        best = best_game_pid(pids)
        if best in pids:
            pids.remove(best)
            pids.insert(0, best)
        for pid in pids:
            h = k32.OpenProcess(0x0438, False, pid)  # VM_OPERATION | VM_READ | VM_WRITE | QUERY_INFORMATION
            if not h:
                continue
            mods = (ctypes.c_void_p * 64)()
            needed = wt.DWORD()
            base = None
            if psapi.EnumProcessModules(h, mods, ctypes.sizeof(mods), ctypes.byref(needed)):
                buf = ctypes.create_unicode_buffer(520)
                if psapi.GetModuleFileNameExW(h, mods[0], buf, 520) and buf.value.lower().endswith(PROC_NAME.lower()):
                    base = mods[0]
            if not base:
                k32.CloseHandle(h)
                continue
            self.h, self.pid, self.base = h, pid, base
            return True
        return False

    def detach(self):
        if self.h:
            k32.CloseHandle(self.h)
        self.h = self.pid = self.base = None

    def read_abs(self, addr, fmt):
        buf = ctypes.create_string_buffer(struct.calcsize(fmt))
        got = ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, len(buf), ctypes.byref(got)) or got.value != len(buf):
            raise OSError("ReadProcessMemory failed")
        return struct.unpack(fmt, buf.raw)[0]

    def write_abs(self, addr, fmt, value):
        self.write_bytes(addr, struct.pack(fmt, value))

    def read_bytes(self, addr, n):
        buf = ctypes.create_string_buffer(n)
        got = ctypes.c_size_t()
        if not k32.ReadProcessMemory(self.h, ctypes.c_void_p(addr), buf, n, ctypes.byref(got)) or got.value != n:
            raise OSError("ReadProcessMemory failed")
        return buf.raw

    def write_bytes(self, addr, data):
        put = ctypes.c_size_t()
        if not k32.WriteProcessMemory(self.h, ctypes.c_void_p(addr), data, len(data), ctypes.byref(put)) or put.value != len(data):
            raise OSError("WriteProcessMemory failed")

    def read(self, rva, fmt):
        return self.read_abs(self.base + rva, fmt)

    def write(self, rva, fmt, value):
        self.write_abs(self.base + rva, fmt, value)

    def inventory(self):
        holder = self.read(PLAYER_HOLDER, "<Q")
        if not holder:
            return 0
        ped = self.read_abs(holder + 8, "<Q")
        if not ped:
            return 0
        return self.read_abs(ped + PED_INVENTORY, "<Q")


class Menu:
    def __init__(self):
        self.game = Game()
        self.act_watch = None  # (label, deadline)
        self.last_sync = 0.0
        self.pid_check_at = 0.0
        self.attach_at = 0.0
        self.weapon_touched = 0  # bits the user has clicked; 1 = infinite ammo, 2 = no reload
        self.weapon_desired = 0  # bits that should be ON
        self.supplement_objs = []  # resolved snack stat objects
        self.supplement_at = 0.0   # next registry refresh
        self.root = tk.Tk()
        if os.path.exists(ICON_FILE):
            try:
                self.root.iconbitmap(default=ICON_FILE)
            except tk.TclError:
                pass
        self.root.configure(bg=BG)
        self.root.overrideredirect(True)
        self.root.resizable(False, False)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.94)
        self.root.geometry("+40+40")
        self.drag_from = None
        self.game_hwnd = None
        self.own_pid = k32.GetCurrentProcessId()
        self.shown = True
        self.collapsed = False
        self.alpha = 0.94
        self.fg_own_since = 0.0
        self.user_hidden = False
        self.capture = None
        self.capture_label = None
        self.hk_prev = {}
        self.spawn_when_hidden = self.load_option("spawn_when_hidden", False)
        self.hotkeys = self.load_hotkeys()
        self.hk_labels = {}
        self.build()
        self.root.update_idletasks()
        self.overlay_hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        ex = user32.GetWindowLongW(self.overlay_hwnd, -20)
        user32.SetWindowLongW(self.overlay_hwnd, -20, (ex & ~0x00040000) | 0x00000080)
        if not os.path.exists(HOTKEY_FILE):
            self.save_hotkeys()
        self.root.after(200, self.tick)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---------- UI ----------
    def build(self):
        head = tk.Frame(self.root, bg=PANEL)
        head.pack(fill="x")
        inner = tk.Frame(head, bg=PANEL)
        inner.pack(fill="x", padx=8, pady=4)
        top = tk.Frame(inner, bg=PANEL)
        top.pack(fill="x")
        title = tk.Label(top, text="CAR STEALING GAME", bg=PANEL, fg=TEXT, font=("Segoe UI", 11, "bold"), anchor="w")
        title.pack(side="left")
        btns = tk.Frame(top, bg=PANEL)
        btns.pack(side="right")
        self.min_btn = tk.Label(btns, text="–", bg=PANEL, fg=DIM, font=("Segoe UI", 10, "bold"), cursor="hand2", padx=3)
        self.min_btn.pack(side="left")
        self.min_btn.bind("<Button-1>", lambda e: self.toggle_collapse())
        close = tk.Label(btns, text="×", bg=PANEL, fg=DIM, font=("Segoe UI", 10, "bold"), cursor="hand2", padx=3)
        close.pack(side="left")
        close.bind("<Button-1>", lambda e: self.on_close())
        subrow = tk.Frame(inner, bg=PANEL)
        subrow.pack(fill="x")
        sub = tk.Label(subrow, text="TRAINER · Story + Online · menu key", bg=PANEL, fg=DIM, font=("Segoe UI", 8), anchor="w")
        sub.pack(side="left")
        self.menu_hk = self.hotkey_cell(subrow, "menu")
        self.menu_hk.pack(side="left", padx=(4, 0))
        self.status = tk.Label(inner, text="Waiting for CarStealingGame.exe…", bg=PANEL, fg=GOLD, font=("Segoe UI", 8), anchor="w")
        self.status.pack(anchor="w", pady=(2, 0))
        for w in (head, inner, top, title, sub, subrow, self.status):
            w.bind("<Button-1>", self.drag_start)
            w.bind("<B1-Motion>", self.drag_move)

        self.bodyw = tk.Frame(self.root, bg=BG)
        self.bodyw.pack(fill="x", padx=6)

        # protection
        box = self.section("PROTECTION")
        self.var_god = tk.BooleanVar()
        self.var_never = tk.BooleanVar()
        self.toggle_row(box, "God Mode", self.var_god, "god")
        self.toggle_row(box, "Never Wanted", self.var_never, "never")

        # combat
        box = self.section("COMBAT")
        self.var_ammo = tk.BooleanVar()
        self.var_noreload = tk.BooleanVar()
        self.toggle_row(box, "Infinite Ammo", self.var_ammo, "ammo")
        self.toggle_row(box, "No Reload", self.var_noreload, "noreload")

        # player
        box = self.section("PLAYER")
        self.var_stamina = tk.BooleanVar()
        self.var_ability = tk.BooleanVar()
        self.var_fastheal = tk.BooleanVar()
        self.var_supplements = tk.BooleanVar()
        self.toggle_row(box, "Infinite Stamina", self.var_stamina, "stamina")
        self.toggle_row(box, "Infinite Ability/Focus", self.var_ability, "ability")
        self.toggle_row(box, "Faster Health Healing", self.var_fastheal, "fastheal")
        self.toggle_row(box, "Unlimited Supplements", self.var_supplements, "supplements")

        # vehicle
        box = self.section("VEHICLE")
        self.var_vehicle = tk.StringVar(value="adder")
        self.var_cat = tk.StringVar(value="Super")
        row = self.row(box)
        self.row_label(row, "Spawn Vehicle")
        self.small_button(row, "SPAWN", self.spawn).pack(side="right", padx=(0, 4))
        entry = tk.Entry(row, textvariable=self.var_vehicle, width=12, bg="#0d0f13", fg=TEXT, insertbackground=TEXT,
                         relief="flat", font=("Consolas", 9), justify="center")
        entry.pack(side="right", padx=2, pady=2)
        entry.bind("<Return>", lambda e: self.spawn())
        entry.bind("<Escape>", lambda e: self.refocus_game())
        row = self.row(box)
        self.row_label(row, "Category")
        self.model_mb = self.picker(row, self.var_vehicle, VEHICLE_CATS["Super"], 9, label="model ▾")
        self.model_mb.pack(side="right", padx=(0, 4))
        self.picker(row, self.var_cat, list(VEHICLE_CATS), 10, label=None).pack(side="right", padx=2)
        self.var_cat.trace_add("write", self.change_cat)
        self.action_row(box, "Repair Vehicle", lambda: self.action("repair"), "repair")
        self.action_row(box, "Clean Vehicle", lambda: self.action("clean"), "clean")
        keyrow = self.row(box)
        tk.Label(keyrow, text="Keys", bg=ROW, fg=DIM, font=("Segoe UI", 7), anchor="w").pack(side="left", padx=6, pady=1)
        for action in VEHICLE_KEYS:
            self.hotkey_cell(keyrow, action, width=5).pack(side="left", padx=(0, 2))
        row = self.row(box)
        lbl = self.row_label(row, "Spawn When Hidden")
        opt_state = tk.Label(row, text="ON" if self.spawn_when_hidden else "OFF", bg=ROW,
                             fg=GREEN if self.spawn_when_hidden else DIM, font=("Segoe UI", 8, "bold"), anchor="e")
        opt_state.pack(side="right", padx=6)
        opt_widgets = (row, lbl, opt_state)

        def click_spawn_hidden(_e=None):
            self.spawn_when_hidden = not self.spawn_when_hidden
            opt_state.configure(text="ON" if self.spawn_when_hidden else "OFF",
                                fg=GREEN if self.spawn_when_hidden else DIM)
            self.save_hotkeys()
            self.log(f"Spawn when hidden -> {'ON' if self.spawn_when_hidden else 'OFF'}")
            self.refocus_game()

        for w in opt_widgets:
            w.bind("<Button-1>", click_spawn_hidden)
            w.bind("<Enter>", lambda e, ws=opt_widgets: self.hover(ws, True))
            w.bind("<Leave>", lambda e, ws=opt_widgets: self.hover(ws, False))

        # world
        box = self.section("WORLD")
        self.var_weather = tk.StringVar(value="Clear")
        row = self.row(box)
        self.row_label(row, "Weather")
        self.small_button(row, "SET", self.set_weather).pack(side="right", padx=(0, 4))
        self.picker(row, self.var_weather, WEATHERS, 11).pack(side="right", padx=2)
        self.action_row(box, "Natural Weather", lambda: self.action("natural"))

        # log
        self.logbox = tk.Listbox(self.root, height=2, bg="#0d0f13", fg="#9fb0c3", relief="flat", font=("Consolas", 7),
                                 highlightthickness=0, activestyle="none", selectbackground="#0d0f13")
        self.logbox.pack(fill="x", padx=6, pady=(4, 2))
        self.hint = tk.Label(self.root, text="click a key cell to rebind · Esc cancels · Backspace clears", bg=BG, fg=DIM,
                             font=("Segoe UI", 7), anchor="w")
        self.hint.pack(fill="x", padx=6, pady=(0, 3))
        self.root.bind_all("<Button-1>", self.on_click, add="+")
        self.root.bind("<KeyPress>", self.on_key_capture)

    def section(self, title):
        tk.Label(self.bodyw, text=title, bg=BG, fg=ACCENT, font=("Segoe UI", 7, "bold"), anchor="w").pack(fill="x", padx=2, pady=(4, 1))
        box = tk.Frame(self.bodyw, bg=ROW)
        box.pack(fill="x")
        return box

    def drag_start(self, e):
        self.drag_from = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def drag_move(self, e):
        if self.drag_from:
            self.root.geometry(f"+{e.x_root - self.drag_from[0]}+{e.y_root - self.drag_from[1]}")

    def place_over_game(self):
        win = game_window(self.game.pid)
        if win:
            _, left, top, hwnd = win
            self.game_hwnd = hwnd
            self.root.geometry(f"+{left + 20}+{top + 20}")

    def refocus_game(self):
        try:
            self.root.focus_set()
        except tk.TclError:
            pass
        if self.game_hwnd:
            user32.SetForegroundWindow(self.game_hwnd)

    def is_typing(self):
        try:
            return isinstance(self.root.focus_get(), tk.Entry)
        except (KeyError, tk.TclError):
            return False

    def on_click(self, e):
        if self.capture and e.widget is not self.capture_label:
            self.cancel_capture()
        if not isinstance(e.widget, tk.Entry) and self.is_typing():
            self.root.focus_set()

    def toggle_collapse(self):
        self.collapsed = not self.collapsed
        if self.collapsed:
            self.bodyw.pack_forget()
            self.logbox.pack_forget()
            self.hint.pack_forget()
            self.min_btn.configure(text="+")
        else:
            self.bodyw.pack(fill="x", padx=6)
            self.logbox.pack(fill="x", padx=6, pady=(4, 2))
            self.hint.pack(fill="x", padx=6, pady=(0, 3))
            self.min_btn.configure(text="–")
        self.refocus_game()

    # ---------- Hotkeys ----------
    def hotkey_cell(self, parent, action, width=12):
        lbl = tk.Label(parent, text=hk_text(self.hotkeys.get(action)), bg="#0d0f13", fg=ACCENT, width=width,
                       font=("Consolas", 8, "bold"), padx=2, pady=0, cursor="hand2")
        lbl.bind("<Button-1>", lambda e, a=action: self.start_capture(a))
        self.hk_labels[action] = lbl
        return lbl

    def load_hotkeys(self):
        hk = dict(DEFAULT_HOTKEYS)
        try:
            with open(HOTKEY_FILE, encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                for k in hk:
                    if k not in raw:
                        continue
                    if raw[k] in ("", None):
                        if k != "menu":
                            hk[k] = None
                    else:
                        parsed = parse_hotkey(raw[k])
                        if parsed is not None:
                            hk[k] = parsed
        except (OSError, ValueError):
            pass
        return hk

    def load_option(self, key, default):
        try:
            with open(HOTKEY_FILE, encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict) and isinstance(raw.get(key), bool):
                return raw[key]
        except (OSError, ValueError):
            pass
        return default

    def save_hotkeys(self):
        data = {k: (hk_text(v) if v else "") for k, v in self.hotkeys.items()}
        data["spawn_when_hidden"] = bool(self.spawn_when_hidden)
        try:
            with open(HOTKEY_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except OSError as e:
            self.log(f"hotkeys save failed: {e}")

    def hk_fg(self, action):
        return ACCENT if self.hotkeys.get(action) else DIM

    def start_capture(self, action):
        if self.capture:
            self.hk_labels[self.capture].configure(text=hk_text(self.hotkeys[self.capture]), fg=self.hk_fg(self.capture))
        self.capture = action
        self.capture_label = self.hk_labels[action]
        self.capture_label.configure(text="press key…", fg=GOLD)
        self.root.focus_force()

    def cancel_capture(self):
        if not self.capture:
            return
        self.hk_labels[self.capture].configure(text=hk_text(self.hotkeys[self.capture]), fg=self.hk_fg(self.capture))
        self.capture = None
        self.capture_label = None

    def on_key_capture(self, e):
        if not self.capture:
            return
        if e.keysym in ("Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R", "Win_L", "Win_R", "Caps_Lock"):
            return
        action = self.capture
        if e.keysym == "Escape":
            self.cancel_capture()
            self.refocus_game()
            return
        if e.keysym == "BackSpace":
            if action == "menu":
                self.cancel_capture()
                self.log("menu hotkey cannot be cleared")
            else:
                self.cancel_capture()
                self.set_hotkey(action, None)
            return
        hk = (mods_down(), e.keycode)
        self.cancel_capture()
        self.set_hotkey(action, hk)

    def set_hotkey(self, action, hk):
        if hk is not None:
            for k, v in self.hotkeys.items():
                if k != action and v == hk:
                    self.log(f"{hk_text(hk)} is already bound to {HOTKEY_NAMES[k]}")
                    self.refocus_game()
                    return
        self.hotkeys[action] = hk
        self.hk_labels[action].configure(text=hk_text(hk), fg=self.hk_fg(action))
        self.save_hotkeys()
        self.log(f"hotkey {HOTKEY_NAMES[action]} -> {hk_text(hk)}")
        self.refocus_game()

    def poll_hotkeys(self):
        if not self.game_hwnd:
            return
        pressed = []
        mods = mods_down()
        for action, hk in self.hotkeys.items():
            cur = bool(hk and mods == hk[0] and key_down(hk[1]))
            if cur and not self.hk_prev.get(action, False):
                pressed.append(action)
            self.hk_prev[action] = cur
        if self.capture or self.is_typing() or user32.GetForegroundWindow() != self.game_hwnd:
            return
        for action in pressed:
            # Hidden panel: the vehicle spawner hotkey is muted unless "Spawn When Hidden" is ON.
            if action == "vspawn" and self.user_hidden and not self.spawn_when_hidden:
                continue
            self.run_hotkey(action)

    def run_hotkey(self, action):
        if action == "menu":
            self.toggle_menu()
        elif action in ("god", "never", "ammo", "noreload", "stamina", "ability", "fastheal", "supplements"):
            var = {"god": self.var_god, "never": self.var_never, "ammo": self.var_ammo,
                   "noreload": self.var_noreload, "stamina": self.var_stamina,
                   "ability": self.var_ability, "fastheal": self.var_fastheal,
                   "supplements": self.var_supplements}[action]
            var.set(not var.get())
            self.toggle(action, bool(var.get()))
        elif action in ("repair", "clean"):
            self.action(action)
        elif action == "vcat_up":
            self.cycle_category(-1)
        elif action == "vcat_down":
            self.cycle_category(1)
        elif action == "vmodel_prev":
            self.cycle_model(-1)
        elif action == "vmodel_next":
            self.cycle_model(1)
        elif action == "vspawn":
            self.spawn()

    def cycle_category(self, step):
        cats = list(VEHICLE_CATS)
        i = cats.index(self.var_cat.get()) if self.var_cat.get() in cats else 0
        self.var_cat.set(cats[(i + step) % len(cats)])

    def cycle_model(self, step):
        models = VEHICLE_CATS.get(self.var_cat.get(), [])
        if not models:
            return
        cur = self.var_vehicle.get().strip().lower()
        if cur in models:
            self.var_vehicle.set(models[(models.index(cur) + step) % len(models)])
        else:
            self.var_vehicle.set(models[0] if step > 0 else models[-1])

    def toggle_menu(self):
        self.user_hidden = not self.user_hidden
        if self.user_hidden:
            self.hide_overlay()
        else:
            self.show_overlay()

    def show_overlay(self):
        if not self.shown:
            user32.ShowWindow(self.overlay_hwnd, 4)  # SW_SHOWNOACTIVATE
            self.shown = True

    def hide_overlay(self):
        if self.capture:
            self.cancel_capture()
        if self.shown:
            try:
                self.root.focus_set()
            except tk.TclError:
                pass
            user32.ShowWindow(self.overlay_hwnd, 0)  # SW_HIDE
            self.shown = False

    def update_alpha(self):
        x, y = self.root.winfo_pointerxy()
        rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
        w, h = self.root.winfo_width(), self.root.winfo_height()
        a = 0.94 if rx <= x < rx + w and ry <= y < ry + h else 0.58
        if abs(a - self.alpha) > 0.01:
            self.alpha = a
            self.root.attributes("-alpha", a)

    def menu_open(self):
        found = []

        @WNDENUMPROC
        def cb(hwnd, lparam):
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == self.own_pid and user32.IsWindowVisible(hwnd):
                buf = ctypes.create_unicode_buffer(32)
                user32.GetClassNameW(hwnd, buf, 32)
                if buf.value == "#32768":
                    found.append(hwnd)
                    return False
            return True

        user32.EnumWindows(cb, 0)
        return bool(found)

    def mouse_down(self):
        return bool(user32.GetAsyncKeyState(1) & 0x8000 or user32.GetAsyncKeyState(2) & 0x8000)

    def watch_focus(self, now):
        if not self.game_hwnd:
            return
        fg = user32.GetForegroundWindow()
        if fg == self.game_hwnd:
            if self.capture:
                self.cancel_capture()
            self.fg_own_since = 0.0
            if not self.user_hidden:
                self.show_overlay()
            return
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
        if pid.value == self.own_pid:
            if self.user_hidden:
                self.fg_own_since = 0.0
                return
            self.show_overlay()
            if self.capture or self.is_typing() or self.mouse_down() or self.menu_open():
                self.fg_own_since = 0.0
                return
            if not self.fg_own_since:
                self.fg_own_since = now
            elif now - self.fg_own_since > 0.12:
                self.fg_own_since = 0.0
                self.refocus_game()
        else:
            self.fg_own_since = 0.0
            self.hide_overlay()

    def row(self, parent):
        r = tk.Frame(parent, bg=ROW)
        r.pack(fill="x")
        return r

    def row_label(self, row, text):
        lbl = tk.Label(row, text=text, bg=ROW, fg=TEXT, font=("Segoe UI", 9), anchor="w")
        lbl.pack(side="left", padx=6, pady=2)
        return lbl

    def small_button(self, parent, text, command):
        return tk.Button(parent, text=text, command=command, bg="#232b38", fg=TEXT, activebackground="#33415a",
                         activeforeground="#ffffff", relief="flat", bd=0, font=("Segoe UI", 7, "bold"),
                         cursor="hand2", padx=5, pady=1)

    def picker(self, parent, var, values, width, label=None):
        mb = tk.Menubutton(parent, text=label if label else None, textvariable=None if label else var,
                           bg="#0d0f13", fg=TEXT, activebackground=HOVER, activeforeground="#ffffff",
                           relief="flat", bd=0, highlightthickness=0, font=("Consolas", 8), padx=3, pady=1,
                           cursor="hand2", width=width)
        self.fill_picker(mb, var, values)
        return mb

    def fill_picker(self, mb, var, values):
        m = tk.Menu(mb, tearoff=0, bg="#1c222d", fg=TEXT, activebackground="#3a6ea5", activeforeground="#ffffff",
                    font=("Segoe UI", 8))
        for v in values:
            m.add_command(label=v, command=lambda v=v: var.set(v))
        mb.configure(menu=m)

    def change_cat(self, *_):
        self.fill_picker(self.model_mb, self.var_vehicle, VEHICLE_CATS.get(self.var_cat.get(), []))

    def hover(self, widgets, on):
        bg = HOVER if on else ROW
        for w in widgets:
            w.configure(bg=bg)

    def toggle_row(self, parent, text, var, which):
        row = self.row(parent)
        lbl = self.row_label(row, text)
        state = tk.Label(row, text="OFF", bg=ROW, fg=DIM, font=("Segoe UI", 8, "bold"), anchor="e")
        state.pack(side="right", padx=6)
        self.hotkey_cell(row, which).pack(side="right", padx=(0, 2))
        widgets = (row, lbl, state)

        def render(*_):
            on = bool(var.get())
            state.configure(text="ON" if on else "OFF", fg=GREEN if on else DIM)

        def click(_e=None):
            if not self.require():
                return
            var.set(not var.get())
            self.toggle(which, bool(var.get()))

        for w in widgets:
            w.bind("<Button-1>", click)
            w.bind("<Enter>", lambda e, ws=widgets: self.hover(ws, True))
            w.bind("<Leave>", lambda e, ws=widgets: self.hover(ws, False))
        var.trace_add("write", render)
        render()
        return row

    def action_row(self, parent, text, fn, action=None):
        row = self.row(parent)
        lbl = self.row_label(row, text)
        arrow = tk.Label(row, text="›", bg=ROW, fg=DIM, font=("Segoe UI", 9, "bold"))
        arrow.pack(side="right", padx=6)
        if action:
            self.hotkey_cell(row, action).pack(side="right", padx=(0, 2))
        widgets = (row, lbl, arrow)
        for w in widgets:
            w.bind("<Button-1>", lambda _e, f=fn: f())
            w.bind("<Enter>", lambda e, ws=widgets: self.hover(ws, True))
            w.bind("<Leave>", lambda e, ws=widgets: self.hover(ws, False))
        return row

    def log(self, text):
        stamp = time.strftime("%H:%M:%S")
        self.logbox.insert(0, f"{stamp}  {text}")
        if self.logbox.size() > 60:
            self.logbox.delete(60, "end")

    # ---------- Ops ----------
    def require(self):
        if not self.game.attached():
            self.log("game not running")
            return False
        return True

    def toggle(self, which, on):
        try:
            if which == "god":
                self.game.write(GOD_FLAG, "<B", 1 if on else 0)
                self.game.write(MASK, "<I", self.game.read(MASK, "<I") | 1)
                self.log(f"God mode -> {'ON' if on else 'OFF'}")
            elif which == "never":
                self.game.write(NEVER_FLAG, "<B", 1 if on else 0)
                self.game.write(MASK, "<I", self.game.read(MASK, "<I") | 2)
                self.log(f"Never wanted -> {'ON' if on else 'OFF'}")
            elif which in ("stamina", "ability", "fastheal", "supplements"):
                if not on:
                    ok = True
                elif which == "supplements":
                    ok = self.apply_supplements()
                else:
                    ok = self.apply_player_cheats()
                label = {"stamina": "Infinite stamina", "ability": "Infinite ability/focus",
                         "fastheal": "Faster health healing", "supplements": "Unlimited supplements"}[which]
                self.log(f"{label} -> {'ON' if on else 'OFF'}" if ok else
                         f"{label}: {'stats' if which == 'supplements' else 'player'} not found")
            else:
                bit = 1 if which == "ammo" else 2
                self.weapon_touched |= bit
                if on:
                    self.weapon_desired |= bit
                else:
                    self.weapon_desired &= ~bit
                ok = self.apply_weapon_flags()
                label = "Infinite ammo" if which == "ammo" else "No reload"
                self.log(f"{label} -> {'ON' if on else 'OFF'}" if ok else f"{label}: player not found")
        except OSError as e:
            self.log(f"write failed: {e}")
        self.refocus_game()

    def apply_weapon_flags(self):
        try:
            inv = self.game.inventory()
            if not inv:
                return False
            cur = self.game.read_abs(inv + INV_FLAGS, "<B")
            new = (cur & ~self.weapon_touched & 0xFF) | self.weapon_desired
            if new != cur:
                self.game.write_abs(inv + INV_FLAGS, "<B", new)
            return True
        except OSError:
            return False

    def apply_player_cheats(self):
        want_stamina = bool(self.var_stamina.get())
        want_ability = bool(self.var_ability.get())
        want_fastheal = bool(self.var_fastheal.get())
        if not (want_stamina or want_ability or want_fastheal):
            return True
        try:
            holder = self.game.read(PLAYER_HOLDER, "<Q")
            ped = self.game.read_abs(holder + 8, "<Q") if holder else 0
            if not ped:
                return False
            if want_stamina:
                st = self.game.read_abs(ped + PED_STAMINA, "<Q")
                if st:
                    mx = self.game.read_abs(st + STAMINA_MAX, "<f")
                    if 0 < mx < 100000:
                        self.game.write_abs(st + STAMINA_CUR, "<f", mx)
            if want_ability:
                mode = self.game.read(ABILITY_MODE, "<i")
                for slot in (0, 8):
                    ab = self.game.read_abs(ped + PED_ABILITY + slot, "<Q")
                    if not ab:
                        continue
                    mx = self.game.read_abs(ab + ABILITY_MAX, "<f")
                    if 0 < mx < 100000:
                        self.game.write_abs(ab + ABILITY_TARGET, "<f", mx)
                        self.game.write_abs(ab + ABILITY_CHARGE, "<f", mx)
                    if mode == 2:
                        self.game.write_abs(ab + ABILITY_CHARGE_MP, "<f", 1.0)
            if want_fastheal:
                self.heal_step(ped)
            return True
        except OSError:
            return False

    def heal_step(self, ped):
        cur = self.game.read_abs(ped + PED_HEALTH, "<f")
        mx = self.game.read_abs(ped + PED_HEALTH_MAX, "<f")
        if not (0.0 < cur < mx) or not (0.0 < mx < 100000.0):
            return
        new = min(mx, cur + max(1.0, mx * 0.08))
        self.game.write_abs(ped + PED_HEALTH, "<f", new)
        node = self.game.read_abs(ped + PED_HEALTH_LIST, "<Q")
        seen = 0
        while node and node != ped + PED_HEALTH and seen < 512:
            self.game.write_abs(node, "<f", new)
            node = self.game.read_abs(node + 0x10, "<Q")
            seen += 1

    def resolve_supplements(self):
        self.supplement_objs = []
        try:
            eptr, count = struct.unpack("<QH", self.game.read_bytes(self.game.base + STAT_REGISTRY + 8, 10))
            if not eptr or not 0 < count <= 1000000:
                return False
            for h in SUPPLEMENT_HASHES:
                lo, hi = 0, count - 1
                while lo <= hi:
                    mid = (lo + hi) // 2
                    hv, _, obj = struct.unpack("<IIQ", self.game.read_bytes(eptr + mid * 16, 16))
                    if hv == h:
                        if obj:
                            self.supplement_objs.append(obj)
                        break
                    if hv < h:
                        lo = mid + 1
                    else:
                        hi = mid - 1
            return bool(self.supplement_objs)
        except OSError:
            return False

    def apply_supplements(self):
        now = time.monotonic()
        if now >= self.supplement_at and self.resolve_supplements():
            self.supplement_at = now + 2.0
        if not self.supplement_objs:
            return False
        try:
            obfuscated = self.game.read(STAT_XOR_FLAG, "<B") == 0
            ok = True
            for obj in self.supplement_objs:
                stored = self.game.read_abs(obj + STAT_VALUE, "<I")
                cur = stat_int_word(stored, obj) if obfuscated else stored
                if cur < SUPPLEMENT_TARGET:
                    enc = stat_int_word(SUPPLEMENT_TARGET, obj) if obfuscated else SUPPLEMENT_TARGET
                    self.game.write_abs(obj + STAT_VALUE, "<I", enc)
                    back = self.game.read_abs(obj + STAT_VALUE, "<I")
                    if (stat_int_word(back, obj) if obfuscated else back) < SUPPLEMENT_TARGET:
                        ok = False
            if not ok:
                self.supplement_objs = []
                self.supplement_at = 0.0
            return ok
        except OSError:
            self.supplement_objs = []
            self.supplement_at = 0.0
            return False

    def full_vehicle_health(self):
        try:
            holder = self.game.read(PLAYER_HOLDER, "<Q")
            ped = self.game.read_abs(holder + 8, "<Q") if holder else 0
            veh = self.game.read_abs(ped + PED_VEHICLE, "<Q") if ped else 0
            if not veh:
                return
            base = self.game.read_abs(veh + VEH_HEALTH_MAX, "<f")
            if not (0 < base < 100000):
                base = 2000.0
            body_max = self.game.read_abs(veh + VEH_BODY_MAX, "<f")
            if not (0 < body_max < 100000):
                body_max = base
            self.game.write_abs(veh + VEH_BODY, "<f", body_max)
            self.game.write_abs(veh + VEH_ENGINE, "<f", base)
        except OSError:
            pass

    def spawn(self):
        if not self.require():
            return
        name = self.var_vehicle.get().strip()
        if not name:
            return
        try:
            if name.lower().startswith("0x"):
                h = int(name, 16) & 0xFFFFFFFF
            else:
                h = joaat(name)
            state = self.game.read(SPAWN_STATE, "<i")
            if state in (1, 2):
                self.log("spawn busy — wait a moment")
                return
            self.game.write(SPAWN_MODEL, "<I", h)
            self.game.write(SPAWN_FLAG, "<B", 1)
            self.game.write(SPAWN_TS, "<d", qpc_seconds(self.game.freq))
            self.game.write(SPAWN_STATE, "<i", 1)
            self.log(f"spawn {name} (0x{h:08x}) queued")
        except OSError as e:
            self.log(f"spawn failed: {e}")
        self.refocus_game()

    def action(self, name):
        if not self.require():
            return
        try:
            pending = self.game.read(ACT_PENDING, "<i")
            if pending == 1:
                self.log("previous action still running")
                return
            value = 0
            if name == "weather":
                value = WEATHERS.index(self.var_weather.get())
            self.game.write(ACT_ACTION, "<i", ACTIONS[name])
            self.game.write(ACT_VALUE, "<i", value)
            self.game.write(ACT_TS, "<d", qpc_seconds(self.game.freq))
            self.game.write(ACT_PENDING, "<i", 1)
            label = name if name != "weather" else f"weather {self.var_weather.get()}"
            self.log(f"{label} queued")
            self.act_watch = (label, time.monotonic() + 15.0)
        except (OSError, ValueError) as e:
            self.log(f"action failed: {e}")
        self.refocus_game()

    def set_weather(self):
        self.action("weather")

    # ---------- loop ----------
    def tick(self):
        now = time.monotonic()
        if not self.game.attached():
            # Polling the process list is /proc-like work (~3.5 ms); once a second is plenty.
            if now >= self.attach_at:
                self.attach_at = now + 1.0
                if self.game.attach():
                    self.status.configure(text=f"Attached — PID {self.game.pid}, base 0x{self.game.base:X}", fg=GREEN)
                    self.log("attached to CarStealingGame.exe")
                    self.sync()
                    self.place_over_game()
                else:
                    self.status.configure(text="Waiting for CarStealingGame.exe…", fg=GOLD)
        else:
            handled = False
            if now >= self.pid_check_at:
                self.pid_check_at = now + 1.0
                pids = find_pids(PROC_NAME)
                best = best_game_pid(pids)
                if self.game.pid not in pids or (best and best != self.game.pid):
                    # launcher closed or handed off to the real game process
                    self.game.detach()
                    self.supplement_objs = []
                    self.supplement_at = 0.0
                    self.game_hwnd = None
                    if self.game.attach():
                        self.status.configure(text=f"Attached — PID {self.game.pid}, base 0x{self.game.base:X}", fg=GREEN)
                        self.log("attached to CarStealingGame.exe")
                        self.sync()
                        self.place_over_game()
                    else:
                        self.status.configure(text="Game closed — waiting for CarStealingGame.exe…", fg=GOLD)
                        self.log("game closed")
                    handled = True
            if not handled:
                if not self.game_hwnd or not user32.IsWindow(self.game_hwnd):
                    self.game_hwnd = None
                    self.place_over_game()
                if now - self.last_sync >= 0.5:
                    self.sync()
                if self.weapon_touched:
                    self.apply_weapon_flags()
                if self.var_stamina.get() or self.var_ability.get() or self.var_fastheal.get():
                    self.apply_player_cheats()
                if self.var_supplements.get():
                    self.apply_supplements()
                self.watch_action(now)
                self.watch_focus(now)
                self.poll_hotkeys()
                if self.shown:
                    self.update_alpha()
        self.root.after(60, self.tick)

    def sync(self):
        self.last_sync = time.monotonic()
        try:
            self.var_god.set(bool(self.game.read(GOD, "<B")))
            self.var_never.set(bool(self.game.read(NEVER, "<B")))
        except OSError:
            pass
        try:
            inv = self.game.inventory()
            if inv:
                flags = self.game.read_abs(inv + INV_FLAGS, "<B")
                if not self.weapon_touched & 1:
                    self.var_ammo.set(bool(flags & 1))
                if not self.weapon_touched & 2:
                    self.var_noreload.set(bool(flags & 2))
        except OSError:
            pass

    def watch_action(self, now):
        if not self.act_watch:
            return
        label, deadline = self.act_watch
        try:
            pending = self.game.read(ACT_PENDING, "<i")
        except OSError:
            self.act_watch = None
            return
        if pending == 1:
            if now > deadline:
                self.log(f"{label}: still running")
                self.act_watch = None
            return
        status = {2: "done", 3: "failed", 4: "timeout"}.get(pending, f"status {pending}")
        if label == "repair" and pending == 2:
            self.full_vehicle_health()
        self.log(f"{label} -> {status}")
        self.act_watch = None

    def on_close(self):
        self.game.detach()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def ensure_admin():
    if ctypes.windll.shell32.IsUserAnAdmin():
        return
    if getattr(sys, "frozen", False):
        exe, params = sys.executable, ""
    else:
        exe = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        params = f'"{os.path.abspath(__file__)}"'
    ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, APP_DIR, 1)
    sys.exit(0)


_INSTANCE_MUTEX = None


def ask_takeover():
    root = tk.Tk()
    root.withdraw()
    dlg = tk.Toplevel(root)
    dlg.title("CheatMenu")
    dlg.attributes("-topmost", True)
    dlg.resizable(False, False)
    dlg.configure(bg=BG)
    tk.Label(dlg, text="CheatMenu.exe is already running", bg=BG, fg=TEXT,
             font=("Segoe UI", 10, "bold")).pack(padx=18, pady=(14, 4))
    tk.Label(dlg, text="Force close it and start a new one, or cancel and keep the running one?",
             bg=BG, fg=DIM, font=("Segoe UI", 9)).pack(padx=18, pady=(0, 12))
    result = {"take": False}
    btns = tk.Frame(dlg, bg=BG)
    btns.pack(padx=18, pady=(0, 14))

    def pick(take):
        result["take"] = take
        dlg.destroy()

    tk.Button(btns, text="Force close & start new", command=lambda: pick(True),
              bg="#8a2b2b", fg=TEXT, activebackground="#a83535", activeforeground="#ffffff",
              relief="flat", bd=0, font=("Segoe UI", 9, "bold"), padx=10, pady=4,
              cursor="hand2").pack(side="left", padx=(0, 8))
    cancel_btn = tk.Button(btns, text="Cancel", command=lambda: pick(False),
                           bg="#232b38", fg=TEXT, activebackground="#33415a", activeforeground="#ffffff",
                           relief="flat", bd=0, font=("Segoe UI", 9), padx=10, pady=4,
                           cursor="hand2")
    cancel_btn.pack(side="left")
    dlg.protocol("WM_DELETE_WINDOW", lambda: pick(False))
    dlg.bind("<Escape>", lambda e: pick(False))
    dlg.update_idletasks()
    w, h = dlg.winfo_reqwidth(), dlg.winfo_reqheight()
    dlg.geometry(f"+{(dlg.winfo_screenwidth() - w) // 2}+{(dlg.winfo_screenheight() - h) // 2}")
    dlg.focus_force()
    cancel_btn.focus_set()
    root.wait_window(dlg)
    root.destroy()
    return result["take"]


def process_parent(pid):
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    if snap in (0, -1, None):
        return 0
    e = PROCESSENTRY32W()
    e.dwSize = ctypes.sizeof(PROCESSENTRY32W)
    parent = 0
    try:
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.th32ProcessID == pid:
                parent = e.th32ParentProcessID
                break
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return parent


def stop_other_overlays():
    me = k32.GetCurrentProcessId()
    skip = {me, process_parent(me)}
    for pid in find_pids("CheatMenu.exe"):
        if pid in skip:
            continue
        h = k32.OpenProcess(0x0001, False, pid)  # PROCESS_TERMINATE
        if h:
            k32.TerminateProcess(h, 1)
            k32.CloseHandle(h)
    for _ in range(30):
        if not [p for p in find_pids("CheatMenu.exe") if p not in skip]:
            return True
        time.sleep(0.1)
    return False


def single_instance():
    # Two overlays would each toggle their own shown/hidden state on the menu key.
    global _INSTANCE_MUTEX
    _INSTANCE_MUTEX = k32.CreateMutexW(None, False, "Local\\CSG-CheatMenu")
    if _INSTANCE_MUTEX is None:
        return False
    if ctypes.get_last_error() != 183:
        return True
    if not ask_takeover():
        return False
    if stop_other_overlays():
        return True
    user32.MessageBoxW(None, "Could not close the running CheatMenu.exe. Close it from Task Manager and try again.",
                       "CheatMenu", 0x10 | 0x40000)  # MB_ICONERROR | MB_TOPMOST
    return False


if __name__ == "__main__":
    ensure_admin()
    if not single_instance():
        sys.exit(0)
    Menu().run()
