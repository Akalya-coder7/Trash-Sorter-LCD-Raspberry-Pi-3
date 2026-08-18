#!/usr/bin/env python3
import tkinter as tk
import time
import math
import random

# Try to import smbus but continue gracefully if not available (useful for testing)
try:
    import smbus
    BUS_AVAILABLE = True
except Exception:
    smbus = None
    BUS_AVAILABLE = False

# ---------- ADC (PCF8591) SETUP ----------
PCF8591_ADDRESS = 0x48
CHANNEL = 0

def open_bus():
    if not BUS_AVAILABLE:
        return None
    try:
        return smbus.SMBus(1)
    except Exception:
        return None

bus = open_bus()

def read_channel_safe(channel=0):
    # Reads scaled value 0..~1020 or returns None on error
    if bus is None:
        return None
    try:
        bus.write_byte(PCF8591_ADDRESS, 0x40 | channel)
        # first read after switching channel is stale
        _ = bus.read_byte(PCF8591_ADDRESS)
        raw = bus.read_byte(PCF8591_ADDRESS)  # 0..255
        return raw * 4
    except Exception:
        return None

# ---------- CONFIG ----------
WET_THRESHOLD = 800      # <=800 = wet
UPDATE_INTERVAL_MS = 400  # ms between frames (smoother)
HISTORY_LEN = 60
GAUGE_MIN, GAUGE_MAX = 0, 1020

# ---------- TK SETUP ----------
root = tk.Tk()
root.title("Trash Sorter")
root.attributes('-fullscreen', True)
root.configure(bg='black')
root.bind("<Escape>", lambda e: root.attributes('-fullscreen', False))

# Canvas frame
frame = tk.Frame(root, bg='black')
frame.pack(fill='both', expand=True)
canvas = tk.Canvas(frame, bg='black', highlightthickness=0)
canvas.pack(fill='both', expand=True)

# State
history = [None] * HISTORY_LEN
display_value = 0.0
confetti = []
last_good = None

# Helpers
def lerp(a, b, t): return a + (b - a) * t

def interp_color(t):
    t = max(0.0, min(1.0, t))
    if t < 0.5:
        p = t / 0.5
        r = int(220 + (240 - 220) * p)
        g = int(64 + (190 - 64) * p)
        b = int(64 + (60 - 64) * p)
    else:
        p = (t - 0.5) / 0.5
        r = int(240 + (60 - 240) * p)
        g = int(190 + (180 - 190) * p)
        b = int(60 + (90 - 60) * p)
    return f'#{r:02x}{g:02x}{b:02x}'

def spawn_confetti(cx, top, n=40):
    for _ in range(n):
        confetti.append({
            'x': cx + random.randint(-80, 80),
            'y': top + random.randint(-10, 10),
            'vx': random.uniform(-2.5, 2.5),
            'vy': random.uniform(-6.0, -1.5),
            'ay': 0.18,
            'life': random.uniform(1.0, 2.0),
            'age': 0.0,
            'r': random.randint(3, 7),
            'color': random.choice(['#ff66cc', '#66ff99', '#66bbff', '#ffd166', '#ff8c66'])
        })

def update_confetti(dt=0.04):
    keep = []
    w = max(100, canvas.winfo_width())
    h = max(100, canvas.winfo_height())
    for p in confetti:
        p['vx'] += 0
        p['vy'] += p['ay']
        p['x'] += p['vx']
        p['y'] += p['vy']
        p['age'] += dt
        if p['age'] < p['life'] and -50 <= p['x'] <= w + 50 and p['y'] <= h + 50:
            keep.append(p)
    confetti[:] = keep

