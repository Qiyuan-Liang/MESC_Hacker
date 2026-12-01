"""Read-only Python viewer for manually acquired MESc recordings.

Mandatory: Do not modify ANY existing MES program, code, or installation file.
This GUI has no motion, acquisition, illumination or MESc-save command. It only
lists existing open recordings and exports selected inactive units locally.
"""

import argparse
import hashlib
import json
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import numpy as np
from PIL import Image, ImageTk

from femtoapi_reader import PROJECT_ROOT, ReadOnlyFemtoAPI, download_recording


class RecordingBrowser:
    def __init__(self, root, manifest=None):
        self.root = root
        self.messages = queue.Queue()
        self.busy = False
        self.directory = None
        self.manifest = None
        self.volumes = {}
        self.photo = None
        self.unit_rows = {}
        self.status = tk.StringVar(value="Acquire in MES, then refresh and select a recording.")
        self.channel = tk.StringVar()
        self.plane = tk.IntVar(value=0)
        root.title("MES recording browser - read only")
        root.geometry("1060x850")
        root.minsize(900, 760)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(2, weight=1)
        bar = ttk.Frame(root, padding=10)
        bar.grid(row=0, column=0, sticky="ew")
        self.refresh_button = ttk.Button(bar, text="Refresh recordings", command=self.refresh)
        self.refresh_button.pack(side="left")
        self.export_button = ttk.Button(bar, text="Load and export selected", command=self.export_selected)
        self.export_button.pack(side="left", padx=10)
        ttk.Label(bar, text="Acquisition stays in MES. This window only reads data.").pack(side="left", padx=8)
        columns = ("handle", "date", "kind", "mode", "shape")
        self.tree = ttk.Treeview(root, columns=columns, show="headings", height=7, selectmode="browse")
        for column, text, width in [("handle", "Unit", 100), ("date", "Recorded", 240),
                                    ("kind", "Acquisition", 130), ("mode", "Z mode", 100),
                                    ("shape", "Size X x Y x Z", 160)]:
            self.tree.heading(column, text=text)
            self.tree.column(column, width=width)
        self.tree.grid(row=1, column=0, sticky="ew", padx=10)
        viewer = ttk.Frame(root, padding=10)
        viewer.grid(row=2, column=0, sticky="nsew")
        viewer.columnconfigure(0, weight=1)
        viewer.rowconfigure(2, weight=1)
        options = ttk.Frame(viewer)
        options.grid(row=0, column=0, sticky="ew")
        ttk.Label(options, text="Channel").pack(side="left")
        self.channel_box = ttk.Combobox(options, textvariable=self.channel, state="readonly", width=16)
        self.channel_box.pack(side="left", padx=8)
        self.channel_box.bind("<<ComboboxSelected>>", lambda _event: self.render())
        self.plane_label = ttk.Label(options, text="No recording loaded")
        self.plane_label.pack(side="left", padx=12)
        self.slider = tk.Scale(viewer, from_=0, to=0, orient="horizontal", variable=self.plane,
                               command=lambda _value: self.render(), showvalue=False)
        self.slider.grid(row=1, column=0, sticky="ew")
        self.picture = ttk.Label(viewer, anchor="center")
        self.picture.grid(row=2, column=0, sticky="nsew")
        self.detail = ttk.Label(viewer, text="", wraplength=990, justify="left")
        self.detail.grid(row=3, column=0, sticky="ew", pady=(5, 0))
        ttk.Label(root, textvariable=self.status, padding=10, wraplength=1000).grid(row=3, column=0, sticky="ew")
        self.root.after(100, self.poll)
        if manifest:
            self.open_export(manifest)

    def start_worker(self, work):
        if self.busy:
            return
        self.busy = True
        self.refresh_button.configure(state="disabled")
        self.export_button.configure(state="disabled")

        def run():
            api = ReadOnlyFemtoAPI()
            try:
                api.connect()
                work(api)
            except Exception as failure:
                self.messages.put(("error", str(failure)))
            finally:
                api.close()
                self.messages.put(("done", None))

        threading.Thread(target=run, daemon=True).start()

    def refresh(self):
        self.status.set("Reading the list of open recordings...")
        self.start_worker(lambda api: self.messages.put(("inventory", api.inventory())))

    def export_selected(self):
        selection = self.tree.selection()
        if not selection:
            self.status.set("Select a recording first.")
            return
        unit = self.unit_rows[selection[0]]
        self.status.set(f"Reading unit {unit}; the source recording will not be changed.")

        def work(api):
            path, _manifest = download_recording(api, unit,
                progress=lambda done, total: self.messages.put(("progress", (done, total))))
            self.messages.put(("export", path / "manifest.json"))

        self.start_worker(work)

    def poll(self):
        try:
            while True:
                kind, payload = self.messages.get_nowait()
                if kind == "inventory":
                    self.tree.delete(*self.tree.get_children())
                    self.unit_rows.clear()
                    for file in payload:
                        for record in file["units"]:
                            base = record["base"]
                            row = self.tree.insert("", "end", values=(record["handle"],
                                base.get("measurementDate", ""), base.get("methodType", ""),
                                base.get("zMode", ""), " x ".join(map(str, base.get("logicalDimSizes", [])))))
                            self.unit_rows[row] = record["handle"]
                    self.status.set(f"Found {len(self.unit_rows)} recording(s). Select an inactive unit to load.")
                elif kind == "export":
                    try:
                        self.open_export(payload)
                    except Exception as failure:
                        self.status.set(str(failure))
                        messagebox.showerror("Local export could not be loaded", str(failure), parent=self.root)
                elif kind == "progress":
                    self.status.set(f"Reading channel planes: {payload[0]} / {payload[1]}")
                elif kind == "error":
                    self.status.set(payload)
                    messagebox.showerror("Read failed", payload, parent=self.root)
                elif kind == "done":
                    self.busy = False
                    self.refresh_button.configure(state="normal")
                    self.export_button.configure(state="normal")
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def open_export(self, path):
        path = Path(path).resolve()
        manifest = json.loads(path.read_text(encoding="utf-8"))
        if manifest.get("status") != "export_verified":
            raise ValueError("Only a verified local export can be viewed")
        volumes = {}
        for channel in manifest["channels"]:
            data_path = (path.parent / channel["file"]).resolve()
            if data_path.parent != path.parent:
                raise ValueError("Export array must be beside its manifest")
            if hashlib.sha256(data_path.read_bytes()).hexdigest() != channel["sha256"]:
                raise ValueError("Export checksum differs from its manifest")
            data = np.load(data_path, allow_pickle=False)
            if list(data.shape) != channel["shapeZYX"] or data.ndim != 3:
                raise ValueError("Export array shape differs from its manifest")
            key = f"{channel['name']} (channel {channel['index']})"
            low, high = np.percentile(data, [1, 99])
            volumes[key] = (data, float(low), float(max(high, low + 1)))
        self.directory, self.manifest, self.volumes = path.parent, manifest, volumes
        self.channel_box.configure(values=list(volumes))
        self.channel.set(next(iter(volumes)))
        self.slider.configure(to=next(iter(volumes.values()))[0].shape[0]-1)
        self.plane.set(0)
        base = manifest["metadata"]["BaseUnitMetadata"]
        mode = base.get("zMode", "unknown")
        self.detail.configure(text=f"Unit {manifest['sourceUnit']} | Z mode: {mode} | "
            f"Display contrast uses the channel's 1-99% range; raw uint16/float data are unchanged.\n"
            f"Local copy: {path.parent}\nThis export does not save the source MESc file.")
        self.status.set("Verified local export loaded. Use the slider to inspect planes.")
        self.render()

    def render(self):
        if self.channel.get() not in self.volumes:
            return
        volume, low, high = self.volumes[self.channel.get()]
        plane = min(max(self.plane.get(), 0), volume.shape[0]-1)
        image = np.clip((volume[plane].astype(float)-low)/(high-low)*255, 0, 255).astype("uint8")
        preview = Image.fromarray(image)
        preview.thumbnail((650, 470))
        self.photo = ImageTk.PhotoImage(preview)
        self.picture.configure(image=self.photo)
        self.plane_label.configure(text=f"Plane {plane+1} / {volume.shape[0]} | raw range "
                                  f"{volume[plane].min():g} - {volume[plane].max():g}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="Open an existing verified local export")
    args = parser.parse_args()
    root = tk.Tk()
    RecordingBrowser(root, args.manifest)
    root.mainloop()


if __name__ == "__main__":
    main()
