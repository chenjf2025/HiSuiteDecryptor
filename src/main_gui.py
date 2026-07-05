"""
main_gui.py — HiSuite Backup Decryptor (V2 重设计版)

设计目标:
  - 莫兰迪 (Morandi) 配色: 灰绿/灰粉/雾蓝/雾霾, 高级清雅
  - 上下双进度条: 顶部 determinate (X/Y 文件), 底部 indeterminate (动画 "解密中")
  - worker 数字面板: 实时显示 CPU 核数 / 并行 worker 数 / 速度 / ETA
  - 卡片式布局: 每个 LabelFrame 圆角 + 内部 padding + 柔和阴影色
  - 多进程并行: ProcessPoolExecutor 并发跑多个 .enc (老板 8 核 → 4-8 workers)

调用链:
  GUI.start() → worker_thread → decrypt_worker.run_parallel_decrypt()
                                                  ↓
                                  progress_cb 推到 GUI 主循环
"""

import os
import sys
import json
import threading
import queue
import time
from pathlib import Path
from typing import Optional
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext, font as tkfont

# ==========================================================
# 项目根路径
# ==========================================================
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
COLORS_FILE = SRC_DIR / "colors.json"

sys.path.insert(0, str(SRC_DIR))

# ==========================================================
# 颜色加载 (从 colors.json 读 hex, 直接做 bg/fg)
# ==========================================================
def load_colors() -> dict:
    """加载 colors.json → {name: hex}, 失败回退默认."""
    defaults = {
        "bg_page": "#FAF8F4",
        "bg_card": "#FFFFFF",
        "accent": "#7A8B6F",
        "text_primary": "#3D3D3A",
        "text_secondary": "#8A8680",
    }
    if not COLORS_FILE.exists():
        return defaults
    try:
        d = json.load(open(COLORS_FILE))["color"]
        return {c["name"]: c["value"] for c in d}
    except Exception:
        return defaults

C = load_colors()


