"""FrameScout desktop viewer."""

import tkinter as tk
from contextlib import closing
from queue import Empty, Queue
from threading import Event, Thread
from tkinter import filedialog, ttk

from PIL import Image, ImageTk

from detect import detect

BG = "#101923"
PANEL = "#192735"
MINT = "#64e6bc"
INK = "#eef5fb"
SUB = "#a9bbce"


class Viewer:
    def __init__(self, root):
        self.root = root
        root.title("FrameScout  /  Object detection")
        root.geometry("1100x700")
        root.minsize(830, 540)
        root.configure(bg=BG)
        root.option_add("*Font", "{Segoe UI} 10")
        sidebar = tk.Frame(root, bg=PANEL, padx=22, pady=18, width=300)
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        def label(value, color=SUB, size=10):
            tk.Label(
                sidebar, text=value, bg=PANEL, fg=color, font=("Segoe UI", size, "bold")
            ).pack(anchor="w", pady=(9, 4))

        label("FrameScout", MINT, 22)
        label("SOURCE")
        self.source = tk.StringVar(value="0")
        ttk.Entry(sidebar, textvariable=self.source).pack(fill="x")
        ttk.Button(
            sidebar,
            text="Open photo or video...",
            command=lambda: self.browse(self.source),
        ).pack(fill="x", pady=5)
        tk.Label(
            sidebar, text="Webcam  0    /    Board  nano:COM15", fg=SUB, bg=PANEL
        ).pack(anchor="w")
        label("MODEL")
        self.model = tk.StringVar(value="yolo26n.pt")
        ttk.Combobox(
            sidebar,
            textvariable=self.model,
            values=["yolo26n.pt", "yolo26s.pt", "yolo26m.pt"],
        ).pack(fill="x")
        ttk.Button(
            sidebar,
            text="Choose local weights...",
            command=lambda: self.browse(self.model),
        ).pack(fill="x", pady=5)
        label("CONFIDENCE")
        self.conf = tk.DoubleVar(value=0.25)
        tk.Scale(
            sidebar,
            variable=self.conf,
            from_=0.05,
            to=0.95,
            resolution=0.05,
            orient="horizontal",
            bg=PANEL,
            fg=INK,
            highlightthickness=0,
            troughcolor=BG,
        ).pack(fill="x")
        self.people, self.save = tk.BooleanVar(), tk.BooleanVar()
        for name, var in [
            ("People only", self.people),
            ("Save media and detections", self.save),
        ]:
            tk.Checkbutton(
                sidebar,
                text=name,
                variable=var,
                bg=PANEL,
                fg=INK,
                activebackground=PANEL,
                activeforeground=MINT,
                selectcolor=BG,
            ).pack(anchor="w", pady=3)
        self.button = tk.Button(
            sidebar,
            text="Start detection",
            bg=MINT,
            fg=BG,
            relief="flat",
            pady=9,
            command=self.toggle,
        )
        self.button.pack(fill="x", pady=14)
        self.status = tk.Label(
            root,
            text="Choose a file or enter a camera source, then start detection.",
            bg=BG,
            fg=SUB,
            wraplength=500,
        )
        self.status.pack(side="bottom", pady=18)
        self.stats = tk.Label(
            root,
            text="Objects in frame",
            bg=BG,
            fg=INK,
            font=("Segoe UI", 13, "bold"),
            wraplength=500,
        )
        self.stats.pack(side="bottom")
        self.screen = tk.Label(
            root, text="Preview", fg=SUB, bg="#091018", width=1, height=1
        )
        self.screen.pack(fill="both", expand=True, padx=22, pady=22)
        self.events = Queue(2)
        self.stop = None
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.closing = False
        root.after(30, self.poll)

    def close(self):
        self.closing = True
        if self.stop:
            self.stop.set()
        else:
            self.root.destroy()

    def browse(self, var):
        value = filedialog.askopenfilename()
        if value:
            var.set(value)

    def toggle(self):
        if self.stop:
            self.stop.set()
            self.button.config(text="Stopping...", state="disabled")
            return
        self.stop = Event()
        self.button.config(text="Stop")
        self.status.config(text="Loading model and source...")
        params = {
            "source": self.source.get().strip(),
            "model": self.model.get().strip(),
            "conf": self.conf.get(),
            "people": self.people.get(),
            "save": self.save.get(),
        }
        Thread(target=self.work, args=(params,), daemon=True).start()

    def work(self, params):
        message = "Finished"
        try:
            with closing(detect(**params)) as stream:
                for view, counts, ms, folder in stream:
                    self.events.put((view, counts, ms))
                    message = f"Saved to {folder}" if folder else "Finished"
                    if self.stop.is_set():
                        break
        except Exception as error:  # noqa: BLE001 - report worker failures to the UI
            message = str(error)
        self.events.put(message)

    def poll(self):
        try:
            event = self.events.get_nowait()
            if isinstance(event, str):
                self.stop = None
                self.status.config(text=event)
                self.button.config(text="Start detection", state="normal")
                if self.closing:
                    self.root.destroy()
                    return
            else:
                frame, counts, ms = event
                image = Image.fromarray(frame[:, :, ::-1])
                image.thumbnail((self.screen.winfo_width(), self.screen.winfo_height()))
                self.photo = ImageTk.PhotoImage(image)
                self.screen.config(image=self.photo)
                labels = "    ".join(
                    f"{name}  {n}" for name, n in counts.most_common(6)
                )
                self.stats.config(text=f"{sum(counts.values())} detected     {labels}")
                self.status.config(text=f"{ms} ms per frame")
        except Empty:
            pass
        self.root.after(25, self.poll)


if __name__ == "__main__":
    window = tk.Tk()
    Viewer(window)
    window.mainloop()
