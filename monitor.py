#!/usr/bin/env python3
"""
Xiaomi MiMo 100T 申请项目：系统资源监控 GUI
- CPU: 频率 + 占用率
- GPU: 频率 + 占用率 + 功耗 + 显存占用 (AMD GPU via sysfs)
- 内存 / 磁盘 / 网络
- CPU & GPU 实时占用图表
"""

import os
import time
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from collections import deque

import psutil

# ── GPU 路径 (AMD RX 580 / sysfs) ──────────────────────────────────────────
GPU_SYS = "/sys/class/drm/card0/device"
GPU_HWMON = f"{GPU_SYS}/hwmon/hwmon2"

def _r(path, fallback="0"):
    try:
        with open(path) as f:
            return f.read().strip()
    except Exception:
        return fallback

def gpu_freq_mhz():
    # sysfs reports in Hz; convert to MHz
    sclk = int(_r(f"{GPU_HWMON}/freq1_input", "0"))
    mclk = int(_r(f"{GPU_HWMON}/freq2_input", "0"))
    return sclk // 1_000_000, mclk // 1_000_000

def gpu_stats():
    try:
        busy    = int(_r(f"{GPU_SYS}/gpu_busy_percent", "0"))
        vram_u  = int(_r(f"{GPU_SYS}/mem_info_vram_used", "0"))
        vram_t  = int(_r(f"{GPU_SYS}/mem_info_vram_total", "1"))
        power_uw= int(_r(f"{GPU_HWMON}/power1_input", "0"))   # µW
        sclk, mclk = gpu_freq_mhz()
        return {
            "gpu_busy":   busy,
            "sclk_mhz":   sclk,
            "mclk_mhz":   mclk,
            "vram_used":  vram_u,
            "vram_total": vram_t,
            "power_w":    power_uw / 1_000_000,
        }
    except Exception:
        return None

# ── 进度条样式组件 ─────────────────────────────────────────────────────────
def bar_frame(parent, label, value, maxval=100):
    row = ttk.Frame(parent)
    ttk.Label(row, text=label, width=18, anchor="w").pack(side="left")
    pb = ttk.Progressbar(row, value=value, maximum=maxval, length=160, mode="determinate")
    pb.pack(side="left", padx=(4, 8))
    val_lbl = ttk.Label(row, text="0%", width=7, anchor="e")
    val_lbl.pack(side="left")
    row.pack(fill="x", pady=1)
    return pb, val_lbl