def draw_ui():
    # Use try/except to avoid unwanted crashes from Tkinter when window closes
    try:
        canvas.delete('all')
        w = max(400, canvas.winfo_width())
        h = max(300, canvas.winfo_height())

        # simple gradient (light)
        for i in range(0, h, 6):
            t = i / h
            r = int(8 + (30 - 8) * t)
            g = int(12 + (100 - 12) * t)
            b = int(40 + (160 - 40) * t)
            canvas.create_rectangle(0, i, w, i+6, outline='', fill=f'#{r:02x}{g:02x}{b:02x}')

        # Header
        canvas.create_text(w*0.06, h*0.08, anchor='w',
                           text="Hello There! 😊", font=("Helvetica", 34, "bold"), fill='white')
        canvas.create_text(w*0.06, h*0.14, anchor='w',
                           text="Trash Sorter — live sensor dashboard", font=("Helvetica", 12), fill='#ddd')

        # Gauge
        cx = int(w * 0.38)
        cy = int(h * 0.55)
        radius = int(min(w, h) * 0.28)
        bbox = (cx - radius, cy - radius, cx + radius, cy + radius)

        canvas.create_arc(bbox, start=210, extent=300, style='arc', width=26, outline='#222222')

        v = max(GAUGE_MIN, min(GAUGE_MAX, display_value or 0))
        t = (v - GAUGE_MIN) / (GAUGE_MAX - GAUGE_MIN) if GAUGE_MAX != GAUGE_MIN else 0.0
        color = interp_color(t)
        canvas.create_arc(bbox, start=210, extent=int(300 * t), style='arc', width=26, outline=color)

        canvas.create_oval(cx-60, cy-60, cx+60, cy+60, fill='#00000066', outline='')
        value_text = "ERR" if history[-1] is None else f"{int(history[-1])}"
        canvas.create_text(cx, cy-8, text=value_text, font=("Helvetica", 30, "bold"), fill='white')

        is_wet = (history[-1] is not None and history[-1] <= WET_THRESHOLD)
        status_text = "Trash Wet ✗" if is_wet else ("Trash Good ✔️" if history[-1] is not None else "Sensor Error ⚠️")
        status_color = '#ff4d4d' if is_wet else '#66ff99'
        canvas.create_text(cx, cy + 68, text=status_text, font=("Helvetica", 18, "bold"), fill=status_color)
        sub = "Please remove the liquid — Thank you!" if is_wet else ("Thank you!" if history[-1] is not None else "Check sensor / I2C")
        canvas.create_text(cx, cy + 104, text=sub, font=("Helvetica", 12), fill='#eee')

        # Right panel
        px = int(w * 0.66)
        panel_w = int(w * 0.31)
        canvas.create_rectangle(px-10, 60, px + panel_w, h-60, fill='#00000055', outline='')

        canvas.create_text(px + 30, 110, anchor='w', text="Latest", font=("Helvetica", 14), fill='#fff')
        canvas.create_text(px + 30, 150, anchor='w', text=value_text, font=("Helvetica", 22, "bold"), fill=color)
        canvas.create_text(px + 30, 190, anchor='w', text=f"WET ≤ {WET_THRESHOLD}", font=("Helvetica", 11), fill='#ccc')

        # sparkline
        sx = px + 20
        sy = 260
        sw = panel_w - 60
        sh = 120
        canvas.create_rectangle(sx, sy, sx + sw, sy + sh, fill='#00000066', outline='')
        vals = [0 if v is None else max(GAUGE_MIN, min(GAUGE_MAX, v)) for v in history]
        if len(vals) >= 2:
            points = []
            for i, val in enumerate(vals[-HISTORY_LEN:]):
                x = sx + 6 + (sw - 12) * (i / max(1, HISTORY_LEN-1))
                y = sy + sh - 6 - ((val - GAUGE_MIN) / max(1, GAUGE_MAX - GAUGE_MIN)) * (sh - 12)
                points.append((x, y))
            for i in range(len(points)-1):
                x1, y1 = points[i]
                x2, y2 = points[i+1]
                canvas.create_line(x1, y1, x2, y2, fill='#66dd88', width=2, smooth=True)

        # footer
        canvas.create_text(w//2, h-30, text="Press Esc to exit fullscreen", font=("Helvetica", 10), fill='#aaa')

        # draw confetti
        for p in confetti:
            x, y, r = p['x'], p['y'], p['r']
            canvas.create_oval(x-r, y-r, x+r, y+r, fill=p['color'], outline='')

    except tk.TclError:
        # Canvas may be destroyed while program is closing; ignore
        return

def tick():
    global history, display_value, last_good

    # Read sensor safely
    val = read_channel_safe(CHANNEL)

    # maintain history
    history.append(val)
    if len(history) > HISTORY_LEN:
        history = history[-HISTORY_LEN:]

    # detect transition bad->good for confetti
    is_good = (val is not None and val > WET_THRESHOLD)
    if last_good is not None and not last_good and is_good:
        cx = int(canvas.winfo_width() * 0.38) if canvas.winfo_width() > 0 else 300
        spawn_confetti(cx, int(canvas.winfo_height() * 0.3) if canvas.winfo_height() > 0 else 100, n=60)
    last_good = is_good

    # animate display value
    target = val if val is not None else 0
    display_value = lerp(display_value, target, 0.12)

    # update confetti physics
    update_confetti(UPDATE_INTERVAL_MS / 1000.0)

    # redraw UI
    draw_ui()

    # schedule next tick
    try:
        root.after(UPDATE_INTERVAL_MS, tick)
    except tk.TclError:
        pass

# Start immediately
root.update_idletasks()
# If I2C isn't available, show a quick console note
if bus is None:
    print("Warning: I2C bus unavailable or smbus not installed. UI will run without sensor input.")

tick()  # start loop
root.mainloop()
