"""
EzoGaming's SC-88Pro Toolkit - main GUI

This program is a small SysEx generator/sender for the Roland Sound Canvas
SC-88Pro.  The GUI is drawn with pygame using Roland-LCD style 9-slice
button/screen tiles in ``gui_resources/``.

What the program does, end to end:

1. The user picks an action from the top menu (Set EFX type, Send a System
   Reset, EQ Settings, Reverb / Chorus / Delay Settings, Write Text, ...).
2. The screen for that action lets the user tweak parameters with up/down
   buttons (or, for some screens, just press a fixed button).
3. The two bottom buttons "Copy SysEx" and "Send SysEx" turn the current
   state into one or more SysEx messages using ``sysex_generator``.
   * "Copy SysEx" writes the generated F0..F7 hex string to the clipboard
     via pyperclip.
   * "Send SysEx" sends the message over MIDI via mido, if a MIDI output
     port is available.

The whole program is intentionally a single pygame loop because that is how
the original prototype was written.  We just fix the cross-platform issues
(hard-coded Windows paths, hard-coded MIDI port name), guard against the
common index/range crashes, and add minimum implementations for the screens
that were stubs.
"""

import os
import math
import json
import sys

import pygame

# Optional dependencies.  The program must still start when MIDI hardware or
# clipboard support is unavailable (e.g. headless dev box, Linux without a
# system clipboard helper).
try:
    import mido
except Exception:  # pragma: no cover - mido is in requirements but optional at runtime
    mido = None

try:
    import pyperclip
except Exception:  # pragma: no cover
    pyperclip = None

import sysex_generator


# ---------------------------------------------------------------------------
# Paths & resources
# ---------------------------------------------------------------------------

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RES_DIR = os.path.join(BASE_DIR, "gui_resources")


def res(name):
    """Return absolute path to a file under ``gui_resources/``."""
    return os.path.join(RES_DIR, name)