# ── 主窗口 ─────────────────────────────────────────────────────────────────
class MonitorApp:
    HISTORY = 60  # 图表历史秒数

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("系统资源监控 · lakitu")
        self.root.geometry("720x580")
        self.root.resizable(False, False)

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Title.TLabel", font=("Helvetica", 13, "bold"))
        style.configure("Mono.TLabel", font=("Courier New", 9))

        # ── 数据历史（deque） ────────────────────────────────────────────────
        self.cpu_hist  = deque([0.0] * self.HISTORY, maxlen=self.HISTORY)
        self.gpu_hist  = deque([0.0] * self.HISTORY, maxlen=self.HISTORY)

        self._build_ui()
        self.running = True
        self.lock = threading.Lock()

        # 启动采集线程
        self.thread = threading.Thread(target=self._poll, daemon=True)
        self.thread.start()

        self.root.after(500, self._update_ui)

    # ── UI 布局 ──────────────────────────────────────────────────────────────
    def _build_ui(self):
        left  = ttk.Frame(self.root, padding=(10, 6))
        right = ttk.Frame(self.root, padding=(6, 6))
        left.pack(side="left", fill="both", expand=True)
        right.pack(side="right", fill="both", expand=False)
        self._make_left(left)
        self._make_right(right)

    def _make_left(self, parent):
        ttk.Label(parent, text="系统资源监控", style="Title.TLabel").pack(anchor="w", pady=(0, 8))

        # ── CPU ────────────────────────────────────────────────────────────
        cpu_frame = ttk.LabelFrame(parent, text="CPU", padding=8)
        cpu_frame.pack(fill="x", pady=(0, 8), ipady=4)
        self.cpu_freq_lbl = ttk.Label(cpu_frame, text="频率: -- MHz", style="Mono.TLabel")
        self.cpu_freq_lbl.pack(anchor="w")
        self.cpu_pb, self.cpu_lbl = bar_frame(cpu_frame, "占用率", 0)
        self.cpu_cores_lbl = ttk.Label(cpu_frame, text="核心: --", style="Mono.TLabel")
        self.cpu_cores_lbl.pack(anchor="w", pady=(2,0))

        # ── GPU ────────────────────────────────────────────────────────────
        gpu_frame = ttk.LabelFrame(parent, text="GPU (AMD RX 580)", padding=8)
        gpu_frame.pack(fill="x", pady=(0, 8), ipady=4)
        self.gpu_sclk_lbl = ttk.Label(gpu_frame, text="SCLK: -- MHz   MCLK: -- MHz", style="Mono.TLabel")
        self.gpu_sclk_lbl.pack(anchor="w")
        self.gpu_pb, self.gpu_lbl = bar_frame(gpu_frame, "占用率", 0)
        self.gpu_power_lbl = ttk.Label(gpu_frame, text="功耗: -- W", style="Mono.TLabel")
        self.gpu_power_lbl.pack(anchor="w", pady=(2,0))
        self.gpu_vram_lbl  = ttk.Label(gpu_frame, text="显存: -- / -- GB", style="Mono.TLabel")
        self.gpu_vram_lbl.pack(anchor="w", pady=(2,0))

        # ── 内存 ────────────────────────────────────────────────────────────
        mem_frame = ttk.LabelFrame(parent, text="内存", padding=8)
        mem_frame.pack(fill="x", pady=(0, 8), ipady=4)
        self.mem_pb, self.mem_lbl = bar_frame(mem_frame, "已用", 0, psutil.virtual_memory().total)
        self.mem_total_lbl = ttk.Label(mem_frame, text="总计: -- GB", style="Mono.TLabel")
        self.mem_total_lbl.pack(anchor="w", pady=(2,0))

        # ── 磁盘 ────────────────────────────────────────────────────────────
        disk_frame = ttk.LabelFrame(parent, text="磁盘", padding=8)
        disk_frame.pack(fill="x", pady=(0, 8), ipady=4)
        self.disk_pb, self.disk_lbl = bar_frame(disk_frame, "已用", 0, 100)
        self.disk_rw_lbl = ttk.Label(disk_frame, text="读: -- MB/s  写: -- MB/s", style="Mono.TLabel")
        self.disk_rw_lbl.pack(anchor="w", pady=(2,0))

        # ── 网络 ────────────────────────────────────────────────────────────
        net_frame = ttk.LabelFrame(parent, text="网络", padding=8)
        net_frame.pack(fill="x", ipady=4)
        self.net_lbl = ttk.Label(net_frame, text="↑ -- KB/s  ↓ -- KB/s", style="Mono.TLabel")
        self.net_lbl.pack(anchor="w", pady=4)

    def _make_right(self, parent):
        ttk.Label(parent, text="实时图表", style="Title.TLabel").pack(anchor="w", pady=(0, 8))

        # Chart frame
        chart = ttk.Frame(parent, relief="sunken", borderwidth=1)
        chart.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(chart, width=330, height=420, bg="#1e1e1e", highlightthickness=0)
        self.canvas.pack()

        # Legend
        leg = ttk.Frame(parent)
        leg.pack(fill="x", pady=(4, 0))
        tk.Canvas(leg, width=12, height=12, bg="#3fb3ff", highlightthickness=0).pack(side="left", padx=(0,4))
        ttk.Label(leg, text="CPU").pack(side="left", padx=(0,12))
        tk.Canvas(leg, width=12, height=12, bg="#ff7c3f", highlightthickness=0).pack(side="left", padx=(0,4))
        ttk.Label(leg, text="GPU").pack(side="left")

    # ── 数据采集（后台线程） ─────────────────────────────────────────────────
    def _poll(self):
        prev_net = psutil.net_io_counters()
        prev_disk = psutil.disk_io_counters()
        time.sleep(1.0)

        while self.running:
            try:
                # CPU
                cpu_pct  = psutil.cpu_percent(interval=0.5)
                cpu_freq = psutil.cpu_freq()
                cpu_freq = cpu_freq.current if cpu_freq else 0

                # GPU
                gstats = gpu_stats()

                # Memory
                mem = psutil.virtual_memory()

                # Disk I/O
                disk_io  = psutil.disk_io_counters()
                disk_r   = (disk_io.read_bytes  - prev_disk.read_bytes)  / 1_048_576
                disk_w   = (disk_io.write_bytes - prev_disk.write_bytes) / 1_048_576
                prev_disk = disk_io

                # Network
                net_io   = psutil.net_io_counters()
                net_s    = (net_io.bytes_sent - prev_net.bytes_sent) / 1_024
                net_r    = (net_io.bytes_recv - prev_net.bytes_recv) / 1_024
                prev_net = net_io

                with self.lock:
                    self._data = {
                        "cpu_pct":   cpu_pct,
                        "cpu_freq":  cpu_freq,
                        "cpu_cores": psutil.cpu_count(),
                        "gpu_pct":   gstats["gpu_busy"] if gstats else 0,
                        "gpu_sclk":  gstats["sclk_mhz"] if gstats else 0,
                        "gpu_mclk":  gstats["mclk_mhz"] if gstats else 0,
                        "gpu_power": gstats["power_w"]  if gstats else 0,
                        "gpu_vram_u":gstats["vram_used"]  if gstats else 0,
                        "gpu_vram_t":gstats["vram_total"] if gstats else 1,
                        "mem_pct":   mem.percent,
                        "mem_used":  mem.used,
                        "mem_total": mem.total,
                        "disk_r":    disk_r,
                        "disk_w":    disk_w,
                        "net_s":     net_s,
                        "net_r":     net_r,
                    }
                    self.cpu_hist.append(cpu_pct)
                    self.gpu_hist.append(gstats["gpu_busy"] if gstats else 0)

            except Exception as e:
                print(f"[Monitor] poll error: {e}")

            time.sleep(1.0)

    # ── UI 刷新（主线程） ────────────────────────────────────────────────────
    def _update_ui(self):
        if not self.running:
            return
        try:
            with self.lock:
                d = self._data
            if d is None:
                self.root.after(200, self._update_ui)
                return
        except Exception:
            self.root.after(200, self._update_ui)
            return

        # CPU
        self.cpu_freq_lbl.config(text=f"频率: {d['cpu_freq']:.0f} MHz")
        self.cpu_pb["value"] = d["cpu_pct"]
        self.cpu_lbl.config(text=f"{d['cpu_pct']:.1f}%")
        self.cpu_cores_lbl.config(text=f"核心: {d['cpu_cores']}")

        # GPU
        self.gpu_sclk_lbl.config(text=f"SCLK: {d['gpu_sclk']} MHz   MCLK: {d['gpu_mclk']} MHz")
        self.gpu_pb["value"] = d["gpu_pct"]
        self.gpu_lbl.config(text=f"{d['gpu_pct']}%")
        self.gpu_power_lbl.config(text=f"功耗: {d['gpu_power']:.1f} W")
        vram_used = d["gpu_vram_u"] / 1_073_741_824
        vram_tot  = d["gpu_vram_t"] / 1_073_741_824
        self.gpu_vram_lbl.config(text=f"显存: {vram_used:.1f} / {vram_tot:.1f} GB")

        # Memory
        self.mem_pb["value"] = d["mem_pct"]
        self.mem_lbl.config(text=f"{d['mem_pct']:.1f}%")
        self.mem_total_lbl.config(text=f"总计: {d['mem_total']/1_073_741_824:.1f} GB")

        # Disk
        disk_usage = psutil.disk_usage("/")
        self.disk_pb["value"] = disk_usage.percent
        self.disk_lbl.config(text=f"{disk_usage.percent:.1f}%")
        self.disk_rw_lbl.config(text=f"读: {d['disk_r']:.1f} MB/s  写: {d['disk_w']:.1f} MB/s")

        # Network
        self.net_lbl.config(text=f"↑ {d['net_s']:.0f} KB/s  ↓ {d['net_r']:.0f} KB/s")

        # 图表
        self._draw_chart()

        self.root.after(200, self._update_ui)

    # ── 简易图表绘制 ─────────────────────────────────────────────────────────
    def _draw_chart(self):
        cw, ch = 330, 420
        self.canvas.delete("all")

        # 背景网格
        for y_pct in [25, 50, 75]:
            y = ch - int(ch * y_pct / 100)
            self.canvas.create_line(0, y, cw, y, fill="#2a2a2a", width=1)
            self.canvas.create_text(5, y - 3, text=f"{100-y_pct}%", fill="#666", font=("Courier New", 7))

        # CPU 曲线
        pts = self._curve_points(list(self.cpu_hist), ch, "#3fb3ff")
        self.canvas.create_line(pts, fill="#3fb3ff", width=1.5, smooth=True)
        # GPU 曲线
        pts = self._curve_points(list(self.gpu_hist), ch, "#ff7c3f")
        self.canvas.create_line(pts, fill="#ff7c3f", width=1.5, smooth=True)

    def _curve_points(self, values, height, color):
        n = len(values)
        if n < 2:
            return []
        max_v = 100.0
        x_step = 330 / (self.HISTORY - 1)
        pts = []
        for i, v in enumerate(values):
            x = int(i * x_step)
            y = int(height - (v / max_v) * (height - 10))
            pts.extend([x, y])
        return pts

    # ── 退出 ─────────────────────────────────────────────────────────────────
    def destroy(self):
        self.running = False


def main():
    root = tk.Tk()
    app = MonitorApp(root)
    root.protocol("WM_DELETE_WINDOW", lambda: (app.destroy(), root.destroy()))
    root.mainloop()


if __name__ == "__main__":
    main()
