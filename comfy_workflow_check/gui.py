"""Small dependency-free desktop UI; the Tk package is optional."""
from __future__ import annotations

import json
import queue
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .cli import load_object_info, render_text, run_checks
from .h3 import timeline


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.paths: list[Path] = []
        self.info_path: str | None = None
        self.results: list[dict] = []
        self.events: queue.Queue = queue.Queue()
        self.running = False
        root.title("Comfy Workflow Check | 工作流预检")
        root.geometry("1000x690")
        root.minsize(700, 475)
        pane = ttk.Frame(root, padding=14)
        pane.pack(fill="both", expand=True)
        toolbar = ttk.Frame(pane)
        toolbar.pack(fill="x")
        ttk.Button(toolbar, text="选择 JSON / Files", command=self.choose).pack(side="left")
        ttk.Button(toolbar, text="节点快照 / object_info", command=self.choose_info).pack(side="left", padx=6)
        self.go = ttk.Button(toolbar, text="开始检查 / Check", command=self.check)
        self.go.pack(side="left")
        ttk.Button(toolbar, text="保存报告 / Save JSON", command=self.save).pack(side="right")
        self.status = tk.StringVar(value="选择工作流 JSON（不会修改文件）/ Select JSON files (read-only)")
        ttk.Label(pane, textvariable=self.status, wraplength=920).pack(anchor="w", pady=10)
        self.redact = tk.BooleanVar(value=False)
        ttk.Checkbutton(pane, text="报告隐藏文件名 / Redact filenames",
                        variable=self.redact).pack(anchor="w")
        calc = ttk.LabelFrame(pane, text="H3 时长计算 / Timeline", padding=8)
        calc.pack(fill="x", pady=8)
        ttk.Label(calc, text="秒 / Seconds:").pack(side="left")
        self.duration = tk.StringVar(value="10")
        ttk.Entry(calc, width=9, textvariable=self.duration).pack(side="left", padx=6)
        ttk.Button(calc, text="计算 / Calculate", command=self.calculate).pack(side="left")
        self.timeline = tk.StringVar(value="")
        ttk.Label(calc, textvariable=self.timeline).pack(side="left", padx=10)
        self.calculate()
        box = ttk.Frame(pane)
        box.pack(fill="both", expand=True)
        self.output = tk.Text(box, wrap="word", font=("TkFixedFont", 10), state="disabled")
        scroll = ttk.Scrollbar(box, command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.output.pack(side="left", fill="both", expand=True)

    def choose(self):
        files = filedialog.askopenfilenames(title="ComfyUI JSON", filetypes=[("JSON", "*.json"), ("All files", "*")])
        if files:
            self.paths = [Path(x) for x in files]
            self.status.set(f"已选择 / Selected: {len(self.paths)} file(s)")

    def choose_info(self):
        path = filedialog.askopenfilename(title="Local object_info JSON (Cancel to clear)",
                                         filetypes=[("JSON", "*.json")])
        self.info_path = path or None
        self.status.set("已配置节点快照 / Snapshot selected" if path else "未配置节点快照 / No snapshot")

    def calculate(self):
        try:
            r = timeline(self.duration.get())
            self.timeline.set(
                f"{r['snapped_frames']} frames | 0 / {r['middle_index']} / {r['last_index']} "
                f"| {r['seconds_at_model_fps']:.3f}s @24fps" +
                (" | outside trained range" if r["outside_documented_trained_range"] else ""))
        except ValueError:
            self.timeline.set("输入 0–150 秒 / Enter >0 and <=150 seconds")

    def write(self, text: str):
        self.output.config(state="normal")
        self.output.delete("1.0", "end")
        self.output.insert("end", text)
        self.output.config(state="disabled")

    def check(self):
        if self.running or not self.paths:
            return
        self.running = True
        self.go.configure(state="disabled")
        self.status.set("正在检查 / Checking...")
        files, snapshot, redact = self.paths[:], self.info_path, self.redact.get()

        def work():
            try:
                info = load_object_info(snapshot)
                self.events.put(("ok", run_checks(files, info, redact)))
            except (OSError, ValueError, RecursionError) as exc:
                self.events.put(("error", type(exc).__name__))
        threading.Thread(target=work, daemon=True).start()
        self.root.after(30, self.poll)

    def poll(self):
        try:
            state, result = self.events.get_nowait()
        except queue.Empty:
            self.root.after(30, self.poll)
            return
        self.running = False
        self.go.configure(state="normal")
        if state == "ok":
            self.results = result
            self.write(render_text(result))
            self.status.set(f"完成 / Done: {len(result)} file(s); "
                            f"{sum(x['errors'] for x in result)} errors, "
                            f"{sum(x['warnings'] for x in result)} warnings")
        else:
            self.results = []
            self.write(f"检查失败 / Check failed ({result})")
            self.status.set("无法加载 / Could not load input")

    def save(self):
        if not self.results:
            return
        target = filedialog.asksaveasfilename(defaultextension=".json",
                                             filetypes=[("JSON", "*.json")])
        if target:
            try:
                dest = Path(target).resolve()
                protected = {p.resolve() for p in self.paths}
                if self.info_path:
                    protected.add(Path(self.info_path).resolve())
                if dest in protected:
                    messagebox.showerror("Not saved", "Report must not overwrite an input.")
                    return
                # Never overwrite an existing file, even if the dialog offers to.
                with dest.open("x", encoding="utf-8") as stream:
                    json.dump(self.results, stream, ensure_ascii=False, indent=2)
                self.status.set("报告已保存 / Report saved")
            except FileExistsError:
                messagebox.showerror("Not saved", "Choose a new filename; existing files are protected.")
            except OSError:
                messagebox.showerror("Not saved", "Cannot write the selected report file.")


def launch(selftest: str | None = None) -> int:
    root = tk.Tk()
    if selftest:
        root.withdraw()
    app = App(root)
    if selftest:
        app.paths = [Path(selftest)]
        app.go.invoke()
        deadline = time.monotonic() + 15
        while app.running and time.monotonic() < deadline:
            root.update()
            time.sleep(0.03)
        ok = not app.running and bool(app.results) and "Total:" in app.output.get("1.0", "end")
        result = app.results[0] if ok else None
        root.destroy()
        print(json.dumps({"gui_check": ok, "errors": result["errors"] if result else None}))
        return 0 if ok else 1
    root.mainloop()
    return 0
