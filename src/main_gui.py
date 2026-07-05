"""
HiSuite Backup Decryptor — main_gui.py
----------------------------------------
华为手机助手 (HiSuite) .enc 备份文件批量解密 GUI.

流程:
  1. 用户选目录 (备份目录) + 输密码
  2. UI 自动填默认输出目录 (父目录/<原名>_decrypted), 可改
  3. 点 [开始解密] → 后台子进程跑 kobackupdec.py
  4. stdout/stderr 实时推到日志 Text 控件

依赖:
  - Python 3.10+ (tkinter 标准库, Mac/Win/Linux 自带)
  - kobackupdec 工具 (首次启动自动 git clone)
  - pycryptodome  (kobackupdec 自己 require)
"""

import os
import sys
import threading
import subprocess
import queue
from pathlib import Path
from typing import Optional
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import webbrowser

# 项目根: HiSuiteDecryptor/
PROJECT_ROOT = Path(__file__).resolve().parent.parent
KOBACKUPDEC_DIR = PROJECT_ROOT / "kobackupdec"
KOBACKUPDEC_MAIN = KOBACKUPDEC_DIR / "kobackupdec.py"
SRC_DIR = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIR))

# 懒加载 (避免 GUI 启动时 pip/git 阻塞)
from setup_kobackupdec import ensure_kobackupdec_ready  # noqa: E402


