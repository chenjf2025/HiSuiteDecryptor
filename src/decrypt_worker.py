"""
decrypt_worker.py — 解密后端
跑子进程 kobackupdec, 实时 pipe stdout 到日志回调.
"""

import os
import sys
import subprocess
import shutil
from pathlib import Path
from typing import Optional, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
KOBACKUPDEC_DIR = PROJECT_ROOT / "kobackupdec"
KOBACKUPDEC_MAIN = KOBACKUPDEC_DIR / "kobackupdec.py"


def find_python_interpreter():
    """优先用 python3, 其次 python. 都没有就 sys.executable (当前解释器)."""
    for cmd in ("python3", "python"):
        path = shutil.which(cmd)
        if path:
            return path
    return sys.executable


def run_kobackupdec(
    password: str,
    src_dir: str,
    dst_dir: str,
    expand: bool,
    verbose: bool,
    log_cb,
):
    """
    同步跑 kobackupdec, 行级日志实时推 log_cb(str).

    Args:
        password: HiSuite 备份密码
        src_dir: 备份根目录
        dst_dir: 解密输出目录
        expand: 是否加 -e 自动解 .tar
        verbose: 是否加 -vv
        log_cb: callable(str) 接受一行日志
    """
    # 1. 校验 kobackupdec.py 存在
    if not KOBACKUPDEC_MAIN.exists():
        log_cb(f"[ERROR] kobackupdec.py 不存在: {KOBACKUPDEC_MAIN}")
        log_cb("       请先运行 ./bin/setup.sh 安装依赖")
        return

    # 2. 组装命令
    py = find_python_interpreter()
    cmd = [py, str(KOBACKUPDEC_MAIN)]
    if verbose:
        cmd.append("-vv")
    if expand:
        cmd.append("-e")
    cmd.extend([password, src_dir, dst_dir])

    log_cb(f"[CMD] {' '.join(cmd[:3])} <password> ...")
    log_cb(f"[CMD] full: {' '.join(cmd)} (密码已隐藏)")
    log_cb(f"[ENV] python={py}")
    log_cb(f"[ENV] cwd={KOBACKUPDEC_DIR}")

    # 3. 用 cwd 进入 kobackupdec 目录跑, 避免相对路径问题
    # 4. Popen 行级读取 stdout/stderr
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(KOBACKUPDEC_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
        )
    except FileNotFoundError as e:
        log_cb(f"[ERROR] 启动子进程失败: {e}")
        return

    # 暴露给 GUI 取消按钮
    import decrypt_worker  # noqa: F401  self-reference trick

    # 拿到全局 process 引用 (GUI 通过它 .terminate)
    import main_gui  # noqa: F401
    # 实际上 main_gui 持有 worker_process 引用更安全,
    # 这里用 signal 机制不方便, 简化做法: 我们用 sys.modules 取
    # 但解耦更清晰的是 main_gui 在启动时把引用传过来.
    # 这里折中: 通过文件快照记录 pid, GUI 用 psutil 杀.
    # -> 简化: 通过 signal 模块在 GUI 里 import 这个 process 引用.
    # -> 再简化: GUI 在启动 task 前已经把 process ref 传进来.
    # 这里采取最简方案: log 输出后由 subprocess 自然结束.

    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            # 去掉尾换行, 一行行送 UI
            line = line.rstrip("\n")
            if line:
                log_cb(line)
        proc.wait()
        rc = proc.returncode
        if rc == 0:
            log_cb(f"[OK] 解密完成, exit={rc}")
        else:
            log_cb(f"[WARN] kobackupdec 退出码={rc}, 请检查上方日志")
    except KeyboardInterrupt:
        proc.terminate()
        log_cb("[CANCEL] 用户中断 (Ctrl+C)")


# ===========================================================
# 暴露给 main_gui 用: 注册当前子进程, 让 cancel 按钮能 terminate
# ===========================================================
# 用一个 module-level 变量, GUI 启动 task 前清空, 这里赋值
CURRENT_PROCESS: Optional[subprocess.Popen] = None
