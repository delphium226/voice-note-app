"""Voice Notes: paste a question or some text, get an MP3 to send on WhatsApp.

A question is answered in simple Afrikaans first (see answers.py). The speech is made by Microsoft's online service through edge-tts, so it needs
an internet connection and the text leaves this PC.
"""

import ctypes
import json
import os
import queue
import re
import subprocess
import threading
import time
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk

import edge_tts

import answers

APP_DIR = Path(__file__).resolve().parent
SETTINGS = APP_DIR / "settings.json"
OUT_DIR = Path.home() / "Downloads" / "Voice notes"

VOICES = {
    "Afrikaans, man (Willem)": "af-ZA-WillemNeural",
    "Afrikaans, woman (Adri)": "af-ZA-AdriNeural",
    "English UK, man (Ryan)": "en-GB-RyanNeural",
    "English UK, woman (Sonia)": "en-GB-SoniaNeural",
    "English South Africa, man (Luke)": "en-ZA-LukeNeural",
    "English South Africa, woman (Leah)": "en-ZA-LeahNeural",
}
SPEEDS = {"Slow": "-18%", "Relaxed": "-5%", "Normal": "+0%"}

# Text sizes, where 1 suits a desk. From 1.5, for a TV, the window opens maximised.
ZOOMS = (1, 1.25, 1.5, 1.75, 2, 2.5)
FONTS = {  # name: (family, points at zoom 1)
    "ui": ("Segoe UI", 11),
    "heading": ("Segoe UI Semibold", 12),
    "big": ("Segoe UI Semibold", 13),
    "text": ("Segoe UI", 12),
    "note": ("Segoe UI", 9),
}
GREEN, DARK_GREEN, PALE_GREEN = "#0b6b4f", "#07503b", "#dcefe8"
INK, GREY, PAPER = "#111111", "#6b6b6b", "#f3f3f3"

# Common words that exist in only one of the two languages.
ENGLISH = set("the and of to we you they that are for it why how what be being been have has "
              "this with do does not can will would should from there your our told".split())
AFRIKAANS = set("die en van nie ons jy julle hulle dat vir het dit hoe hoekom wat wees met om te "
                "sal ek kan moet daar jou hier maar ook word".split())

# edge-tts returns 48 kbit/s constant-bitrate MP3, so the size gives the length.
MP3_BYTES_PER_SECOND = 6000

# What WhatsApp adds when several messages are copied: "[12:03, 13/12/2026] Ouma: "
WHATSAPP_HEADER = re.compile(
    r"^[‎‏]*\[[^\]\n]*\d{1,2}:\d{2}[^\]\n]*\]\s*[^:\n]{1,60}:[ \t]*", re.M)
WHATSAPP_MARKS = re.compile(r"(?<!\w)([*_~])(?=\S)([^\n]+?)(?<=\S)\1(?!\w)")
EMOJI = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️‍]+")


def clean_text(text):
    """Remove WhatsApp names, times, bold/italic marks and emoji."""
    text = WHATSAPP_HEADER.sub("", text)
    text = WHATSAPP_MARKS.sub(r"\2", text)
    text = EMOJI.sub("", text)
    return text.strip()


def language(text):
    """"en", "af", or None when there is too little to tell."""
    words = re.findall(r"\w+", text.lower())
    english = sum(word in ENGLISH for word in words)
    afrikaans = sum(word in AFRIKAANS for word in words)
    if english == afrikaans:
        return None
    return "en" if english > afrikaans else "af"


def output_path(text, now, folder):
    """A new file name from the first few words, never an existing one."""
    words = re.findall(r"[^\W_]+(?:['’-][^\W_]+)*", text)[:5]
    name = " ".join(words)[:50].strip() or "Voice note"
    stem = f"{name} ({now.day} {now:%b %H.%M})"
    path, n = folder / f"{stem}.mp3", 2
    while path.exists():
        path, n = folder / f"{stem} {n}.mp3", n + 1
    return path


