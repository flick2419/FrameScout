"""Review YOLO boxes in a flat images/train or images/val folder."""

import argparse
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import yaml
from PIL import Image, ImageTk


def normalized(x1, y1, x2, y2, w, h):
    return (
        (x1 + x2) / (2 * w),
        (y1 + y2) / (2 * h),
        abs(x2 - x1) / w,
        abs(y2 - y1) / h,
    )


class Editor:
    def __init__(self, root, config, split):
        self.root = root
        data = yaml.safe_load(config.read_text(encoding="utf8"))
        folder = Path(data.get("path", config.parent.resolve()))
        self.labels = folder / "labels" / split
        self.labels.mkdir(exist_ok=True, parents=True)
        self.files = sorted(
            f
            for f in (folder / "images" / split).iterdir()
            if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
        )
        if not self.files:
            raise ValueError("No images in split")
        self.names = [data["names"][i] for i in range(len(data["names"]))]
        bar = ttk.Frame(root, padding=8)
        bar.pack(fill="x")
        self.cls = ttk.Combobox(bar, values=self.names, state="readonly")
        self.cls.current(0)
        self.cls.pack(side="left")
        ttk.Button(bar, text="Skip changes", command=self.advance).pack(side="right")
        ttk.Button(bar, text="Save and next", command=self.save).pack(
            side="right", padx=8
        )
        ttk.Label(
            bar, text="Drag to draw. Right-click inside a box to remove it."
        ).pack(side="left", padx=10)
        self.canvas = tk.Canvas(
            root, width=960, height=560, highlightthickness=0, bg="#101923"
        )
        self.canvas.pack()
        self.canvas.bind("<Button-1>", self.start)
        self.canvas.bind("<B1-Motion>", self.drag)
        self.canvas.bind("<ButtonRelease-1>", self.finish)
        self.canvas.bind("<Button-3>", self.remove)
        self.index = -1
        self.advance()

    def advance(self):
        self.index += 1
        if self.index == len(self.files):
            self.root.destroy()
            return
        f = self.files[self.index]
        self.root.title(
            f"FrameScout  /  {self.index + 1} of {len(self.files)}  /  {f.name}"
        )
        with Image.open(f) as im:
            im.thumbnail((960, 560))
            self.w, self.h = im.size
            self.image = ImageTk.PhotoImage(im)
        self.target = self.labels / (f.stem + ".txt")
        self.boxes = []
        if self.target.exists():
            for row in self.target.read_text().splitlines():
                if row.strip():
                    cls, x, y, w, h = row.split()
                    self.boxes.append(
                        (int(cls), float(x), float(y), float(w), float(h))
                    )
        self.draw()

    def draw(self):
        c = self.canvas
        c.delete("all")
        c.create_image(0, 0, image=self.image, anchor="nw")
        for cls, x, y, w, h in self.boxes:
            left, top = (x - w / 2) * self.w, (y - h / 2) * self.h
            c.create_rectangle(
                left,
                top,
                left + w * self.w,
                top + h * self.h,
                outline="#47ffac",
                width=2,
            )
            c.create_text(left, top, text=self.names[cls], anchor="nw", fill="#47ffac")

    def point(self, event):
        return max(0, min(event.x, self.w)), max(0, min(event.y, self.h))

    def start(self, event):
        self.origin = self.point(event)

    def drag(self, event):
        self.canvas.delete("draft")
        self.canvas.create_rectangle(
            *self.origin, *self.point(event), outline="orange", tags="draft"
        )

    def finish(self, event):
        box = normalized(*self.origin, *self.point(event), self.w, self.h)
        if box[2] * self.w >= 2 and box[3] * self.h >= 2:
            self.boxes.append((self.cls.current(), *box))
        self.draw()

    def remove(self, event):
        inside = [
            (w * h, i)
            for i, (_, x, y, w, h) in enumerate(self.boxes)
            if abs(event.x / self.w - x) <= w / 2 and abs(event.y / self.h - y) <= h / 2
        ]
        if inside:
            self.boxes.pop(min(inside)[1])
            self.draw()

    def save(self):
        rows = [" ".join(map(str, box)) + "\n" for box in self.boxes]
        temp = self.target.with_suffix(".txt.tmp")
        temp.write_text("".join(rows), encoding="utf8")
        temp.replace(self.target)
        self.advance()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("--split", choices=["train", "val"], default="val")
    args = parser.parse_args()
    window = tk.Tk()
    Editor(window, args.config, args.split)
    window.mainloop()