def pick_font(size):
    """Return a pygame Font, falling back to the default font when the
    Windows-only MS Gothic font is not available."""
    candidates = []
    if sys.platform.startswith("win"):
        candidates.append(r"C:\Windows\Fonts\msgothic.ttc")
    # Common Linux/macOS fallbacks
    candidates += [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        "/Library/Fonts/Arial.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for path in candidates:
        if os.path.exists(path):
            try:
                return pygame.font.Font(path, size)
            except Exception:
                pass
    return pygame.font.Font(None, size)


# ---------------------------------------------------------------------------
# MIDI output - opened lazily and safely
# ---------------------------------------------------------------------------

def open_midi_output():
    """Try to open a MIDI output port.  Returns ``None`` if mido is not
    installed or no MIDI device is available.  Never raises."""
    if mido is None:
        print("[midi] mido not available; SysEx 'Send' disabled.")
        return None
    try:
        names = mido.get_output_names()
    except Exception as e:
        print("[midi] cannot enumerate output ports: %s" % e)
        return None
    if not names:
        print("[midi] no MIDI output ports found; SysEx 'Send' disabled.")
        return None
    # Prefer a port whose name looks like a USB MIDI interface or SC-88Pro
    preferred = None
    for n in names:
        low = n.lower()
        if "sc-88" in low or "usb midi" in low or "roland" in low:
            preferred = n
            break
    chosen = preferred or names[0]
    try:
        port = mido.open_output(chosen)
        print("[midi] opened MIDI output: %s" % chosen)
        return port
    except Exception as e:
        print("[midi] failed to open '%s': %s" % (chosen, e))
        return None


def copy_to_clipboard(text):
    """Copy text to the clipboard; never raises."""
    if pyperclip is None:
        print("[clip] pyperclip unavailable; SysEx not copied. Output below:\n%s" % text)
        return
    try:
        pyperclip.copy(text)
    except Exception as e:
        print("[clip] copy failed: %s\nText was:\n%s" % (e, text))


# ---------------------------------------------------------------------------
# pygame setup
# ---------------------------------------------------------------------------

outport = open_midi_output()

pygame.init()

awesomeWindowWidth = 1000
awesomeWindowHeight = 480

screen = pygame.display.set_mode((awesomeWindowWidth, awesomeWindowHeight))
pygame.display.set_caption("EzoGaming's SC-88Pro Toolkit")
try:
    pygame.scrap.init()
except Exception:
    # scrap is unavailable on some platforms; we already have pyperclip
    pass
clock = pygame.time.Clock()
running = True

buttonLeftImg = pygame.image.load(res("button_left.png"))
buttonMidImg = pygame.image.load(res("button_middle.png"))
buttonRightImg = pygame.image.load(res("button_right.png"))

ButtonFont = pick_font(14)
SmallFont = pick_font(12)

screenNWImg = pygame.image.load(res("screen_NW.png"))
screenNImg = pygame.image.load(res("screen_N.png"))
screenNEImg = pygame.image.load(res("screen_NE.png"))
screenEImg = pygame.image.load(res("screen_E.png"))
screenSEImg = pygame.image.load(res("screen_SE.png"))
screenSImg = pygame.image.load(res("screen_S.png"))
screenSWImg = pygame.image.load(res("screen_SW.png"))
screenWImg = pygame.image.load(res("screen_W.png"))

buttonNWImg = pygame.image.load(res("button_NW.png"))
buttonNImg = pygame.image.load(res("button_N.png"))
buttonNEImg = pygame.image.load(res("button_NE.png"))
buttonEImg = pygame.image.load(res("button_E.png"))
buttonSEImg = pygame.image.load(res("button_SE.png"))
buttonSImg = pygame.image.load(res("button_S.png"))
buttonSWImg = pygame.image.load(res("button_SW.png"))
buttonWImg = pygame.image.load(res("button_W.png"))

buttons = [
    "Turn on EFX",
    "Set the EFX type",
    "EQ Settings",
    "Send a System Reset",
    "Adjust global values",
    "System Parameters",
    "Reverb Settings",
    "Delay Settings",
    "Chorus Settings",
    "Draw on the LCD",
    "Write Text",
    "Part Parameters",
    "Scale Tuning",
]

with open(os.path.join(BASE_DIR, "efx.json"), "r") as f:
    efxtypes = json.load(f)

alphabet = (
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    "-=!@#$%^&*()_+~`{}|[]\\:\";'<>?,./ "
)

rolandFont = pygame.image.load(res("RolandFontBG.png"))


def update_fps():
    fps = str(int(clock.get_fps())) + " FPS"
    return ButtonFont.render(fps, True, pygame.Color("coral"))


def renderRolandText(x, y, text):
    """Draw a string using the Roland LCD bitmap font."""
    for _i in range(len(text)):
        chn = int(ord(text[_i]))
        char = pygame.Surface((5, 7))
        char.blit(rolandFont, (0, 0), (5 * (chn % 16), 7 * math.floor(chn / 16), 5, 7))
        char = pygame.transform.scale(char, (10, 14))
        screen.blit(char, (x + (11 * _i), y))


def renderButton(x, y, width, text):
    screen.blit(buttonLeftImg, (x, y))
    for _i in range(width - 6):
        screen.blit(buttonMidImg, (x + 3 + _i, y))
    screen.blit(buttonRightImg, (x + width - 3, y))
    img = ButtonFont.render(text, False, "#ffffff")
    textSize = 0
    for _i in text:
        if _i in alphabet:
            textSize += 7
        else:
            textSize += 14
    screen.blit(img, (x + (width / 2) - (textSize / 2) + 1, y + 5))
    clicked = False
    if newMouse[0] and newMouse[0] != oldMouse[0]:
        mx, my = pygame.mouse.get_pos()
        if x <= mx <= x + width and y <= my <= y + 28:
            clicked = True
    return clicked


def renderButtonBetter(x, y, width, height, text):
    pygame.draw.rect(screen, "#444444", (x + 2, y + 2, width - 4, height - 4))
    screen.blit(buttonNWImg, (x, y))
    for _i in range(round(width) - 4):
        screen.blit(buttonNImg, (x + 2 + _i, y))
    screen.blit(buttonNEImg, (x + width - 1, y))
    for _i in range(round(height) - 5):
        screen.blit(buttonWImg, (x, y + 2 + _i))
        screen.blit(buttonEImg, (x + width - 2, y + 2 + _i))
    screen.blit(buttonSWImg, (x, y + height - 3))
    for _i in range(round(width) - 6):
        screen.blit(buttonSImg, (x + 3 + _i, y + height - 3))
    screen.blit(buttonSEImg, (x + width - 3, y + height - 3))

    clicked = False
    if newMouse[0] and newMouse[0] != oldMouse[0]:
        mx, my = pygame.mouse.get_pos()
        if x <= mx <= x + width and y <= my <= y + height:
            clicked = True
    return clicked


def renderScreen(x, y, width, height):
    pygame.draw.rect(screen, "#FF6A00", (x, y, width, height))
    screen.blit(screenNWImg, (x, y))
    for _i in range(round(width) - 6):
        screen.blit(screenNImg, (x + 3 + _i, y))
    screen.blit(screenNEImg, (x + width - 3, y))
    for _i in range(round(height) - 6):
        screen.blit(screenWImg, (x, y + 3 + _i))
        screen.blit(screenEImg, (x + width - 3, y + 3 + _i))
    screen.blit(screenSWImg, (x, y + height - 3))
    for _i in range(round(width) - 6):
        screen.blit(screenSImg, (x + 3 + _i, y + height - 3))
    screen.blit(screenSEImg, (x + width - 3, y + height - 3))
    return False


def safe_send(sysex_bytes):
    """Send a SysEx message if a port is open.  ``sysex_bytes`` is the
    decimal list returned by sysex_generator with ``mido_event=True`` (it
    does not include the F0/F7 framing — mido adds those)."""
    if outport is None or mido is None:
        return
    try:
        outport.send(mido.Message("sysex", data=sysex_bytes))
    except Exception as e:
        print("[midi] send failed: %s" % e)


# ---------------------------------------------------------------------------
# Main loop state
# ---------------------------------------------------------------------------

oldMouse = pygame.mouse.get_pressed()
screener = "mainmenu"  # which sub-screen is active
efxtype = 1            # currently selected EFX index into efxtypes['efx']
efxChange = True       # set True to (re)load default params for current efxtype
efxParams = []         # mutable copy of the current EFX's parameter list

send = ""              # which system reset was last selected (GM/GS/88)

# State for various screens
efx_on_states = [False] * 16      # parts 1..16 EFX send on/off
efx_on_part = 0                   # currently selected part for EFX On/Off

eq_params = {                     # global EQ
    "low_freq": 0,   # 0=200Hz, 1=400Hz
    "low_gain": 12,  # 0..24, 12 = 0dB
    "hi_freq": 0,    # 0=3kHz, 1=6kHz
    "hi_gain": 12,
}

reverb_params = {
    "macro": 4,       # 0..7 (Room1..Pan Dly)
    "character": 4,   # 0..7
    "pre_lpf": 0,     # 0..7
    "level": 64,      # 0..127
    "time": 64,       # 0..127
    "delay_fb": 0,    # 0..127
}

chorus_params = {
    "macro": 2,       # 0..7
    "pre_lpf": 0,
    "level": 64,
    "feedback": 8,
    "delay": 80,
    "rate": 3,
    "depth": 19,
    "send_to_reverb": 0,
    "send_to_delay": 0,
}

delay_params = {
    "macro": 0,         # 0..9
    "pre_lpf": 0,
    "time_center": 61,  # ~340ms default
    "time_ratio_l": 4,
    "time_ratio_r": 4,
    "level_c": 127,
    "level_l": 127,
    "level_r": 127,
    "level": 64,
    "feedback": 80,
    "send_to_reverb": 0,
}

text_buffer = "SC-88Pro"  # text to display on the SC-88Pro LCD (up to 32 chars)
text_cursor = len(text_buffer)


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

while running:
    if efxChange:
        # Initialize defaults for selected EFX; guard against out-of-range types.
        efxtype = max(0, min(efxtype, len(efxtypes["efx"]) - 1))
        efxParams = []
        for i in efxtypes["efx"][efxtype]["params"]:
            efxParams.append([i[0], i[1], i[2]])
        efxChange = False

    newMouse = pygame.mouse.get_pressed()
    keys_pressed_this_frame = []

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        elif event.type == pygame.KEYDOWN:
            keys_pressed_this_frame.append(event)

    screen.fill("#333333")
    screen.blit(update_fps(), (10, 0))

    # -------------------- Top main-menu buttons --------------------
    buttoncolumns = 3
    buttonwidth = 150
    buttonpaddingx = 8
    buttonpaddingy = 4
    totalbuttonwidth = (buttonwidth + buttonpaddingx) * buttoncolumns
    totalbuttonheight = (28 + buttonpaddingy) * math.ceil(len(buttons) / buttoncolumns)
    buttongroupx = (awesomeWindowWidth / 2) - (totalbuttonwidth / 2)
    buttongroupy = (awesomeWindowHeight / 4) - (totalbuttonheight / 2)

    for i in range(len(buttons)):
        bx = buttongroupx + ((buttonwidth + buttonpaddingx) * (i % buttoncolumns))
        by = buttongroupy + ((28 + buttonpaddingy) * math.floor(i / buttoncolumns))
        if renderButton(bx, by, buttonwidth, buttons[i]):
            screener = [
                "efx", "efxtype", "eq", "sysreset", "global", "sysparam",
                "reverb", "delay", "chorus", "lcd", "text", "partparam",
                "scaletuning",
            ][i]

    willSend = False
    willSendLite = False
    willGenerate = False
    doingStuff = False
    changed = -1
    toCopy = ""  # accumulated text for the clipboard

    # -------------------- Screen: Set EFX type --------------------
    if screener == "efxtype":
        buttoncolumns = 4
        buttonwidth = 180
        buttonheight = 20
        buttonpaddingx = 64
        buttonpaddingy = 4
        totalbuttonwidth = (buttonwidth + buttonpaddingx) * buttoncolumns
        totalbuttonheight = (28 + buttonpaddingy) * math.ceil(len(buttons) / buttoncolumns)
        buttongroupx = (awesomeWindowWidth / 2) - (totalbuttonwidth / 2)
        buttongroupy = (awesomeWindowHeight / 4) - (totalbuttonheight / 2) + (awesomeWindowHeight / 2)

        for i in range(len(efxParams)):
            _x = buttongroupx + ((buttonwidth + buttonpaddingx) * (i % buttoncolumns))
            _y = buttongroupy + ((buttonheight + buttonpaddingy) * math.floor(i / buttoncolumns))
            renderScreen(_x, _y, buttonwidth, buttonheight)
            renderScreen(_x + 182, _y, 40, buttonheight)
            upClicked = renderButtonBetter(_x + 184 + 40, _y, 20, buttonheight / 2, "")
            downClicked = renderButtonBetter(_x + 184 + 40, _y + buttonheight / 2 + 1, 20, buttonheight / 2, "")
            if upClicked:
                efxParams[i][1] += 1
                willSendLite = True
                changed = i
                doingStuff = True
            if downClicked:
                efxParams[i][1] -= 1
                willSendLite = True
                changed = i
                doingStuff = True
            efxParams[i][1] = efxParams[i][1] % 128

            shownValue = str(efxParams[i][1])
            vals = efxParams[i][2]

            if isinstance(vals, str):
                if vals == "":
                    shownValue = ""
                elif vals == "-12.12":
                    labels = []
                    for n in range(-12, 13):
                        sign = "+" if n > 0 else ("-" if n < 0 else "`")
                        labels.append("%s%2d" % (sign, abs(n)))
                    vals = labels
                elif vals == "-50.50":
                    labels = []
                    for n in range(-50, 51):
                        sign = "+" if n > 0 else ("-" if n < 0 else "`")
                        labels.append("%s%2d" % (sign, abs(n)))
                    vals = labels
                elif vals == "-64.63":
                    labels = []
                    for n in range(-64, 64):
                        sign = "+" if n > 0 else ("-" if n < 0 else "`")
                        labels.append("%s%2d" % (sign, abs(n)))
                    vals = labels
                elif vals == "-180.180":
                    # Stored as 0..127; map to -180..+180 degrees
                    n = efxParams[i][1]
                    deg = int(round((n - 64) * (180.0 / 63.0)))
                    shownValue = "%+4d" % deg
                elif vals == "LCR":
                    vals = []
                    for num in range(-63, 0):
                        vals.append("L%2d" % abs(num))
                    vals.append("C 0")
                    for num in range(1, 64):
                        vals.append("R%2d" % num)
                elif vals == "Balance":
                    n = efxParams[i][1]
                    if n < 64:
                        shownValue = "D>%2d" % (64 - n)
                    elif n == 64:
                        shownValue = "D=E"
                    else:
                        shownValue = "D<%2d" % (n - 64)
                # "0.127" / "0.7" / "0.15" / "0.6" / "0.8" -> raw number is fine

            if isinstance(vals, list):
                idx = efxParams[i][1]
                if 0 <= idx < len(vals):
                    shownValue = str(vals[idx])
                else:
                    shownValue = "---"

            text = efxParams[i][0] + ": " + shownValue
            renderRolandText(_x + 3, _y + 3, text)

        # EFX-type name selector
        drap = 16 * 11
        renderScreen((awesomeWindowWidth / 2) - (drap / 2), 260, drap, buttonheight)
        renderRolandText((awesomeWindowWidth / 2) - (drap / 2) + 3, 260 + 3,
                         efxtypes["efx"][efxtype]["name"])
        upClicked = renderButtonBetter((awesomeWindowWidth / 2) - (drap / 2) + drap, 260, 20, buttonheight / 2, "")
        downClicked = renderButtonBetter((awesomeWindowWidth / 2) - (drap / 2) + drap, 271, 20, buttonheight / 2, "")
        if upClicked:
            efxtype = (efxtype + 1) % len(efxtypes["efx"])
            efxChange = True
        if downClicked:
            efxtype = (efxtype - 1) % len(efxtypes["efx"])
            efxChange = True

    # -------------------- Screen: System Reset --------------------
    if screener == "sysreset":
        buttoncolumns = 3
        buttonwidth = 150
        buttonheight = 20
        buttonpaddingx = 8
        buttonpaddingy = 4
        totalbuttonwidth = (buttonwidth + buttonpaddingx) * buttoncolumns
        totalbuttonheight = (28 + buttonpaddingy) * math.ceil(len(buttons) / buttoncolumns)
        buttongroupx = (awesomeWindowWidth / 2) - (totalbuttonwidth / 2)
        buttongroupy = (awesomeWindowHeight / 4) + (totalbuttonheight / 2) + 100
        sysbuttons = ["GM Reset", "GS Reset", "SC-88 Reset"]
        for i in range(len(sysbuttons)):
            btx = buttongroupx + ((buttonwidth + buttonpaddingx) * (i % buttoncolumns))
            bty = buttongroupy + ((28 + buttonpaddingy) * math.floor(i / buttoncolumns))
            if renderButton(btx, bty, buttonwidth, sysbuttons[i]):
                if i == 0:
                    send = "GM"
                elif i == 1:
                    send = "GS"
                elif i == 2:
                    send = "88"
        drap = 16 * 11
        renderScreen((awesomeWindowWidth / 2) - (drap / 2), 360, drap, buttonheight)
        renderRolandText((awesomeWindowWidth / 2) - (drap / 2) + 3, 360 + 3, send + " Reset")

    # -------------------- Screen: EFX On/Off (per part 1..16) --------------------
    if screener == "efx":
        renderScreen((awesomeWindowWidth / 2) - 90, 250, 180, 22)
        renderRolandText((awesomeWindowWidth / 2) - 87, 253,
                         "Part %2d EFX %s" % (efx_on_part + 1, "ON " if efx_on_states[efx_on_part] else "OFF"))
        if renderButtonBetter((awesomeWindowWidth / 2) - 130, 250, 30, 22, ""):
            efx_on_part = (efx_on_part - 1) % 16
        if renderButtonBetter((awesomeWindowWidth / 2) + 100, 250, 30, 22, ""):
            efx_on_part = (efx_on_part + 1) % 16
        if renderButton((awesomeWindowWidth / 2) - 70, 290, 140, "Toggle ON/OFF"):
            efx_on_states[efx_on_part] = not efx_on_states[efx_on_part]

    # -------------------- Screen: EQ Settings --------------------
    if screener == "eq":
        labels_freq_low = ["200Hz", "400Hz"]
        labels_freq_hi = ["3kHz", "6kHz"]
        rows = [
            ("Low Freq", "low_freq", labels_freq_low, 0, len(labels_freq_low) - 1),
            ("Low Gain", "low_gain", None, 0, 24),
            ("Hi Freq",  "hi_freq",  labels_freq_hi, 0, len(labels_freq_hi) - 1),
            ("Hi Gain",  "hi_gain",  None, 0, 24),
        ]
        base_y = 230
        for ri, (label, key, vals, vmin, vmax) in enumerate(rows):
            y = base_y + ri * 28
            renderScreen((awesomeWindowWidth / 2) - 140, y, 220, 22)
            if vals is None:
                shown = "%+d dB" % (eq_params[key] - 12)
            else:
                shown = vals[eq_params[key]]
            renderRolandText((awesomeWindowWidth / 2) - 137, y + 3, "%-10s %s" % (label, shown))
            if renderButtonBetter((awesomeWindowWidth / 2) + 82, y, 22, 11, ""):
                eq_params[key] = min(vmax, eq_params[key] + 1)
            if renderButtonBetter((awesomeWindowWidth / 2) + 82, y + 12, 22, 10, ""):
                eq_params[key] = max(vmin, eq_params[key] - 1)

    # -------------------- Screen: Reverb Settings --------------------
    if screener == "reverb":
        macros = ["Room 1", "Room 2", "Room 3", "Hall 1", "Hall 2", "Plate", "Delay", "Pan Dly"]
        rows = [
            ("Macro",     "macro",     macros, 0, 7),
            ("Character", "character", None,   0, 7),
            ("Pre LPF",   "pre_lpf",   None,   0, 7),
            ("Level",     "level",     None,   0, 127),
            ("Time",      "time",      None,   0, 127),
            ("Delay Fb",  "delay_fb",  None,   0, 127),
        ]
        base_y = 220
        for ri, (label, key, vals, vmin, vmax) in enumerate(rows):
            y = base_y + ri * 26
            renderScreen((awesomeWindowWidth / 2) - 140, y, 220, 22)
            shown = vals[reverb_params[key]] if vals else str(reverb_params[key])
            renderRolandText((awesomeWindowWidth / 2) - 137, y + 3, "%-10s %s" % (label, shown))
            if renderButtonBetter((awesomeWindowWidth / 2) + 82, y, 22, 11, ""):
                reverb_params[key] = min(vmax, reverb_params[key] + 1)
            if renderButtonBetter((awesomeWindowWidth / 2) + 82, y + 12, 22, 10, ""):
                reverb_params[key] = max(vmin, reverb_params[key] - 1)

    # -------------------- Screen: Chorus Settings --------------------
    if screener == "chorus":
        macros = ["Chorus 1", "Chorus 2", "Chorus 3", "Chorus 4",
                  "Feedback", "Flanger", "Short Dly", "Short Dly Fb"]
        rows = [
            ("Macro",    "macro",    macros, 0, 7),
            ("Pre LPF",  "pre_lpf",  None,   0, 7),
            ("Level",    "level",    None,   0, 127),
            ("Feedback", "feedback", None,   0, 127),
            ("Delay",    "delay",    None,   0, 127),
            ("Rate",     "rate",     None,   0, 127),
            ("Depth",    "depth",    None,   0, 127),
            ("Snd>Rev",  "send_to_reverb", None, 0, 127),
            ("Snd>Dly",  "send_to_delay",  None, 0, 127),
        ]
        base_y = 200
        for ri, (label, key, vals, vmin, vmax) in enumerate(rows):
            y = base_y + ri * 22
            renderScreen((awesomeWindowWidth / 2) - 140, y, 220, 18)
            shown = vals[chorus_params[key]] if vals else str(chorus_params[key])
            renderRolandText((awesomeWindowWidth / 2) - 137, y + 2, "%-10s %s" % (label, shown))
            if renderButtonBetter((awesomeWindowWidth / 2) + 82, y, 22, 9, ""):
                chorus_params[key] = min(vmax, chorus_params[key] + 1)
            if renderButtonBetter((awesomeWindowWidth / 2) + 82, y + 10, 22, 8, ""):
                chorus_params[key] = max(vmin, chorus_params[key] - 1)

    # -------------------- Screen: Delay Settings --------------------
    if screener == "delay":
        macros = ["Delay 1", "Delay 2", "Delay 3", "Delay 4",
                  "Pan Dly 1", "Pan Dly 2", "Pan Dly 3", "Pan Dly 4",
                  "Dly>Rev", "Pan Repeat"]
        rows = [
            ("Macro",       "macro",       macros, 0, 9),
            ("Pre LPF",     "pre_lpf",     None,   0, 7),
            ("Time C",      "time_center", None,   0, 127),
            ("TimeRatioL",  "time_ratio_l", None,  0, 120),
            ("TimeRatioR",  "time_ratio_r", None,  0, 120),
            ("Level C",     "level_c",     None,   0, 127),
            ("Level L",     "level_l",     None,   0, 127),
            ("Level R",     "level_r",     None,   0, 127),
            ("Level",       "level",       None,   0, 127),
            ("Feedback",    "feedback",    None,   0, 127),
            ("Snd>Rev",     "send_to_reverb", None, 0, 127),
        ]
        base_y = 180
        for ri, (label, key, vals, vmin, vmax) in enumerate(rows):
            y = base_y + ri * 20
            renderScreen((awesomeWindowWidth / 2) - 140, y, 220, 16)
            shown = vals[delay_params[key]] if vals else str(delay_params[key])
            renderRolandText((awesomeWindowWidth / 2) - 137, y + 1, "%-10s %s" % (label, shown))
            if renderButtonBetter((awesomeWindowWidth / 2) + 82, y, 22, 8, ""):
                delay_params[key] = min(vmax, delay_params[key] + 1)
            if renderButtonBetter((awesomeWindowWidth / 2) + 82, y + 9, 22, 7, ""):
                delay_params[key] = max(vmin, delay_params[key] - 1)

    # -------------------- Screen: Write Text (LCD display) --------------------
    if screener == "text":
        renderScreen((awesomeWindowWidth / 2) - 180, 250, 360, 22)
        renderRolandText((awesomeWindowWidth / 2) - 177, 253, text_buffer[:32])
        renderRolandText((awesomeWindowWidth / 2) - 180, 280,
                         "Type to edit. Backspace=del.  ESC=clear.")
        # process key events captured this frame
        for ev in keys_pressed_this_frame:
            if ev.key == pygame.K_BACKSPACE:
                text_buffer = text_buffer[:-1]
            elif ev.key == pygame.K_ESCAPE:
                text_buffer = ""
            else:
                ch = ev.unicode
                if ch and 32 <= ord(ch) < 127 and len(text_buffer) < 32:
                    text_buffer += ch

    # -------------------- Bottom action buttons --------------------
    btn_cols = 2
    btn_w = 180
    btn_pad = 4
    total_w = (btn_w + btn_pad) * btn_cols
    bx0 = (awesomeWindowWidth / 2) - (total_w / 2)
    by0 = 430
    btns = ["Copy SysEx", "Send SysEx"]
    for i, lbl in enumerate(btns):
        if renderButton(bx0 + ((btn_w + btn_pad) * i), by0, btn_w, lbl):
            if lbl == "Copy SysEx":
                willGenerate = True
                doingStuff = True
            else:
                willSend = True
                doingStuff = True

    # =========================================================================
    # SysEx generation / sending - dispatched by current screen
    # =========================================================================

    def gen(addr, data):
        """Helper: build a hex string SysEx for the clipboard."""
        return sysex_generator.generate_sysex(addr, data, False)

    def send_msg(addr, data):
        """Helper: build & send a decimal-bytes SysEx via mido."""
        msg = sysex_generator.generate_sysex(addr, data, True)
        # mido's 'sysex' Message excludes F0/F7 in its .data field.  Our
        # generator returns the full Roland body without the F0/F7 frame
        # when mido_event=True, so we can pass it straight through.
        safe_send(msg)

    if screener == "sysreset" and doingStuff and send:
        if send == "GS":
            # F0 41 10 42 12 40 00 7F 00 41 F7
            if willSend:
                send_msg(["40", "00", "7F"], ["00"])
            if willGenerate:
                toCopy = "GS Reset:\r\n" + gen(["40", "00", "7F"], ["00"])
        elif send == "88":
            # F0 41 10 42 12 00 00 7F 00 01 F7  - SC-88 (System Mode Set 1)
            if willSend:
                send_msg(["00", "00", "7F"], ["00"])
            if willGenerate:
                toCopy = "SC-88 Reset:\r\n" + gen(["00", "00", "7F"], ["00"])
        elif send == "GM":
            # GM On: Universal Non-Realtime: F0 7E 7F 09 01 F7
            gm_on = [0x7E, 0x7F, 0x09, 0x01]
            if willSend and outport is not None and mido is not None:
                try:
                    outport.send(mido.Message("sysex", data=gm_on))
                except Exception as e:
                    print("[midi] GM On send failed: %s" % e)
            if willGenerate:
                toCopy = "GM On:\r\nF0 7E 7F 09 01 F7"
        if willGenerate and toCopy:
            copy_to_clipboard(toCopy)

    if screener == "efxtype" and doingStuff:
        h1 = efxtypes["efx"][efxtype]["hex"][0:2]
        h2 = efxtypes["efx"][efxtype]["hex"][2:4]
        toCopy = "Set EFX Type: %s\r\n" % efxtypes["efx"][efxtype]["name"]
        if willSend:
            send_msg(["40", "03", "00"], [h1, h2])
        if willGenerate:
            toCopy += gen(["40", "03", "00"], [h1, h2])
        # parameters 1..20 at 40 03 03 .. 40 03 16
        for i in range(min(20, len(efxParams))):
            name_i = efxParams[i][0]
            value_i = efxParams[i][1]
            kind_i = efxParams[i][2]
            if name_i == "":
                continue  # unused parameter slot
            toSend = value_i
            if kind_i == "-12.12":
                toSend = (value_i + 52) % 128  # offset 52 == 0 dB
            addr_i = ["40", "03", format(3 + i, "x").zfill(2)]
            data_i = [format(toSend, "x").zfill(2)]
            if willSend:
                send_msg(addr_i, data_i)
            elif willSendLite and changed == i:
                send_msg(addr_i, data_i)
            if willGenerate:
                toCopy += "\n\nSet EFX Parameter #%d (%s) to %d:\r\n%s" % (i, name_i, value_i, gen(addr_i, data_i))
        if willGenerate:
            copy_to_clipboard(toCopy)

    if screener == "efx" and doingStuff:
        # Per-part EFX send switch lives at 40 4x 22 (x=1..F for parts 1..15)
        # and 40 40 22 reserved.  We use 40 (4n) 22 with n = part index 1..16.
        part_idx = efx_on_part
        # Roland uses block 40 4n where n maps to parts (1..16); part 10 = 0x4A
        n_hex = format(0x41 + part_idx, "x").zfill(2).upper()
        addr_i = ["40", n_hex, "22"]
        data_i = ["01" if efx_on_states[part_idx] else "00"]
        toCopy = "EFX %s for Part %d:\r\n" % (
            "ON" if efx_on_states[part_idx] else "OFF", part_idx + 1)
        if willSend:
            send_msg(addr_i, data_i)
        if willGenerate:
            toCopy += gen(addr_i, data_i)
            copy_to_clipboard(toCopy)

    if screener == "eq" and doingStuff:
        # EQ block: 40 02 00..03
        eq_addrs_data = [
            (["40", "02", "00"], [format(eq_params["low_freq"], "x").zfill(2)]),
            (["40", "02", "01"], [format(eq_params["low_gain"], "x").zfill(2)]),
            (["40", "02", "02"], [format(eq_params["hi_freq"], "x").zfill(2)]),
            (["40", "02", "03"], [format(eq_params["hi_gain"], "x").zfill(2)]),
        ]
        toCopy = "EQ Settings:\r\n"
        for addr_i, data_i in eq_addrs_data:
            if willSend:
                send_msg(addr_i, data_i)
            if willGenerate:
                toCopy += gen(addr_i, data_i) + "\r\n"
        if willGenerate:
            copy_to_clipboard(toCopy)

    if screener == "reverb" and doingStuff:
        # Reverb block: 40 01 30..35  (Macro, Character, Pre-LPF, Level, Time, Delay Fb)
        rev_pairs = [
            (["40", "01", "30"], reverb_params["macro"]),
            (["40", "01", "31"], reverb_params["character"]),
            (["40", "01", "32"], reverb_params["pre_lpf"]),
            (["40", "01", "33"], reverb_params["level"]),
            (["40", "01", "34"], reverb_params["time"]),
            (["40", "01", "35"], reverb_params["delay_fb"]),
        ]
        toCopy = "Reverb Settings:\r\n"
        for addr_i, val in rev_pairs:
            data_i = [format(val, "x").zfill(2)]
            if willSend:
                send_msg(addr_i, data_i)
            if willGenerate:
                toCopy += gen(addr_i, data_i) + "\r\n"
        if willGenerate:
            copy_to_clipboard(toCopy)

    if screener == "chorus" and doingStuff:
        # Chorus block: 40 01 38..40
        cho_pairs = [
            (["40", "01", "38"], chorus_params["macro"]),
            (["40", "01", "39"], chorus_params["pre_lpf"]),
            (["40", "01", "3A"], chorus_params["level"]),
            (["40", "01", "3B"], chorus_params["feedback"]),
            (["40", "01", "3C"], chorus_params["delay"]),
            (["40", "01", "3D"], chorus_params["rate"]),
            (["40", "01", "3E"], chorus_params["depth"]),
            (["40", "01", "3F"], chorus_params["send_to_reverb"]),
            (["40", "01", "40"], chorus_params["send_to_delay"]),
        ]
        toCopy = "Chorus Settings:\r\n"
        for addr_i, val in cho_pairs:
            data_i = [format(val, "x").zfill(2)]
            if willSend:
                send_msg(addr_i, data_i)
            if willGenerate:
                toCopy += gen(addr_i, data_i) + "\r\n"
        if willGenerate:
            copy_to_clipboard(toCopy)

    if screener == "delay" and doingStuff:
        # Delay block: addresses defined in sysex_generator.addresses
        dly_pairs = [
            (["40", "01", "50"], delay_params["macro"]),
            (["40", "01", "51"], delay_params["pre_lpf"]),
            (["40", "01", "52"], delay_params["time_center"]),
            (["40", "01", "53"], delay_params["time_ratio_l"]),
            (["40", "01", "54"], delay_params["time_ratio_r"]),
            (["40", "01", "55"], delay_params["level_c"]),
            (["40", "01", "56"], delay_params["level_l"]),
            (["40", "01", "57"], delay_params["level_r"]),
            (["40", "01", "58"], delay_params["level"]),
            (["40", "01", "59"], delay_params["feedback"]),
            (["40", "01", "5A"], delay_params["send_to_reverb"]),
        ]
        toCopy = "Delay Settings:\r\n"
        for addr_i, val in dly_pairs:
            data_i = [format(val, "x").zfill(2)]
            if willSend:
                send_msg(addr_i, data_i)
            if willGenerate:
                toCopy += gen(addr_i, data_i) + "\r\n"
        if willGenerate:
            copy_to_clipboard(toCopy)

    if screener == "text" and doingStuff:
        # SC-88Pro "Display Letter" SysEx: 10 00 00 + ASCII bytes
        # Address: 10 00 00, data = up to 32 ASCII bytes.
        data_bytes = []
        for ch in text_buffer[:32]:
            v = ord(ch) & 0x7F
            data_bytes.append(format(v, "x").zfill(2))
        addr_i = ["10", "00", "00"]
        if willSend:
            send_msg(addr_i, data_bytes)
        if willGenerate:
            toCopy = "Display Letter '%s':\r\n%s" % (text_buffer, gen(addr_i, data_bytes))
            copy_to_clipboard(toCopy)

    # flip() the display to put your work on screen
    pygame.display.flip()
    oldMouse = newMouse
    clock.tick(60)

pygame.quit()