def length_label(size):
    seconds = round(size / MP3_BYTES_PER_SECOND)
    return f"{seconds // 60}:{seconds % 60:02d}"


def make_mp3(text, voice, rate, path):
    """Save the speech to path. Nothing is left there if it fails."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    try:
        edge_tts.Communicate(text, voice, rate=rate).save_sync(str(part))
        if part.stat().st_size == 0:
            raise RuntimeError("The speech service sent no audio.")
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)


def copy_file(path):
    """Put the file itself on the clipboard, as Ctrl+C in Explorer does."""
    subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "$ErrorActionPreference='Stop'; Set-Clipboard -LiteralPath $env:VOICE_NOTE"],
        env={**os.environ, "VOICE_NOTE": str(path)}, check=True, timeout=20,
        creationflags=subprocess.CREATE_NO_WINDOW)


def load_settings():
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


class App:
    def __init__(self, root):
        self.root = root
        self.results = queue.Queue()
        self.path = None
        self.busy = False

        self.confirmed = None
        saved = load_settings()
        zoom = saved.get("zoom")
        self.zoom = zoom if zoom in ZOOMS else 1
        self.unit = root.winfo_fpixels("1i") / 96  # Pixels per layout unit at zoom 1.

        root.title("Voice Notes")
        root.configure(background=PAPER)
        width, height = round(700 * self.unit), round(740 * self.unit)
        root.geometry(f"{min(width, round(root.winfo_screenwidth() * 0.9))}x"
                      f"{min(height, round(root.winfo_screenheight() * 0.85))}")
        root.minsize(round(540 * self.unit), round(480 * self.unit))
        icon = APP_DIR / "icon.ico"
        if icon.exists():
            root.iconbitmap(default=str(icon))

        self.fonts = {name: tkfont.Font(root, family=family, size=size)
                      for name, (family, size) in FONTS.items()}
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        root.option_add("*TCombobox*Listbox.font", self.fonts["ui"])
        self.apply_zoom()

        outer = ttk.Frame(root, padding=self.px(16))
        outer.pack(fill="both", expand=True)

        # Two panes, side by side on a wide window and stacked on a narrow one.
        self.panes = ttk.Frame(outer)
        self.panes.pack(side="top", fill="both", expand=True)
        self.ask, self.read = ttk.Frame(self.panes), ttk.Frame(self.panes)
        for pane in (self.ask, self.read):
            pane.columnconfigure(0, weight=1)
            pane.rowconfigure(1, weight=1)

        self.question = self.text_box(self.ask, "Question, in any language", height=3)
        self.answer_button = self.big_button(self.ask, "Answer in Afrikaans", self.answer)

        self.text = self.text_box(self.read, "Text to read aloud", height=4)
        choices = ttk.Frame(self.read)
        choices.grid(row=2, column=0, sticky="ew", pady=(self.px(10), 0))
        self.voice = self.dropdown(choices, 0, "Voice", VOICES, saved.get("voice"), 3)
        self.speed = self.dropdown(choices, 1, "Speed", SPEEDS, saved.get("speed") or "Relaxed", 1)
        self.make_button = self.big_button(self.read, "Make voice note", self.make)

        # Packed from the bottom up, so these keep their room when space is short.
        foot = ttk.Frame(outer)
        foot.pack(side="bottom", fill="x", pady=(self.px(10), 0), before=self.panes)
        ttk.Label(foot, text="Questions go to Claude, and the text to Microsoft's speech service.",
                  style="Note.TLabel").pack(side="left")
        ttk.Button(foot, text="A+", width=3, command=lambda: self.change_zoom(1)).pack(side="right")
        ttk.Button(foot, text="A\u2212", width=3, command=lambda: self.change_zoom(-1)).pack(
            side="right", padx=self.px(6))
        ttk.Label(foot, text="Text size").pack(side="right")

        actions = ttk.Frame(outer)
        actions.pack(side="bottom", fill="x", before=self.panes)
        self.play_button = ttk.Button(actions, text="Play", command=self.play)
        self.copy_button = ttk.Button(actions, text="Copy for WhatsApp", command=self.copy)
        folder_button = ttk.Button(actions, text="Open folder", command=self.open_folder)
        self.result_buttons = (self.play_button, self.copy_button)
        for column, button in enumerate((*self.result_buttons, folder_button)):
            button.grid(row=0, column=column, sticky="ew", padx=(self.px(8) if column else 0, 0))
            actions.columnconfigure(column, weight=1, uniform="actions")

        self.status = tk.StringVar(value="Paste a question to answer, or text to read aloud.")
        self.status_label = ttk.Label(outer, textvariable=self.status, style="Status.TLabel")
        self.status_label.pack(side="bottom", fill="x", pady=self.px(10), before=self.panes)

        self.set_result(None)
        self.question.bind("<Control-Return>", lambda e: self.shortcut(self.answer))
        self.text.bind("<Control-Return>", lambda e: self.shortcut(self.make))
        for key, step in (("plus", 1), ("equal", 1), ("KP_Add", 1),
                          ("minus", -1), ("KP_Subtract", -1)):
            root.bind(f"<Control-{key}>", lambda e, step=step: self.change_zoom(step))
        outer.bind("<Configure>", lambda e: self.arrange(e.width))
        self.question.focus_set()
        if self.zoom >= 1.5:
            root.state("zoomed")

    def px(self, units):
        return round(units * self.unit)

    def change_zoom(self, step):
        index = ZOOMS.index(self.zoom) + step
        if 0 <= index < len(ZOOMS):
            self.zoom = ZOOMS[index]
            self.apply_zoom()
            for box in (self.voice, self.speed):
                box.configure(font=self.fonts["ui"])  # Otherwise its text stays off-centre.
            self.arrange(self.panes.winfo_width())
            self.save_settings()

    def apply_zoom(self):
        """Set the fonts, colours and sizes for the current text size."""
        for name, (_, size) in FONTS.items():
            self.fonts[name].configure(size=round(size * self.zoom))
        fonts, style = self.fonts, self.style

        def z(units):
            return round(units * self.unit * self.zoom)
        style.configure(".", font=fonts["ui"], background=PAPER, foreground=INK)
        style.configure("Heading.TLabel", font=fonts["heading"])
        style.configure("Status.TLabel", font=fonts["heading"], foreground=DARK_GREEN)
        style.configure("Note.TLabel", font=fonts["note"], foreground="#444444")

        style.configure("TButton", padding=(z(10), z(4)), background="white", bordercolor=GREY,
                        lightcolor="white", darkcolor="white", focuscolor=GREEN)
        style.map("TButton", background=[("disabled", PAPER), ("active", PALE_GREEN)],
                  foreground=[("disabled", "#8a8a8a")], bordercolor=[("disabled", "#c4c4c4")])
        for name in ("Big.TButton", "Busy.TButton"):
            style.configure(name, font=fonts["big"], padding=z(7), background=GREEN,
                            foreground="white", bordercolor=DARK_GREEN, lightcolor=GREEN,
                            darkcolor=GREEN, focuscolor="white")
        style.map("Big.TButton", background=[("disabled", "#d5d9d7"), ("active", DARK_GREEN)],
                  foreground=[("disabled", GREY)], bordercolor=[("disabled", "#c4c4c4")],
                  lightcolor=[("disabled", "#d5d9d7")], darkcolor=[("disabled", "#d5d9d7")])
        style.map("Busy.TButton", background=[("disabled", PALE_GREEN)],
                  foreground=[("disabled", DARK_GREEN)], bordercolor=[("disabled", GREEN)],
                  lightcolor=[("disabled", PALE_GREEN)], darkcolor=[("disabled", PALE_GREEN)])

        style.configure("TCombobox", arrowsize=z(14), padding=z(4), bordercolor=GREY,
                        background="white", arrowcolor=INK)
        style.map("TCombobox", fieldbackground=[("readonly", "white")],
                  foreground=[("readonly", INK)], selectbackground=[("readonly", "white")],
                  selectforeground=[("readonly", INK)], bordercolor=[("focus", GREEN)])
        style.configure("Vertical.TScrollbar", arrowsize=z(14), background="#b9c4c0",
                        troughcolor="#e4e4e4", bordercolor="#c4c4c4")
        style.configure("Horizontal.TProgressbar", thickness=z(12), sliderlength=z(90),
                        background=GREEN,
                        troughcolor="white", bordercolor=GREY, lightcolor=GREEN, darkcolor=GREEN)

    def arrange(self, width):
        self.status_label.configure(wraplength=max(200, width - self.px(40)))
        wide = width >= 720 * self.unit * self.zoom
        gap = self.px(20)
        self.ask.grid(row=0, column=0, sticky="nsew", padx=(0, gap if wide else 0))
        self.read.grid(row=0 if wide else 1, column=1 if wide else 0, sticky="nsew",
                       pady=(0 if wide else gap, 0))
        self.panes.columnconfigure(0, weight=1, uniform="panes" if wide else "")
        self.panes.columnconfigure(1, weight=1 if wide else 0, uniform="panes" if wide else "")
        self.panes.rowconfigure(0, weight=1)
        self.panes.rowconfigure(1, weight=0 if wide else 2)

    def save_settings(self):
        try:
            SETTINGS.write_text(json.dumps({"voice": self.voice.get(), "speed": self.speed.get(),
                                            "zoom": self.zoom}), encoding="utf-8")
        except OSError:
            pass  # Only the remembered choices are lost.

    def text_box(self, pane, label, height):
        """A heading with Paste and Clear buttons, and a scrolling text box under it."""
        top = ttk.Frame(pane)
        top.grid(row=0, column=0, sticky="ew", pady=(0, self.px(6)))
        box = ttk.Frame(pane)
        box.grid(row=1, column=0, sticky="nsew")
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        text = tk.Text(box, wrap="word", undo=True, font=self.fonts["text"], width=20,
                       height=height, padx=self.px(10), pady=self.px(8), relief="flat",
                       background="white", foreground=INK, insertwidth=self.px(3),
                       highlightthickness=self.px(2), highlightbackground=GREY,
                       highlightcolor=GREEN)
        text.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(box, command=text.yview)
        bar.grid(row=0, column=1, sticky="ns")
        text.configure(yscrollcommand=bar.set)
        ttk.Button(top, text="Clear", width=6, command=lambda: self.fill(text, "")).pack(
            side="right")
        ttk.Button(top, text="Paste", width=6, command=lambda: self.paste(text)).pack(
            side="right", padx=self.px(8))
        ttk.Label(top, text=label, style="Heading.TLabel").pack(side="left")
        return text

    def big_button(self, pane, label, command):
        """A wide button; while its job runs, start() shows a moving bar under it."""
        holder = ttk.Frame(pane)
        holder.grid(row=3, column=0, sticky="ew", pady=(self.px(10), 0))
        button = ttk.Button(holder, text=label, style="Big.TButton", command=command)
        button.pack(fill="x")
        button.label = label
        button.bar = ttk.Progressbar(holder, mode="indeterminate")
        return button

    def dropdown(self, parent, column, label, options, value, weight):
        parent.columnconfigure(column, weight=weight)
        holder = ttk.Frame(parent)
        holder.grid(row=0, column=column, sticky="ew", padx=(self.px(12) if column else 0, 0))
        ttk.Label(holder, text=label).pack(side="left", padx=(0, self.px(6)))
        box = ttk.Combobox(holder, values=list(options), state="readonly", font=self.fonts["ui"],
                           width=min(24, max(map(len, options))))
        box.set(value if value in options else next(iter(options)))
        box.pack(side="left", fill="x", expand=True)
        box.bind("<<ComboboxSelected>>", lambda e: box.selection_clear())
        return box

    def set_result(self, path):
        self.path = path
        for button in self.result_buttons:
            button.configure(state="normal" if path else "disabled")

    def fill(self, box, content):
        box.delete("1.0", "end")
        box.insert("1.0", content)
        box.focus_set()

    def paste(self, box):
        try:
            self.fill(box, self.root.clipboard_get())
        except tk.TclError:
            self.status.set("There's no text on the clipboard. Copy a message first.")

    def shortcut(self, action):
        action()
        return "break"

    def answer(self):
        if self.busy:
            return
        question = clean_text(self.question.get("1.0", "end"))
        if not re.search(r"\w", question):
            self.status.set("Type or paste a question first.")
            return
        self.start(self.answer_button, "Working out the answer", "This can take up to a minute.",
                   lambda: answers.answer(question), self.answered)

    def answered(self, answer):
        self.fill(self.text, answer)
        if not VOICES[self.voice.get()].startswith("af-"):
            self.voice.set(next(iter(VOICES)))
        self.make()

    def make(self):
        if self.busy:
            return
        text = clean_text(self.text.get("1.0", "end"))
        if not re.search(r"\w", text):
            self.status.set("Type or paste some text to read aloud first.")
            return
        voice = VOICES[self.voice.get()]
        found = language(text)
        if found not in (None, voice[:2]) and self.confirmed != (text, voice):
            self.confirmed = (text, voice)
            name = {"en": "English", "af": "Afrikaans"}[found]
            self.status.set(f"Wait: this text looks like {name}, and that voice would mispronounce "
                            "it. Choose another voice, or press the button again to make it anyway.")
            return
        self.save_settings()
        rate = SPEEDS[self.speed.get()]
        path = output_path(text, datetime.now(), OUT_DIR)
        self.start(self.make_button, "Making the voice note", "Nearly there.",
                   lambda: make_mp3(text, voice, rate, path), lambda _: self.made(path))

    def made(self, path):
        self.set_result(path)
        self.status.set(f"Ready, {length_label(path.stat().st_size)} long. Check the text and play "
                        "it, then copy it and press Ctrl+V in the WhatsApp chat.")

    def start(self, button, doing, message, job, done):
        """Run job in the background, then done(its result) back in the window."""
        self.busy = True
        self.set_result(None)
        self.answer_button.configure(state="disabled")
        self.make_button.configure(state="disabled")
        self.status.set(message)
        button.configure(style="Busy.TButton")
        button.bar.pack(fill="x", pady=(4, 0))
        button.bar.start(15)
        started = time.monotonic()

        def work():
            try:
                self.results.put((job(), None))
            except Exception as error:  # Shown in the window; there is no console.
                self.results.put((None, error))
        threading.Thread(target=work, daemon=True).start()
        self.check(button, doing, started, done)

    def check(self, button, doing, started, done):
        try:
            result, error = self.results.get_nowait()
        except queue.Empty:
            button.configure(text=f"{doing}\u2026 {int(time.monotonic() - started)} s")
            self.root.after(100, self.check, button, doing, started, done)
            return
        self.busy = False
        button.bar.stop()
        button.bar.pack_forget()
        button.configure(text=button.label, style="Big.TButton")
        self.answer_button.configure(state="normal")
        self.make_button.configure(state="normal")
        if isinstance(error, answers.AnswerError):
            self.status.set(str(error))
        elif error:
            self.status.set("That didn't work. Check your internet connection and try again.\n"
                            f"({type(error).__name__}: {str(error)[:160]})")
        else:
            done(result)

    def play(self):
        self.try_file(lambda: os.startfile(self.path), "Couldn't play it")

    def copy(self):
        if self.try_file(lambda: copy_file(self.path), "Couldn't copy it"):
            self.status.set("Copied. Open the WhatsApp chat and press Ctrl+V.")

    def open_folder(self):
        def show():
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(OUT_DIR)
        self.try_file(show, "Couldn't open the folder")

    def try_file(self, action, problem):
        try:
            action()
            return True
        except (OSError, subprocess.SubprocessError) as error:
            self.status.set(f"{problem}. The files are in {OUT_DIR}\n({error})")
            return False


def main():
    # Sharp text on high-resolution screens, and our own icon on the taskbar.
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VoiceNotes.App")
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
