import tkinter as tk
from tkinter import font
import math
import subprocess
import json
import os
from datetime import datetime

CONFIG_FILE = os.path.join(os.path.dirname(__file__), "pomodoro_config.json")

DEFAULT_CONFIG = {
    "work_minutes": 25,
    "short_break_minutes": 5,
    "long_break_minutes": 15,
    "long_break_interval": 4,
}

COLORS = {
    "work":        {"bg": "#C0392B", "ring": "#E74C3C", "text": "#FFFFFF", "btn": "#922B21"},
    "short_break": {"bg": "#27AE60", "ring": "#2ECC71", "text": "#FFFFFF", "btn": "#1E8449"},
    "long_break":  {"bg": "#2980B9", "ring": "#3498DB", "text": "#FFFFFF", "btn": "#1A6090"},
}

MODE_LABELS = {
    "work": "专注工作",
    "short_break": "短暂休息",
    "long_break": "长休息",
}


def load_config():
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE) as f:
            return {**DEFAULT_CONFIG, **json.load(f)}
    return DEFAULT_CONFIG.copy()


def save_config(cfg):
    with open(CONFIG_FILE, "w") as f:
        json.dump(cfg, f, indent=2)


def play_sound():
    subprocess.Popen(["afplay", "/System/Library/Sounds/Glass.aiff"],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class PomodoroApp(tk.Tk):
    ARC_SIZE = 220
    ARC_PAD  = 20
    ARC_W    = 12

    def __init__(self):
        super().__init__()
        self.config_data = load_config()

        self.title("番茄钟")
        self.resizable(False, False)
        self.configure(bg="#2C3E50")

        self._mode = "work"
        self._running = False
        self._remaining = 0
        self._after_id = None
        self._pomodoros_done = 0
        self._tick_start = None
        self._tick_remaining = 0
        self._history = []

        self._build_ui()
        self._set_mode("work", reset=True)
        self._center_window()

    # ── layout ──────────────────────────────────────────────────────────────

    def _build_ui(self):
        top = tk.Frame(self, bg="#2C3E50")
        top.pack(pady=(18, 0))

        self._mode_btn = {}
        for key, label in MODE_LABELS.items():
            b = tk.Button(top, text=label, font=("PingFang SC", 11),
                          relief="flat", bd=0, padx=12, pady=4, cursor="hand2",
                          command=lambda k=key: self._set_mode(k, reset=True))
            b.pack(side="left", padx=4)
            self._mode_btn[key] = b

        # canvas for the ring timer
        size = self.ARC_SIZE + self.ARC_PAD * 2
        self._canvas = tk.Canvas(self, width=size, height=size,
                                 bg="#2C3E50", highlightthickness=0)
        self._canvas.pack(pady=10)

        self._ring_bg  = self._canvas.create_arc(
            self.ARC_PAD, self.ARC_PAD,
            self.ARC_PAD + self.ARC_SIZE, self.ARC_PAD + self.ARC_SIZE,
            start=90, extent=360, style="arc",
            outline="#3D5166", width=self.ARC_W)
        self._ring_fg  = self._canvas.create_arc(
            self.ARC_PAD, self.ARC_PAD,
            self.ARC_PAD + self.ARC_SIZE, self.ARC_PAD + self.ARC_SIZE,
            start=90, extent=-360, style="arc",
            outline="#E74C3C", width=self.ARC_W)

        cx = cy = self.ARC_PAD + self.ARC_SIZE // 2
        self._time_text  = self._canvas.create_text(
            cx, cy - 14, text="25:00",
            font=("PingFang SC", 52, "bold"), fill="#FFFFFF")
        self._label_text = self._canvas.create_text(
            cx, cy + 46, text="专注工作",
            font=("PingFang SC", 14), fill="#AAAAAA")

        # tomato count row
        count_frame = tk.Frame(self, bg="#2C3E50")
        count_frame.pack(pady=(0, 6))
        tk.Label(count_frame, text="今日番茄：", font=("PingFang SC", 12),
                 bg="#2C3E50", fg="#AAAAAA").pack(side="left")
        self._count_lbl = tk.Label(count_frame, text="0 🍅",
                                   font=("PingFang SC", 12, "bold"),
                                   bg="#2C3E50", fg="#E74C3C")
        self._count_lbl.pack(side="left")

        # buttons
        btn_frame = tk.Frame(self, bg="#2C3E50")
        btn_frame.pack(pady=(4, 14))

        self._start_btn = tk.Button(
            btn_frame, text="开始", width=8, font=("PingFang SC", 14, "bold"),
            relief="flat", bd=0, fg="#FFFFFF", bg="#E74C3C",
            activebackground="#C0392B", activeforeground="#FFFFFF",
            cursor="hand2", command=self._toggle)
        self._start_btn.pack(side="left", padx=8, ipady=6)

        tk.Button(btn_frame, text="重置", width=6, font=("PingFang SC", 12),
                  relief="flat", bd=0, fg="#CCCCCC", bg="#3D5166",
                  activebackground="#4A6278", activeforeground="#FFFFFF",
                  cursor="hand2",
                  command=lambda: self._set_mode(self._mode, reset=True)
                  ).pack(side="left", padx=4, ipady=6)

        tk.Button(btn_frame, text="设置", width=6, font=("PingFang SC", 12),
                  relief="flat", bd=0, fg="#CCCCCC", bg="#3D5166",
                  activebackground="#4A6278", activeforeground="#FFFFFF",
                  cursor="hand2", command=self._open_settings
                  ).pack(side="left", padx=4, ipady=6)

    def _center_window(self):
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w, h = self.winfo_width(), self.winfo_height()
        self.geometry(f"+{(sw - w) // 2}+{(sh - h) // 2}")

    # ── mode / timer ────────────────────────────────────────────────────────

    def _duration(self, mode):
        key = {"work": "work_minutes",
               "short_break": "short_break_minutes",
               "long_break": "long_break_minutes"}[mode]
        return self.config_data[key] * 60

    def _set_mode(self, mode, reset=False):
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None
        self._running = False
        self._mode = mode

        c = COLORS[mode]
        self.configure(bg=c["bg"])
        for w in (self._canvas, *[f for f in self.winfo_children()
                                   if isinstance(f, tk.Frame)]):
            try:
                w.configure(bg=c["bg"])
            except Exception:
                pass
        for child in self.winfo_children():
            self._recolor_children(child, c)

        self._canvas.configure(bg=c["bg"])
        self._canvas.itemconfig(self._ring_fg, outline=c["ring"])
        self._canvas.itemconfig(self._time_text, fill=c["text"])
        self._canvas.itemconfig(self._label_text,
                                text=MODE_LABELS[mode], fill=c["text"])
        self._start_btn.configure(bg=c["btn"], activebackground=c["bg"])

        for k, b in self._mode_btn.items():
            active = k == mode
            b.configure(
                bg=c["ring"] if active else c["btn"],
                fg=c["text"],
                activebackground=c["ring"],
                activeforeground=c["text"],
                relief="sunken" if active else "flat",
            )

        if reset:
            self._remaining = self._duration(mode)
            self._update_display(self._remaining, self._duration(mode))
            self._start_btn.configure(text="开始")

    def _recolor_children(self, widget, c):
        try:
            widget.configure(bg=c["bg"])
        except Exception:
            pass
        for child in widget.winfo_children():
            self._recolor_children(child, c)

    def _toggle(self):
        if self._running:
            self._pause()
        else:
            self._start()

    def _start(self):
        self._running = True
        self._start_btn.configure(text="暂停")
        self._tick()

    def _pause(self):
        self._running = False
        if self._after_id:
            self.after_cancel(self._after_id)
            self._after_id = None
        self._start_btn.configure(text="继续")

    def _tick(self):
        if not self._running:
            return
        if self._remaining <= 0:
            self._on_complete()
            return
        self._remaining -= 1
        self._update_display(self._remaining, self._duration(self._mode))
        self._after_id = self.after(1000, self._tick)

    def _on_complete(self):
        self._running = False
        play_sound()
        self._show_notification()

        if self._mode == "work":
            self._pomodoros_done += 1
            self._history.append(datetime.now().strftime("%H:%M"))
            self._count_lbl.configure(
                text=f"{self._pomodoros_done} 🍅")

            interval = self.config_data["long_break_interval"]
            next_mode = ("long_break"
                         if self._pomodoros_done % interval == 0
                         else "short_break")
        else:
            next_mode = "work"

        self._set_mode(next_mode, reset=True)
        self._start_btn.configure(text="开始")

    def _show_notification(self):
        msgs = {
            "work": ("专注结束！", "休息一下吧 ☕"),
            "short_break": ("短休结束！", "继续专注吧 💪"),
            "long_break": ("长休结束！", "精力满满，出发！"),
        }
        title, body = msgs[self._mode]
        script = (f'display notification "{body}" '
                  f'with title "{title}" sound name "Glass"')
        subprocess.Popen(["osascript", "-e", script],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # ── canvas drawing ───────────────────────────────────────────────────────

    def _update_display(self, remaining, total):
        mins, secs = divmod(remaining, 60)
        self._canvas.itemconfig(self._time_text, text=f"{mins:02d}:{secs:02d}")
        frac = remaining / total if total else 0
        extent = -360 * frac
        self._canvas.itemconfig(self._ring_fg, extent=extent)

    # ── settings window ──────────────────────────────────────────────────────

    def _open_settings(self):
        if hasattr(self, "_settings_win") and self._settings_win.winfo_exists():
            self._settings_win.lift()
            return

        win = tk.Toplevel(self)
        win.title("设置")
        win.resizable(False, False)
        win.configure(bg="#2C3E50")
        win.grab_set()
        self._settings_win = win

        fields = [
            ("专注时长（分钟）",   "work_minutes"),
            ("短休时长（分钟）",   "short_break_minutes"),
            ("长休时长（分钟）",   "long_break_minutes"),
            ("每几个番茄长休一次", "long_break_interval"),
        ]
        vars_ = {}
        for row, (label, key) in enumerate(fields):
            tk.Label(win, text=label, font=("PingFang SC", 12),
                     bg="#2C3E50", fg="#FFFFFF").grid(
                row=row, column=0, padx=20, pady=8, sticky="w")
            v = tk.IntVar(value=self.config_data[key])
            vars_[key] = v
            tk.Spinbox(win, from_=1, to=120, textvariable=v, width=6,
                       font=("PingFang SC", 12), justify="center"
                       ).grid(row=row, column=1, padx=20)

        def apply():
            for key, v in vars_.items():
                self.config_data[key] = v.get()
            save_config(self.config_data)
            self._set_mode(self._mode, reset=True)
            win.destroy()

        tk.Button(win, text="保存", font=("PingFang SC", 12, "bold"),
                  bg="#E74C3C", fg="#FFFFFF", relief="flat", padx=20, pady=6,
                  cursor="hand2", command=apply).grid(
            row=len(fields), column=0, columnspan=2, pady=16)

        win.update_idletasks()
        pw, ph = self.winfo_x(), self.winfo_y()
        wx, wy = win.winfo_width(), win.winfo_height()
        win.geometry(f"+{pw + 40}+{ph + 40}")


if __name__ == "__main__":
    app = PomodoroApp()
    app.mainloop()