class HiSuiteDecryptorApp:
    """主窗口类."""

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("HiSuite Backup Decryptor")
        self.root.geometry("720x560")
        self.root.minsize(640, 480)

        # 后台 worker 引用
        self.worker_thread: Optional[threading.Thread] = None
        self.worker_process: Optional[subprocess.Popen] = None
        self.log_queue: queue.Queue = queue.Queue()

        # 变量
        self.var_src_dir = tk.StringVar()
        self.var_password = tk.StringVar()
        self.var_dst_dir = tk.StringVar()
        self.var_expand = tk.BooleanVar(value=True)   # -e
        self.var_verbose = tk.BooleanVar(value=True)  # -vv

        # 绑定 src_dir 变化, 自动算 dst_dir
        self.var_src_dir.trace_add("write", self._on_src_dir_change)

        self._build_ui()

        # 启动期后台检查 kobackupdec 是否就绪
        self.after_id = self.root.after(200, self._poll_log_queue_and_check_ready)

    # ===========================================================
    # UI 构造
    # ===========================================================

    def _build_ui(self):
        pad = {"padx": 12, "pady": 6}

        # ---- 顶部: 备份目录 ----
        frm_src = ttk.LabelFrame(self.root, text="① 备份目录 (含 .enc + info.xml)")
        frm_src.pack(fill="x", **pad)

        ttk.Entry(frm_src, textvariable=self.var_src_dir).pack(
            side="left", fill="x", expand=True, padx=8, pady=8
        )
        ttk.Button(frm_src, text="浏览...", command=self._pick_src_dir).pack(
            side="left", padx=8, pady=8
        )

        # ---- 中部: 密码 ----
        frm_pwd = ttk.LabelFrame(self.root, text="② 加密密码 (HiSuite 备份时设置的密码)")
        frm_pwd.pack(fill="x", **pad)

        ttk.Entry(frm_pwd, textvariable=self.var_password, show="*").pack(
            fill="x", padx=8, pady=8
        )

        # ---- 输出目录 ----
        frm_dst = ttk.LabelFrame(self.root, text="③ 输出目录 (解密后保存)")
        frm_dst.pack(fill="x", **pad)

        ttk.Entry(frm_dst, textvariable=self.var_dst_dir).pack(
            side="left", fill="x", expand=True, padx=8, pady=8
        )
        ttk.Button(frm_dst, text="修改...", command=self._pick_dst_dir).pack(
            side="left", padx=8, pady=8
        )

        # ---- 选项 ----
        frm_opts = ttk.LabelFrame(self.root, text="④ 选项")
        frm_opts.pack(fill="x", **pad)

        ttk.Checkbutton(
            frm_opts, text="-e 自动解包 .tar 还原 SQLite/原始文件",
            variable=self.var_expand
        ).pack(anchor="w", padx=8, pady=2)

        ttk.Checkbutton(
            frm_opts, text="-vv 详细日志 (调试时勾上)",
            variable=self.var_verbose
        ).pack(anchor="w", padx=8, pady=2)

        # ---- 日志区 ----
        frm_log = ttk.LabelFrame(self.root, text="⑤ 解密进度日志")
        frm_log.pack(fill="both", expand=True, **pad)

        self.txt_log = scrolledtext.ScrolledText(
            frm_log, height=15, wrap="word", state="disabled"
        )
        self.txt_log.pack(fill="both", expand=True, padx=8, pady=8)

        # ---- 底部按钮 ----
        frm_btn = ttk.Frame(self.root)
        frm_btn.pack(fill="x", padx=12, pady=(0, 12))

        self.btn_start = ttk.Button(
            frm_btn, text="开始解密", command=self._on_start_click
        )
        self.btn_start.pack(side="left", padx=(0, 8))

        self.btn_cancel = ttk.Button(
            frm_btn, text="取消", command=self._on_cancel_click, state="disabled"
        )
        self.btn_cancel.pack(side="left", padx=(0, 8))

        ttk.Button(
            frm_btn, text="打开输出目录", command=self._open_dst_dir
        ).pack(side="left", padx=(0, 8))

        ttk.Button(
            frm_btn, text="关于", command=self._show_about
        ).pack(side="right")

    # ===========================================================
    # 事件: 选目录
    # ===========================================================

    def _pick_src_dir(self):
        d = filedialog.askdirectory(
            title="选择 HiSuite 备份目录",
            initialdir=self.var_src_dir.get() or str(Path.home())
        )
        if d:
            self.var_src_dir.set(d)

    def _pick_dst_dir(self):
        d = filedialog.askdirectory(
            title="选择解密输出目录",
            initialdir=self.var_dst_dir.get() or str(Path.home())
        )
        if d:
            self.var_dst_dir.set(d)

    def _on_src_dir_change(self, *_args):
        """src_dir 一改, 自动算 dst_dir = 父目录/<原名>_decrypted."""
        src = self.var_src_dir.get().strip()
        if not src:
            return
        src_path = Path(src)
        if not src_path.exists() or not src_path.is_dir():
            return
        # 只在 dst_dir 为空或跟着 src 联动时才覆盖
        cur_dst = self.var_dst_dir.get().strip()
        suggested = str(src_path.parent / f"{src_path.name}_decrypted")
        # 如果当前 dst 是空的, 或者当前 dst 是基于旧 src 自动算的, 都覆盖
        if not cur_dst:
            self.var_dst_dir.set(suggested)
        else:
            # 简单启发: 包含 src_path.name 在 dst 里就视为联动
            if src_path.name in cur_dst:
                self.var_dst_dir.set(suggested)

    # ===========================================================
    # 事件: 开始解密
    # ===========================================================

    def _on_start_click(self):
        # 1. 校验输入
        src = self.var_src_dir.get().strip()
        pwd = self.var_password.get()
        dst = self.var_dst_dir.get().strip()

        if not src:
            messagebox.showerror("错误", "请选择备份目录")
            return
        if not Path(src).exists():
            messagebox.showerror("错误", f"目录不存在:\n{src}")
            return
        if not pwd:
            messagebox.showerror("错误", "请输入加密密码")
            return
        if not dst:
            messagebox.showerror("错误", "输出目录为空")
            return

        dst_path = Path(dst)
        if dst_path.exists() and any(dst_path.iterdir()):
            if not messagebox.askyesno(
                "输出目录非空",
                f"输出目录已存在且非空:\n{dst}\n\n"
                "继续可能覆盖已有文件.\n确定继续吗?"
            ):
                return
        dst_path.mkdir(parents=True, exist_ok=True)

        # 2. 校验是否扫描到 .enc
        enc_files = list(Path(src).rglob("*.enc"))
        self._log(f"[扫描] 找到 {len(enc_files)} 个 .enc 加密文件")
        if not enc_files:
            messagebox.showwarning(
                "警告", f"目录 {src} 下未找到 .enc 文件\n请确认是否为 HiSuite 备份根目录"
            )

        # 3. 切换按钮态
        self.btn_start.config(state="disabled")
        self.btn_cancel.config(state="normal")
        self._log(f"[启动] 密码长度={len(pwd)}, 输出={dst}")

        # 4. 后台线程跑 subprocess
        from decrypt_worker import run_kobackupdec

        def task():
            try:
                run_kobackupdec(
                    password=pwd,
                    src_dir=src,
                    dst_dir=dst,
                    expand=self.var_expand.get(),
                    verbose=self.var_verbose.get(),
                    log_cb=self.log_queue.put,
                )
            except Exception as e:
                self.log_queue.put(("ERROR", f"Worker 异常: {e}"))
            finally:
                self.log_queue.put(("DONE", None))

        self.worker_thread = threading.Thread(target=task, daemon=True)
        self.worker_thread.start()

    def _on_cancel_click(self):
        if self.worker_process and self.worker_process.poll() is None:
            self._log("[取消] 终止子进程...")
            try:
                self.worker_process.terminate()
            except Exception:
                pass

    # ===========================================================
    # 日志队列消费 (TK 主循环里每秒轮询)
    # ===========================================================

    def _poll_log_queue_and_check_ready(self):
        """100ms tick: 消费日志队列 + 检查首启动依赖."""
        try:
            while True:
                item = self.log_queue.get_nowait()
                if isinstance(item, tuple) and len(item) == 2 and item[0] == "DONE":
                    self._on_worker_done()
                    continue
                if isinstance(item, tuple) and len(item) == 2 and item[0] == "ERROR":
                    self._log(item[1])
                    self._on_worker_done()
                    continue
                # 普通日志行
                self._log(str(item))
        except queue.Empty:
            pass
        self.after_id = self.root.after(100, self._poll_log_queue_and_check_ready)

    def _on_worker_done(self):
        self.btn_start.config(state="normal")
        self.btn_cancel.config(state="disabled")
        self._log("[完成] 解密流程结束. 可点 '打开输出目录' 查看.")

    def _log(self, msg: str):
        self.txt_log.config(state="normal")
        self.txt_log.insert("end", msg + "\n")
        self.txt_log.see("end")
        self.txt_log.config(state="disabled")

    # ===========================================================
    # 其他
    # ===========================================================

    def _open_dst_dir(self):
        dst = self.var_dst_dir.get().strip()
        if not dst:
            messagebox.showwarning("提示", "输出目录未设置")
            return
        if not Path(dst).exists():
            messagebox.showerror("错误", f"目录不存在: {dst}")
            return
        # 跨平台打开
        sysname = sys.platform
        try:
            if sysname == "darwin":
                subprocess.run(["open", dst], check=True)
            elif sysname.startswith("win"):
                os.startfile(dst)  # type: ignore[attr-defined]
            else:
                subprocess.run(["xdg-open", dst], check=True)
        except Exception as e:
            messagebox.showerror("打开失败", f"无法打开目录: {e}")

    def _show_about(self):
        text = (
            "HiSuite Backup Decryptor\n\n"
            "基于开源工具 kobackupdec (RealityNet)\n"
            "https://github.com/RealityNet/kobackupdec\n\n"
            f"项目路径: {PROJECT_ROOT}\n"
            f"kobackupdec: {'已就绪' if KOBACKUPDEC_MAIN.exists() else '未就绪'}"
        )
        messagebox.showinfo("关于", text)


def main():
    root = tk.Tk()

    # 跨平台一致风格
    try:
        ttk.Style().theme_use("clam")
    except Exception:
        pass

    app = HiSuiteDecryptorApp(root)

    # 启动时异步检查 kobackupdec 依赖, 不阻塞 UI
    threading.Thread(
        target=lambda: ensure_kobackupdec_ready(log_cb=app.log_queue.put),
        daemon=True,
    ).start()

    root.mainloop()


if __name__ == "__main__":
    main()
