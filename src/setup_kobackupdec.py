"""
setup_kobackupdec.py — 首次启动自动安装 kobackupdec
检查  ~/Projects/HiSuiteDecryptor/kobackupdec/  不存在时:
  1. git clone https://github.com/RealityNet/kobackupdec.git
  2. pip install -r requirements.txt
"""

import subprocess
import shutil
from pathlib import Path
from typing import Optional, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
KOBACKUPDEC_DIR = PROJECT_ROOT / "kobackupdec"
KOBACKUPDEC_MAIN = KOBACKUPDEC_DIR / "kobackupdec.py"


def _run(cmd: List[str], cwd: Optional[str] = None, log_cb=print) -> int:
    """小工具: 跑命令流式输出."""
    log_cb(f"[SETUP] $ {' '.join(cmd)}")
    try:
        proc = subprocess.run(
            cmd, cwd=cwd, text=True, capture_output=True
        )
        if proc.stdout:
            for line in proc.stdout.splitlines():
                log_cb(line)
        if proc.stderr:
            for line in proc.stderr.splitlines():
                log_cb(line)
        return proc.returncode
    except FileNotFoundError as e:
        log_cb(f"[SETUP] 命令不存在: {e}")
        return 127


def ensure_kobackupdec_ready(log_cb=print) -> bool:
    """
    入口. 返回 True = 已就绪, False = 失败.
    """
    if KOBACKUPDEC_MAIN.exists():
        log_cb("[SETUP] kobackupdec.py 已存在, 跳过安装")
        return True

    log_cb("[SETUP] kobackupdec 未安装, 开始初始化...")

    # 1. 查 git
    if shutil.which("git") is None:
        log_cb("[SETUP] ❌ 系统找不到 git, 请先安装 Xcode Command Line Tools")
        log_cb("       macOS: xcode-select --install")
        log_cb("       Windows: 安装 Git for Windows")
        return False

    # 2. 克隆
    rc = _run(
        [
            "git", "clone",
            "https://github.com/RealityNet/kobackupdec.git",
            str(KOBACKUPDEC_DIR),
        ],
        log_cb=log_cb,
    )
    if rc != 0:
        log_cb(f"[SETUP] ❌ git clone 失败 exit={rc}")
        return False

    # 3. 安装依赖
    req_file = KOBACKUPDEC_DIR / "requirements.txt"
    if req_file.exists():
        log_cb("[SETUP] 安装 kobackupdec 依赖 (pycryptodome 等)...")
        pip_cmd = shutil.which("pip3") or shutil.which("pip") or "pip"
        rc = _run(
            [pip_cmd, "install", "-r", str(req_file)],
            log_cb=log_cb,
        )
        if rc != 0:
            log_cb(f"[SETUP] ⚠️ pip install 退出码={rc}, 可手动重试")
    else:
        log_cb("[SETUP] kobackupdec 无 requirements.txt, 跳过 pip")

    # 4. 最终验证
    if KOBACKUPDEC_MAIN.exists():
        log_cb("[SETUP] ✅ kobackupdec 安装完成")
        return True
    log_cb("[SETUP] ❌ 安装失败")
    return False


if __name__ == "__main__":
    """单独跑这个文件可以调试安装."""
    ok = ensure_kobackupdec_ready(log_cb=print)
    print("OK" if ok else "FAIL")
    sys_exit = 0 if ok else 1
    import sys as _s
    _s.exit(sys_exit)
