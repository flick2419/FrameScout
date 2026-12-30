"""FrameScout desktop workspace."""

import os
import subprocess
import sys
import tkinter as tk
from contextlib import closing
from queue import Empty, Queue
from threading import Event, Thread
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

from framescout.engine import run

BG = "#10151c"
PANEL = "#19212d"
MINT = "#68e5b6"
SUB = "#aebed0"
INK = "#f6f8fb"
DARK = "#090e15"


def text(parent, value, color=INK, size=10, bold=False, **kwargs):
    return tk.Label(
        parent,
        text=value,
        bg=parent.cget("bg"),
        fg=color,
        font=("Segoe UI", size, "bold" if bold else "normal"),
        **kwargs,
    )


def open_folder(path):
    if sys.platform == "win32":
        os.startfile(path)
    else:
        subprocess.Popen(
            ["open" if sys.platform == "darwin" else "xdg-open", str(path)]
        )


class Viewer:
    def __init__(self, root):
        self.root = root
        root.title("FrameScout   /   Detection workspace")
        root.geometry("1180x760")
        root.minsize(900, 620)
        root.configure(bg=BG)
        root.option_add("*Font", "{Segoe UI} 10")
        self.events = Queue(2)
        self.stop = None
        self.closing = False
        self.folder = None
        self.frame = None
        self.source = tk.StringVar(value="0")
        self.model = tk.StringVar(value="yolo26n.pt")
        self.conf = tk.DoubleVar(value=0.25)
        self.people = tk.BooleanVar()
        self.save = tk.BooleanVar()
        self.mode = tk.StringVar(value="Detect")
        self.device = tk.StringVar(value="Auto")
        self.size = tk.StringVar(value="640")
        self.position = tk.IntVar(value=50)

        rail = tk.Frame(root, bg=PANEL, width=294)
        rail.pack(side="left", fill="y")
        rail.pack_propagate(False)
        self.button = tk.Button(
            rail,
            text="Start detection",
            command=self.toggle,
            bg=MINT,
            fg=DARK,
            activebackground="#96f4ce",
            relief="flat",
            pady=10,
            font=("Segoe UI", 11, "bold"),
            cursor="hand2",
        )
        self.button.pack(side="bottom", fill="x", padx=18, pady=18)
        scroll = ttk.Scrollbar(rail, orient="vertical")
        shell = tk.Canvas(
            rail, bg=PANEL, highlightthickness=0, yscrollcommand=scroll.set
        )
        scroll.configure(command=shell.yview)
        scroll.pack(side="right", fill="y")
        shell.pack(fill="both", expand=True)
        side = tk.Frame(shell, bg=PANEL, padx=18, pady=12)
        panel = shell.create_window(0, 0, window=side, anchor="nw")
        shell.bind("<Configure>", lambda e: shell.itemconfigure(panel, width=e.width))
        side.bind(
            "<Configure>", lambda e: shell.configure(scrollregion=shell.bbox("all"))
        )
        self.controls = []

        def section(title):
            text(side, title, SUB, 9, True).pack(anchor="w", pady=(12, 4))

        def combo(parent, var, values, editable=False):
            widget = ttk.Combobox(
                parent,
                textvariable=var,
                values=values,
                state="normal" if editable else "readonly",
                width=9,
            )
            self.controls.append((widget, "normal" if editable else "readonly"))
            return widget

        def pick(var, title):
            b = ttk.Button(side, text=title, command=lambda: self.browse(var))
            b.pack(fill="x", pady=(4, 0))
            self.controls.append((b, "normal"))

        text(side, "FrameScout", MINT, 21, True).pack(anchor="w")
        section("INPUT")
        combo(side, self.source, ["0", "1", "nano:COM15"], True).pack(fill="x")
        pick(self.source, "Browse photos and videos")
        section("MODEL")
        combo(side, self.model, ["yolo26n.pt", "yolo26s.pt", "yolo26m.pt"], True).pack(
            fill="x"
        )
        pick(self.model, "Load checkpoint")
        preset = ttk.Button(side, text="Use crowd photo settings", command=self.crowd)
        preset.pack(fill="x", pady=(4, 0))
        self.controls.append((preset, "normal"))
        section("DEVICE   /   INPUT SIZE")
        pair = tk.Frame(side, bg=PANEL)
        pair.pack(fill="x")
        combo(pair, self.device, ["Auto", "CPU", "CUDA 0"]).pack(
            side="left", fill="x", expand=True, padx=(0, 4)
        )
        combo(pair, self.size, ["320", "480", "640", "960", "1280"]).pack(
            side="left", fill="x", expand=True
        )
        section("ANALYSIS")
        modes = combo(
            side,
            self.mode,
            ["Detect", "Track IDs", "Count left / right", "Count up / down"],
        )
        modes.pack(fill="x")
        self.line_settings = tk.Frame(side, bg=PANEL)
        text(self.line_settings, "Line position (%)", SUB, 9).pack(anchor="w")

        def slider(parent, var, lo, hi, step):
            control = tk.Scale(
                parent,
                variable=var,
                from_=lo,
                to=hi,
                resolution=step,
                orient="horizontal",
                bg=PANEL,
                fg=INK,
                highlightthickness=0,
                troughcolor=DARK,
                activebackground=MINT,
                relief="flat",
                sliderlength=16,
            )
            control.pack(fill="x")
            self.controls.append((control, "normal"))

        slider(self.line_settings, self.position, 5, 95, 1)
        marker = tk.Frame(side, bg=PANEL, height=1)
        marker.pack()

        def show_position(_):
            if self.mode.get().startswith("Count"):
                self.line_settings.pack(fill="x", before=marker)
            else:
                self.line_settings.pack_forget()

        modes.bind("<<ComboboxSelected>>", show_position)
        section("CONFIDENCE")
        slider(side, self.conf, 0.05, 0.95, 0.05)
        for name, var in [
            ("People only", self.people),
            ("Save media and run report", self.save),
        ]:
            b = tk.Checkbutton(
                side,
                text=name,
                variable=var,
                bg=PANEL,
                fg=INK,
                activebackground=PANEL,
                activeforeground=MINT,
                selectcolor=BG,
            )
            b.pack(anchor="w", pady=3)
            self.controls.append((b, "normal"))
        body = tk.Frame(root, bg=BG, padx=22, pady=18)
        body.pack(fill="both", expand=True)
        heading = tk.Frame(body, bg=BG)
        heading.pack(fill="x", pady=(0, 14))
        text(heading, "Detection workspace", INK, 17, True).pack(side="left")
        self.open_button = ttk.Button(
            heading,
            text="Open saved run",
            state="disabled",
            command=lambda: open_folder(self.folder),
        )
        self.open_button.pack(side="right")
        self.status = text(
            body,
            "Ready   /   Choose a file or enter a camera index, stream URL or Nano port.",
            SUB,
            10,
            wraplength=560,
            justify="left",
        )
        self.status.pack(side="bottom", anchor="w", pady=(12, 0))
        self.stats = text(
            body, "No detections yet", INK, 11, True, wraplength=570, justify="left"
        )
        self.stats.pack(side="bottom", anchor="w", pady=(12, 0))
        values = tk.Frame(body, bg=BG)
        values.pack(side="bottom", fill="x", pady=(14, 0))
        self.metrics = []
        for i, name in enumerate(["OBJECTS", "FRAME", "PROCESSING", "DROPPED"]):
            values.columnconfigure(i, weight=1, uniform="same")
            cell = tk.Frame(values, bg=PANEL, padx=10, pady=8)
            cell.grid(row=0, column=i, sticky="ew", padx=(0, 6 if i < 3 else 0))
            text(cell, name, SUB, 8, True).pack(anchor="w")
            metric = text(cell, "—", MINT if i == 0 else INK, 15, True)
            metric.pack(anchor="w")
            self.metrics.append(metric)
        self.screen = tk.Label(
            body,
            text="Preview\n\nOpen a photo or video, or start a live source.",
            bg=DARK,
            fg=SUB,
            width=1,
            height=1,
        )
        self.screen.pack(fill="both", expand=True)
        self.screen.bind("<Configure>", lambda _: self.render())
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(30, self.poll)

    def render(self):
        if self.frame is None:
            return
        image = Image.fromarray(self.frame[:, :, ::-1])
        image.thumbnail(
            (max(1, self.screen.winfo_width()), max(1, self.screen.winfo_height()))
        )
        self.photo = ImageTk.PhotoImage(image)
        self.screen.config(image=self.photo)

    def close(self):
        self.closing = True
        if self.stop:
            self.stop.set()
            self.status.config(text="Closing stream and saving results…")
        else:
            self.root.destroy()

    def crowd(self):
        self.mode.set("Detect")
        self.line_settings.pack_forget()
        self.model.set("yolo26s.pt")
        self.conf.set(0.25)
        self.size.set("640")
        self.people.set(True)
        self.status.config(
            text="Crowd preset   /   People only, YOLO26s, 640 px. Check dense groups manually.",
            fg=SUB,
        )

    def browse(self, var):
        value = filedialog.askopenfilename()
        if value:
            var.set(value)

    def toggle(self):
        if self.stop:
            self.stop.set()
            self.button.config(text="Stopping…", state="disabled")
            return
        self.stop = Event()
        self.folder = None
        self.frame = None
        self.screen.config(image="", text="Preparing preview…")
        self.open_button.config(state="disabled")
        self.button.config(text="Stop", bg="#ffab91")
        for widget, _ in self.controls:
            widget.configure(state="disabled")
        for widget in self.metrics:
            widget.config(text="—")
        self.stats.config(text=self.mode.get())
        self.status.config(text="Loading weights and opening the source…", fg=SUB)
        mode = self.mode.get()
        params = {
            "source": self.source.get().strip(),
            "model": self.model.get().strip(),
            "conf": self.conf.get(),
            "people": self.people.get(),
            "save": self.save.get(),
            "track": mode != "Detect",
            "position": self.position.get() / 100,
            "line": {
                "Count left / right": "vertical",
                "Count up / down": "horizontal",
            }.get(mode),
            "size": int(self.size.get()),
            "device": {"Auto": None, "CPU": "cpu", "CUDA 0": "0"}[self.device.get()],
            "stop": self.stop,
        }
        Thread(target=self.work, args=(params,), daemon=True).start()

    def work(self, params):
        error = None
        try:
            with closing(run(**params)) as stream:
                for packet in stream:
                    self.events.put(packet)
                    if self.stop.is_set():
                        break
        except Exception as exc:  # noqa: BLE001 - return worker errors on the UI thread
            error = str(exc)[:240] or type(exc).__name__
        self.events.put(("done", error))

    def poll(self):
        try:
            event = self.events.get_nowait()
            if isinstance(event, tuple):
                error = event[1]
                message = "Stopped" if self.stop.is_set() else "Finished"
                self.stop = None
                for widget, state in self.controls:
                    widget.configure(state=state)
                self.button.config(text="Start detection", state="normal", bg=MINT)
                if self.folder:
                    self.open_button.config(state="normal")
                    message += f"   /   {self.folder}"
                if self.frame is None:
                    self.screen.config(text="No preview available")
                self.status.config(
                    text=error or message, fg="#ffab91" if error else SUB
                )
                if self.closing:
                    self.root.destroy()
                    return
            else:
                self.frame, self.folder = event.view, event.folder
                self.render()
                rec = event.record
                counts = rec["counts"]
                for widget, value in zip(
                    self.metrics,
                    [
                        sum(counts.values()),
                        rec["frame"],
                        f"{rec['processing_ms']:.0f} ms",
                        rec["dropped"],
                    ],
                    strict=True,
                ):
                    widget.config(text=value)
                labels = "     ".join(
                    f"{name}  {n}" for name, n in counts.most_common(6)
                )
                self.stats.config(text=labels or "No objects above threshold")
                self.status.config(text="Running   /   " + self.mode.get())
        except Empty:
            pass
        self.root.after(20, self.poll)


if __name__ == "__main__":
    window = tk.Tk()
    Viewer(window)
    window.mainloop()
