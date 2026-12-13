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
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import messagebox, ttk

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

        root.title("Voice Notes")
        scale = root.winfo_fpixels("1i") / 96
        height = min(round(720 * scale), round(root.winfo_screenheight() * 0.85))
        root.geometry(f"{round(640 * scale)}x{height}")
        root.minsize(round(540 * scale), min(height, round(560 * scale)))
        icon = APP_DIR / "icon.ico"
        if icon.exists():
            root.iconbitmap(default=str(icon))

        style = ttk.Style()
        style.configure(".", font=("Segoe UI", 11))
        style.configure("Big.TButton", font=("Segoe UI Semibold", 12), padding=8)
        style.configure("Note.TLabel", font=("Segoe UI", 9), foreground="#555555")

        frame = ttk.Frame(root, padding=round(16 * scale))
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(4, weight=1)

        self.question = self.text_box(frame, 0, "Question, in any language", height=3)
        self.answer_button = ttk.Button(frame, text="Answer in Afrikaans", style="Big.TButton",
                                        command=self.answer)
        self.answer_button.grid(row=2, column=0, sticky="ew", pady=(10, 16))
        self.text = self.text_box(frame, 3, "Text to read aloud", height=6)

        saved = load_settings()
        choices = ttk.Frame(frame)
        choices.grid(row=5, column=0, sticky="ew", pady=12)
        self.voice = self.dropdown(choices, "Voice", VOICES, saved.get("voice"), 32)
        self.speed = self.dropdown(choices, "Speed", SPEEDS, saved.get("speed") or "Relaxed", 9)

        self.make_button = ttk.Button(frame, text="Make voice note", style="Big.TButton",
                                      command=self.make)
        self.make_button.grid(row=6, column=0, sticky="ew")

        self.status = tk.StringVar(value="Paste a question to answer, or text to read aloud.")
        self.status_label = ttk.Label(frame, textvariable=self.status)
        self.status_label.grid(row=7, column=0, sticky="ew", pady=12)
        frame.bind("<Configure>", lambda e: self.status_label.configure(
            wraplength=max(200, e.width - 40)))

        actions = ttk.Frame(frame)
        actions.grid(row=8, column=0, sticky="ew")
        self.play_button = ttk.Button(actions, text="Play", command=self.play)
        self.copy_button = ttk.Button(actions, text="Copy for WhatsApp", command=self.copy)
        self.result_buttons = (self.play_button, self.copy_button)
        for column, button in enumerate(self.result_buttons):
            button.grid(row=0, column=column, sticky="ew", padx=(0, 8))
        ttk.Button(actions, text="Open folder", command=self.open_folder).grid(
            row=0, column=2, sticky="ew")
        for column in range(3):
            actions.columnconfigure(column, weight=1, uniform="actions")

        ttk.Label(frame, text="Questions are sent to Claude, and the text to Microsoft's online "
                              "speech service.", style="Note.TLabel").grid(
            row=9, column=0, sticky="w", pady=(12, 0))

        self.set_result(None)
        self.question.bind("<Control-Return>", lambda e: self.shortcut(self.answer))
        self.text.bind("<Control-Return>", lambda e: self.shortcut(self.make))
        self.question.focus_set()

    def text_box(self, parent, row, label, height):
        """A heading with Paste and Clear buttons, and a scrolling text box under it."""
        top = ttk.Frame(parent)
        top.grid(row=row, column=0, sticky="ew", pady=(0, 6))
        box = ttk.Frame(parent)
        box.grid(row=row + 1, column=0, sticky="nsew")
        box.columnconfigure(0, weight=1)
        box.rowconfigure(0, weight=1)
        text = tk.Text(box, wrap="word", undo=True, font=("Segoe UI", 12), height=height,
                       padx=10, pady=8, relief="solid", borderwidth=1)
        text.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(box, command=text.yview)
        bar.grid(row=0, column=1, sticky="ns")
        text.configure(yscrollcommand=bar.set)
        ttk.Label(top, text=label).pack(side="left")
        ttk.Button(top, text="Clear", command=lambda: self.fill(text, "")).pack(side="right")
        ttk.Button(top, text="Paste", command=lambda: self.paste(text)).pack(side="right", padx=8)
        return text

    def dropdown(self, parent, label, options, value, width):
        ttk.Label(parent, text=label).pack(side="left", padx=(0, 6))
        box = ttk.Combobox(parent, values=list(options), state="readonly", width=width,
                           font=("Segoe UI", 11))
        box.set(value if value in options else next(iter(options)))
        box.pack(side="left", padx=(0, 16))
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
        self.start("Working out the answer\u2026 this can take a minute.",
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
        if language(text) not in (None, voice[:2]) and not self.confirm_language(text):
            self.status.set("Not made. Choose a voice that matches the text, or put it in the "
                            "question box to get an answer in Afrikaans.")
            return
        try:
            SETTINGS.write_text(json.dumps(
                {"voice": self.voice.get(), "speed": self.speed.get()}), encoding="utf-8")
        except OSError:
            pass  # Only the remembered choices are lost.
        rate = SPEEDS[self.speed.get()]
        path = output_path(text, datetime.now(), OUT_DIR)
        self.start("Making the voice note\u2026",
                   lambda: make_mp3(text, voice, rate, path), lambda _: self.made(path))

    def confirm_language(self, text):
        name = {"en": "English", "af": "Afrikaans"}[language(text)]
        return messagebox.askyesno(
            "Different language", f"This text looks like {name}, but the voice is "
            f"\u201c{self.voice.get()}\u201d, so the words will be mispronounced.\n\n"
            "Make it anyway?", default="no", icon="warning", parent=self.root)

    def made(self, path):
        self.set_result(path)
        self.status.set(f"Ready, {length_label(path.stat().st_size)} long. Check the text and play "
                        "it, then copy it and press Ctrl+V in the WhatsApp chat.")

    def start(self, message, job, done):
        """Run job in the background, then done(its result) back in the window."""
        self.busy = True
        self.set_result(None)
        self.set_busy_buttons("disabled")
        self.status.set(message)

        def work():
            try:
                self.results.put((job(), None))
            except Exception as error:  # Shown in the window; there is no console.
                self.results.put((None, error))
        threading.Thread(target=work, daemon=True).start()
        self.root.after(100, self.check, done)

    def set_busy_buttons(self, state):
        self.answer_button.configure(state=state)
        self.make_button.configure(state=state)

    def check(self, done):
        try:
            result, error = self.results.get_nowait()
        except queue.Empty:
            self.root.after(100, self.check, done)
            return
        self.busy = False
        self.set_busy_buttons("normal")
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