# ==========================================================
# 主窗口
# ==========================================================
class HiSuiteDecryptorApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("HiSuite Backup Decryptor")
        self.root.geometry("780x720")
        self.root.minsize(700, 640)
        self.root.configure(bg=C["bg_page"])

        # 状态变量
        self.var_src_dir = tk.StringVar()
        self.var_password = tk.StringVar()
        self.var_dst_dir = tk.StringVar()
        self.var_expand = tk.BooleanVar(value=True)
        self.var_verbose = tk.BooleanVar(value=True)
        self.var_workers = tk.IntVar(value=4)

        self.var_progress_pct = tk.DoubleVar(value=0.0)
        self.var_progress_text = tk.StringVar(value="等待开始")
        self.var_stats = tk.StringVar(value="0 / 0 文件  ·  0 ok / 0 fail  ·  -- workers")

        # 后台任务
        self.task_thread: Optional[threading.Thread] = None
        self.cancel_flag = False
        self.task_done = threading.Event()
        self.event_queue: queue.Queue = queue.Queue()

        # 自动联动 src → dst
        self.var_src_dir.trace_add("write", self._on_src_dir_change)
        self.var_dst_dir.trace_add("write", self._on_dst_dir_change)  # 阻止循环触发

        self._build_fonts()
        self._build_style()
        self._build_ui()

        # 主循环 poll 事件队列
        self.root.after(80, self._poll_event_queue)

    # ----------------------------------------------------------
    # 字体 + ttk 主题
    # ----------------------------------------------------------
    def _build_fonts(self):
        # Mac 系统字体, 走 PingFang / Hiragino, 优雅清晰
        # 注: macOS Tk 的 weight 只接受 'normal' / 'bold', 'medium'/'semibold' 不识别
        self.font_title = tkfont.Font(family="SF Pro Display", size=22, weight="bold")
        self.font_subtitle = tkfont.Font(family="SF Pro Text", size=12, weight="normal")
        self.font_section = tkfont.Font(family="SF Pro Display", size=13, weight="bold")
        self.font_label = tkfont.Font(family="SF Pro Text", size=11)
        self.font_label_muted = tkfont.Font(family="SF Pro Text", size=10)
        self.font_mono = tkfont.Font(family="SF Mono", size=10)
        self.font_btn = tkfont.Font(family="SF Pro Text", size=12, weight="bold")
        self.font_btn_large = tkfont.Font(family="SF Pro Display", size=13, weight="bold")

    def _build_style(self):
        """配置 ttk 全局样式, 莫兰迪主题."""
        s = ttk.Style()
        # macOS 默认 aqua 不支持太多样式自定义, 用 clam
        s.theme_use("clam")

        # Frame: 透明
        s.configure("TFrame", background=C["bg_page"])
        s.configure("Card.TFrame", background=C["bg_card"], relief="flat")

        # LabelFrame: 莫兰迪 card
        s.configure(
            "Card.TLabelframe",
            background=C["bg_card"],
            borderwidth=0,
            relief="flat",
        )
        s.configure(
            "Card.TLabelframe.Label",
            background=C["bg_card"],
            foreground=C["text_secondary"],
            font=self.font_section,
            padding=(0, 0, 0, 4),
        )

        # Label
        s.configure(
            "TLabel",
            background=C["bg_page"],
            foreground=C["text_primary"],
            font=self.font_label,
        )
        s.configure(
            "Card.TLabel",
            background=C["bg_card"],
            foreground=C["text_primary"],
            font=self.font_label,
        )
        s.configure(
            "Muted.TLabel",
            background=C["bg_card"],
            foreground=C["text_secondary"],
            font=self.font_label_muted,
        )
        s.configure(
            "Title.TLabel",
            background=C["bg_page"],
            foreground=C["text_primary"],
            font=self.font_title,
        )
        s.configure(
            "Subtitle.TLabel",
            background=C["bg_page"],
            foreground=C["text_secondary"],
            font=self.font_subtitle,
        )
        s.configure(
            "Mono.TLabel",
            background=C["bg_card"],
            foreground=C["text_primary"],
            font=self.font_mono,
        )
        s.configure(
            "Stats.TLabel",
            background=C["bg_card"],
            foreground=C["text_secondary"],
            font=self.font_mono,
        )

        # Entry 输入框 (Entry 是 tk widget, ttk 风格受限, 用 card 配色)
        s.configure(
            "Card.TEntry",
            fieldbackground=C["bg_input"],
            foreground=C["text_primary"],
            borderwidth=1,
            relief="flat",
            padding=8,
            insertcolor=C["accent"],
        )

        # Button: 主操作 (accent sage)
        s.configure(
            "Primary.TButton",
            background=C["accent"],
            foreground=C["text_inverse"],
            borderwidth=0,
            focusthickness=0,
            padding=(20, 10),
            font=self.font_btn_large,
        )
        s.map(
            "Primary.TButton",
            background=[
                ("active", C["accent_hover"]),
                ("pressed", C["accent_pressed"]),
                ("disabled", C["disabled"]),
            ],
            foreground=[("disabled", C["disabled_text"])],
        )

        # Button: 次操作 (白底描边)
        s.configure(
            "Secondary.TButton",
            background=C["bg_card"],
            foreground=C["text_primary"],
            borderwidth=1,
            relief="solid",
            bordercolor=C["divider_strong"],
            padding=(16, 8),
            font=self.font_btn,
        )
        s.map(
            "Secondary.TButton",
            background=[("active", C["bg_card_hover"])],
        )

        # Button: 危险 (取消)
        s.configure(
            "Danger.TButton",
            background=C["bg_card"],
            foreground=C["danger"],
            borderwidth=1,
            relief="solid",
            bordercolor=C["danger"],
            padding=(16, 8),
            font=self.font_btn,
        )
        s.map(
            "Danger.TButton",
            background=[("active", C["bg_card_hover"])],
            foreground=[("active", C["danger_hover"])],
        )

        # Checkbutton: 莫兰迪色
        s.configure(
            "TCheckbutton",
            background=C["bg_card"],
            foreground=C["text_primary"],
            font=self.font_label,
            focuscolor=C["bg_card"],
            indicatorcolor=C["bg_card"],
        )
        s.map(
            "TCheckbutton",
            indicatorcolor=[("selected", C["accent"])],
            background=[("active", C["bg_card"])],
        )

        # Progressbar: 莫兰迪雾蓝
        s.configure(
            "Morandi.Horizontal.TProgressbar",
            troughcolor=C["progress_track"],
            background=C["progress_fill"],
            bordercolor=C["progress_track"],
            lightcolor=C["progress_fill"],
            darkcolor=C["progress_fill"],
            thickness=10,
        )

    # ----------------------------------------------------------
    # UI 构造
    # ----------------------------------------------------------
    def _build_ui(self):
        # ==========================================
        # 1. Header 区域 (标题 + 副标题)
        # ==========================================
        header = ttk.Frame(self.root)
        header.pack(fill="x", padx=40, pady=(32, 20))

        ttk.Label(
            header, text="HiSuite Backup Decryptor", style="Title.TLabel"
        ).pack(anchor="w")

        ttk.Label(
            header,
            text="华为手机助手 .enc 备份文件批量解密  ·  多进程并行  ·  AES-256",
            style="Subtitle.TLabel",
        ).pack(anchor="w", pady=(4, 0))

        # ==========================================
        # 2. 配置卡片 (备份目录 + 密码 + 输出目录 + 选项)
        # ==========================================
        cfg_card = ttk.LabelFrame(
            self.root, text="  ① 解密配置  ", style="Card.TLabelframe"
        )
        cfg_card.pack(fill="x", padx=40, pady=(0, 16), ipadx=20, ipady=16)

        # --- 备份目录 ---
        ttk.Label(cfg_card, text="备份目录", style="Card.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 6)
        )
        src_frame = ttk.Frame(cfg_card, style="Card.TFrame")
        src_frame.grid(row=1, column=0, sticky="ew", pady=(0, 16))
        src_frame.columnconfigure(0, weight=1)

        # tk.Entry 走 card 风格 (tk 自带 Entry 比 ttk.Entry 易调)
        src_entry = tk.Entry(
            src_frame,
            textvariable=self.var_src_dir,
            font=self.font_mono,
            bg=C["bg_input"],
            fg=C["text_primary"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=C["divider_strong"],
            highlightcolor=C["accent"],
            insertbackground=C["accent"],
            bd=0,
        )
        src_entry.grid(row=0, column=0, sticky="ew", ipady=8, padx=(0, 8))

        self.btn_browse_src = ttk.Button(
            src_frame, text="浏览…", style="Secondary.TButton", command=self._pick_src_dir
        )
        self.btn_browse_src.grid(row=0, column=1)

        # --- 加密密码 ---
        ttk.Label(cfg_card, text="加密密码 (HiSuite 备份密码)", style="Card.TLabel").grid(
            row=2, column=0, sticky="w", pady=(0, 6)
        )
        pwd_entry = tk.Entry(
            cfg_card,
            textvariable=self.var_password,
            show="●",
            font=self.font_mono,
            bg=C["bg_input"],
            fg=C["text_primary"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=C["divider_strong"],
            highlightcolor=C["accent"],
            insertbackground=C["accent"],
            bd=0,
        )
        pwd_entry.grid(row=3, column=0, sticky="ew", ipady=8, pady=(0, 16))

        # --- 输出目录 ---
        ttk.Label(cfg_card, text="输出目录", style="Card.TLabel").grid(
            row=4, column=0, sticky="w", pady=(0, 6)
        )
        dst_frame = ttk.Frame(cfg_card, style="Card.TFrame")
        dst_frame.grid(row=5, column=0, sticky="ew", pady=(0, 16))
        dst_frame.columnconfigure(0, weight=1)

        dst_entry = tk.Entry(
            dst_frame,
            textvariable=self.var_dst_dir,
            font=self.font_mono,
            bg=C["bg_input"],
            fg=C["text_primary"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=C["divider_strong"],
            highlightcolor=C["accent"],
            insertbackground=C["accent"],
            bd=0,
        )
        dst_entry.grid(row=0, column=0, sticky="ew", ipady=8, padx=(0, 8))

        ttk.Button(
            dst_frame, text="修改…", style="Secondary.TButton", command=self._pick_dst_dir
        ).grid(row=0, column=1)

        # --- 选项 (一行) ---
        opts_frame = ttk.Frame(cfg_card, style="Card.TFrame")
        opts_frame.grid(row=6, column=0, sticky="ew")

        ttk.Checkbutton(
            opts_frame,
            text="自动解 .tar  (-e)",
            variable=self.var_expand,
            style="TCheckbutton",
        ).pack(side="left", padx=(0, 20))

        ttk.Checkbutton(
            opts_frame,
            text="详细日志  (-vv)",
            variable=self.var_verbose,
            style="TCheckbutton",
        ).pack(side="left", padx=(0, 20))

        # 并发数
        workers_inner = ttk.Frame(opts_frame, style="Card.TFrame")
        workers_inner.pack(side="right")
        ttk.Label(
            workers_inner, text="并发进程:", style="Muted.TLabel"
        ).pack(side="left", padx=(0, 6))
        workers_spin = ttk.Spinbox(
            workers_inner,
            from_=1,
            to=16,
            textvariable=self.var_workers,
            width=4,
            font=self.font_mono,
            style="Card.TEntry",
        )
        workers_spin.pack(side="left")

        cfg_card.columnconfigure(0, weight=1)

        # ==========================================
        # 3. 进度卡 (双进度条 + 实时统计)
        # ==========================================
        prog_card = ttk.LabelFrame(
            self.root, text="  ② 解密进度  ", style="Card.TLabelframe"
        )
        prog_card.pack(fill="x", padx=40, pady=(0, 16), ipadx=20, ipady=16)

        # 顶部 determinate 进度条 (文件 X/Y)
        top_row = ttk.Frame(prog_card, style="Card.TFrame")
        top_row.pack(fill="x", pady=(0, 8))

        ttk.Label(top_row, text="📂 文件进度", style="Card.TLabel").pack(side="left")

        self.lbl_pct = ttk.Label(
            top_row,
            textvariable=self.var_progress_text,
            style="Mono.TLabel",
        )
        self.lbl_pct.pack(side="right")

        # 文件进度条
        self.progress_files = ttk.Progressbar(
            prog_card,
            orient="horizontal",
            mode="determinate",
            maximum=100,
            variable=self.var_progress_pct,
            style="Morandi.Horizontal.TProgressbar",
        )
        self.progress_files.pack(fill="x", pady=(0, 16))

        # 底部 indeterminate 进度条 ("解密中"动画)
        bot_row = ttk.Frame(prog_card, style="Card.TFrame")
        bot_row.pack(fill="x", pady=(0, 8))

        ttk.Label(bot_row, text="⚙️ 实时活动", style="Card.TLabel").pack(side="left")

        self.lbl_activity = ttk.Label(
            bot_row, text="待机", style="Muted.TLabel"
        )
        self.lbl_activity.pack(side="right")

        self.progress_activity = ttk.Progressbar(
            prog_card,
            orient="horizontal",
            mode="indeterminate",
            style="Morandi.Horizontal.TProgressbar",
        )
        self.progress_activity.pack(fill="x", pady=(0, 12))

        # 统计条
        ttk.Label(
            prog_card,
            textvariable=self.var_stats,
            style="Stats.TLabel",
        ).pack(anchor="w")

        # ==========================================
        # 4. 日志卡
        # ==========================================
        log_card = ttk.LabelFrame(
            self.root, text="  ③ 解密日志  ", style="Card.TLabelframe"
        )
        log_card.pack(fill="both", expand=True, padx=40, pady=(0, 16), ipadx=20, ipady=16)

        # Text 用 tk (颜色 tag 支持好)
        self.txt_log = scrolledtext.ScrolledText(
            log_card,
            height=10,
            wrap="word",
            state="disabled",
            font=self.font_mono,
            bg=C["bg_input"],
            fg=C["text_primary"],
            relief="flat",
            highlightthickness=1,
            highlightbackground=C["divider"],
            highlightcolor=C["accent"],
            bd=0,
            padx=12,
            pady=12,
            spacing1=2,
            spacing3=2,
        )
        self.txt_log.pack(fill="both", expand=True)

        # log 颜色 tag
        self.txt_log.tag_config("info", foreground=C["log_info"])
        self.txt_log.tag_config("ok", foreground=C["success"])
        self.txt_log.tag_config("warn", foreground=C["log_warn"])
        self.txt_log.tag_config("error", foreground=C["log_error"])
        self.txt_log.tag_config("debug", foreground=C["log_debug"])
        self.txt_log.tag_config("meta", foreground=C["log_meta"], font=self.font_mono)
        self.txt_log.tag_config("title", foreground=C["text_primary"], font=self.font_btn)

        # ==========================================
        # 5. 操作栏 (开始 / 取消 / 打开输出)
        # ==========================================
        action_bar = ttk.Frame(self.root, style="TFrame")
        action_bar.pack(fill="x", padx=40, pady=(0, 28))

        self.btn_start = ttk.Button(
            action_bar,
            text="开始解密",
            style="Primary.TButton",
            command=self._on_start_click,
        )
        self.btn_start.pack(side="left", padx=(0, 12))

        self.btn_cancel = ttk.Button(
            action_bar,
            text="取消",
            style="Danger.TButton",
            command=self._on_cancel_click,
            state="disabled",
        )
        self.btn_cancel.pack(side="left", padx=(0, 12))

        ttk.Button(
            action_bar,
            text="📂  打开输出目录",
            style="Secondary.TButton",
            command=self._open_dst_dir,
        ).pack(side="left")

        ttk.Button(
            action_bar,
            text="关于",
            style="Secondary.TButton",
            command=self._show_about,
        ).pack(side="right")

    # ----------------------------------------------------------
    # 事件: 选目录
    # ----------------------------------------------------------
    def _pick_src_dir(self):
        d = filedialog.askdirectory(
            title="选择 HiSuite 备份目录",
            initialdir=self.var_src_dir.get() or str(Path.home()),
        )
        if d:
            self.var_src_dir.set(d)

    def _pick_dst_dir(self):
        d = filedialog.askdirectory(
            title="选择解密输出目录",
            initialdir=self.var_dst_dir.get() or str(Path.home()),
        )
        if d:
            self.var_dst_dir.set(d)

    def _on_src_dir_change(self, *_args):
        src = self.var_src_dir.get().strip()
        if not src:
            return
        src_path = Path(src)
        if not src_path.exists() or not src_path.is_dir():
            return
        cur_dst = self.var_dst_dir.get().strip()
        suggested = str(src_path.parent / f"{src_path.name}_decrypted")
        if not cur_dst or src_path.name in cur_dst:
            self.var_dst_dir.set(suggested)

    def _on_dst_dir_change(self, *_args):
        # 占位, 防 trace 循环
        pass

    # ----------------------------------------------------------
    # 事件: 开始解密
    # ----------------------------------------------------------
    def _on_start_click(self):
        src = self.var_src_dir.get().strip()
        pwd = self.var_password.get()
        dst = self.var_dst_dir.get().strip()

        if not src or not Path(src).exists():
            messagebox.showerror("配置错误", "请选择有效的备份目录")
            return
        if not pwd:
            messagebox.showerror("配置错误", "请输入加密密码")
            return
        if not dst:
            messagebox.showerror("配置错误", "输出目录不能为空")
            return

        dst_path = Path(dst)
        if dst_path.exists() and any(dst_path.iterdir()):
            if not messagebox.askyesno(
                "输出目录非空",
                f"输出目录已存在且非空:\n{dst}\n\n继续可能覆盖已有文件.\n确定继续吗?",
            ):
                return
        dst_path.mkdir(parents=True, exist_ok=True)

        # 启动期探测 (后台线程异步跑, 不阻塞 UI)
        from setup_kobackupdec import ensure_kobackupdec_ready

        def task():
            try:
                # 1. 确保依赖
                ready = ensure_kobackupdec_ready(log_cb=lambda m: self.event_queue.put(("log", m, "info")))
                if not ready:
                    self.event_queue.put(("log", "[FAIL] 依赖未就绪, 终止", "error"))
                    self.event_queue.put(("done", None, None))
                    return

                # 2. 启动并行解密
                from decrypt_worker import run_parallel_decrypt

                t0 = time.time()
                self.event_queue.put(("start_activity", None, None))

                stats = run_parallel_decrypt(
                    password=pwd,
                    src_dir=src,
                    dst_dir=dst,
                    expand=self.var_expand.get(),
                    verbose=self.var_verbose.get(),
                    workers=self.var_workers.get(),
                    log_cb=lambda m: self.event_queue.put(("log", m, "info")),
                    progress_cb=lambda d, t, cur: self.event_queue.put(("progress", (d, t, cur), None)),
                    cancel_check=lambda: self.cancel_flag,
                )

                # 3. 完成
                self.event_queue.put(("done", stats, None))
            except Exception as e:
                self.event_queue.put(("log", f"[WORKER EXCEPTION] {e}", "error"))
                self.event_queue.put(("done", None, None))

        self.cancel_flag = False
        self.task_done.clear()
        self.task_thread = threading.Thread(target=task, daemon=True)
        self.task_thread.start()

        # UI 切到 running
        self.btn_start.config(state="disabled")
        self.btn_cancel.config(state="normal")
        self.progress_activity.start(80)  # indeterminate 动画
        self.lbl_activity.config(text="解密中…")
        self.var_stats.set(f"启动中…  workers={self.var_workers.get()}")

    def _on_cancel_click(self):
        if self.task_thread and self.task_thread.is_alive():
            self.cancel_flag = True
            self.btn_cancel.config(state="disabled")
            self.lbl_activity.config(text="正在取消…")
            self._log_meta("[CANCEL] 用户点击取消, 等当前 worker 完成退出…")

    # ----------------------------------------------------------
    # 事件队列消费 (主循环)
    # ----------------------------------------------------------
    def _poll_event_queue(self):
        try:
            while True:
                event, payload, tag = self.event_queue.get_nowait()
                if event == "log":
                    self._log(payload, tag or "info")
                elif event == "progress":
                    done, total, cur = payload
                    pct = (done / total * 100) if total > 0 else 0
                    self.var_progress_pct.set(pct)
                    self.var_progress_text.set(f"{done} / {total}  ({pct:.1f}%)")
                    ok = int(self.var_stats.get().split("ok")[0].split()[-1]) if "ok" in self.var_stats.get() else 0
                    fail = max(0, done - ok)
                    self.var_stats.set(
                        f"{done} / {total} 文件  ·  {ok} ok / {fail} fail  ·  {self.var_workers.get()} workers"
                    )
                    if cur:
                        self.lbl_activity.config(text=f"解密中: {cur[:40]}")
                elif event == "start_activity":
                    self.lbl_activity.config(text="扫描 + 解密中…")
                elif event == "done":
                    self._on_task_done(payload)
        except queue.Empty:
            pass
        self.root.after(80, self._poll_event_queue)

    def _on_task_done(self, stats):
        self.btn_start.config(state="normal")
        self.btn_cancel.config(state="disabled")
        self.progress_activity.stop()
        if stats:
            total = stats.get("total", 0)
            ok = stats.get("ok", 0)
            fail = stats.get("fail", 0)
            elapsed = stats.get("elapsed_sec", 0)
            canceled = stats.get("canceled", False)
            if canceled:
                self.lbl_activity.config(text=f"已取消  ({ok + fail} / {total} 完成)")
            else:
                self.lbl_activity.config(text=f"完成  ✓")
                self.var_progress_pct.set(100.0)
                self.var_progress_text.set(f"{total} / {total}  (100%)")
            self.var_stats.set(
                f"{total} 文件  ·  {ok} ok / {fail} fail  ·  {elapsed:.1f}s  ·  {self.var_workers.get()} workers"
            )
            self._log_title(
                f"{'[CANCELED]' if canceled else '[DONE]'} {ok} ok / {fail} fail / {total} total  ({elapsed:.1f}s)"
            )
        else:
            self.lbl_activity.config(text="异常终止")

    # ----------------------------------------------------------
    # log 推送 (UI 不卡)
    # ----------------------------------------------------------
    def _log(self, msg: str, tag: str = "info"):
        self.txt_log.config(state="normal")
        self.txt_log.insert("end", msg + "\n", tag)
        self.txt_log.see("end")
        self.txt_log.config(state="disabled")

    def _log_meta(self, msg: str):
        self._log(msg, "meta")

    def _log_title(self, msg: str):
        self.txt_log.config(state="normal")
        self.txt_log.insert("end", "\n" + msg + "\n", "title")
        self.txt_log.see("end")
        self.txt_log.config(state="disabled")

    # ----------------------------------------------------------
    # 其他
    # ----------------------------------------------------------
    def _open_dst_dir(self):
        dst = self.var_dst_dir.get().strip()
        if not dst:
            messagebox.showwarning("提示", "输出目录未设置")
            return
        if not Path(dst).exists():
            messagebox.showerror("错误", f"目录不存在: {dst}")
            return
        try:
            if sys.platform == "darwin":
                import subprocess
                subprocess.run(["open", dst], check=True)
            elif sys.platform.startswith("win"):
                os.startfile(dst)  # type: ignore[attr-defined]
            else:
                import subprocess
                subprocess.run(["xdg-open", dst], check=True)
        except Exception as e:
            messagebox.showerror("打开失败", f"无法打开目录: {e}")

    def _show_about(self):
        text = (
            "HiSuite Backup Decryptor v2\n\n"
            "基于开源工具 kobackupdec (RealityNet)\n"
            "https://github.com/RealityNet/kobackupdec\n\n"
            f"工程: {PROJECT_ROOT}\n"
            f"kobackupdec: {'已就绪' if (PROJECT_ROOT / 'kobackupdec' / 'kobackupdec.py').exists() else '未就绪'}"
        )
        messagebox.showinfo("关于", text)


def main():
    root = tk.Tk()

    app = HiSuiteDecryptorApp(root)

    # 异步依赖检查 (不阻塞 UI)
    def async_check():
        try:
            from setup_kobackupdec import ensure_kobackupdec_ready
            ensure_kobackupdec_ready(log_cb=lambda m: app.event_queue.put(("log", m, "meta")))
            app.event_queue.put(("log", "[READY] 依赖就绪", "ok"))
        except Exception as e:
            app.event_queue.put(("log", f"[SETUP ERROR] {e}", "error"))

    threading.Thread(target=async_check, daemon=True).start()

    root.mainloop()


if __name__ == "__main__":
    main()