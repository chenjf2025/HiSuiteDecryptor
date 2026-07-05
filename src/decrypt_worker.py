"""
decrypt_worker.py — 多进程并行解密后端
基于 ProcessPoolExecutor 并发跑 kobackupdec.py, 每个 .enc 一个独立子进程.
进度通过回调函数 push 到 GUI 队列.
"""

import os
import sys
import subprocess
import shutil
import time
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor, as_completed
from typing import Optional, Callable, Dict, List, Tuple
from multiprocessing import cpu_count

PROJECT_ROOT = Path(__file__).resolve().parent.parent
KOBACKUPDEC_DIR = PROJECT_ROOT / "kobackupdec"
KOBACKUPDEC_MAIN = KOBACKUPDEC_DIR / "kobackupdec.py"


def find_python_interpreter() -> str:
    """优先用 python3, 其次 python. 都没有就 sys.executable (当前解释器)."""
    for cmd in ("python3", "python"):
        path = shutil.which(cmd)
        if path:
            return path
    return sys.executable


# ==========================================================
# 单文件解密 worker (在子进程里跑)
# ==========================================================
def decrypt_single_file(
    enc_file: str,
    password: str,
    dst_root: str,
    expand: bool,
    verbose: bool,
    py: str,
) -> Tuple[str, bool, str, float]:
    """
    解密单个 .enc 文件.

    Returns:
        (file_path, ok, message, elapsed_sec)
    """
    start = time.time()
    enc_path = Path(enc_file)
    # 输出路径: 保持原目录结构, 把 .enc 改成无后缀 (kobackupdec 自己加 .tar)
    rel = enc_path.relative_to(enc_path.parents[len(enc_path.parents) - 2]) if False else enc_path.name
    out_dir = Path(dst_root)

    cmd = [py, str(KOBACKUPDEC_MAIN)]
    if verbose:
        cmd.append("-vv")
    if expand:
        cmd.append("-e")
    cmd.extend([password, str(enc_path.parent), str(out_dir)])

    try:
        proc = subprocess.run(
            cmd,
            cwd=str(KOBACKUPDEC_DIR),
            capture_output=True,
            text=True,
            timeout=300,  # 单文件 5 分钟超时
        )
        ok = (proc.returncode == 0)
        msg = (proc.stderr or proc.stdout or "").strip().split("\n")[-1][:200] if not ok else "OK"
        return (str(enc_file), ok, msg, time.time() - start)
    except subprocess.TimeoutExpired:
        return (str(enc_file), False, "TIMEOUT (>300s)", time.time() - start)
    except Exception as e:
        return (str(enc_file), False, f"ERROR: {e}", time.time() - start)


# ==========================================================
# 主调度: 扫描 + 并行 + 进度回调
# ==========================================================
def scan_enc_files(src_dir: str) -> List[Path]:
    """扫描目录下所有 .enc 文件 (递归)."""
    src = Path(src_dir)
    return sorted(src.rglob("*.enc"))


def run_parallel_decrypt(
    password: str,
    src_dir: str,
    dst_dir: str,
    expand: bool,
    verbose: bool,
    workers: int,
    log_cb: Callable,
    progress_cb: Optional[Callable] = None,
    cancel_check: Optional[Callable] = None,
) -> Dict:
    """
    并行解密入口.

    Args:
        password: HiSuite 备份密码
        src_dir: 备份根目录
        dst_dir: 输出根目录
        expand: -e 自动解 .tar
        verbose: -vv 详细日志
        workers: 并行进程数 (老板机器通常 4-8)
        log_cb: 日志回调 fn(str)
        progress_cb: 进度回调 fn(done, total, current_file) — 给主进度条
        cancel_check: fn() -> bool, 返回 True 中止

    Returns:
        {"total": N, "ok": N_ok, "fail": N_fail, "elapsed_sec": T, "canceled": bool}
    """
    py = find_python_interpreter()

    if not KOBACKUPDEC_MAIN.exists():
        log_cb(f"[ERROR] kobackupdec.py 不存在: {KOBACKUPDEC_MAIN}")
        log_cb("       请先运行 ./bin/setup.sh 或重新启动 GUI 自动安装")
        return {"total": 0, "ok": 0, "fail": 0, "elapsed_sec": 0, "canceled": False}

    # 1. 扫描
    enc_files = scan_enc_files(src_dir)
    total = len(enc_files)
    log_cb(f"[SCAN] 找到 {total} 个 .enc 文件 @ {src_dir}")
    log_cb(f"[ENV] python={py}")
    log_cb(f"[ENV] workers={workers} (CPU 核心={cpu_count()})")
    log_cb(f"[CMD] kobackupdec.py {('-vv' if verbose else '')} {('-e' if expand else '')} <password> <src> <dst>")

    if total == 0:
        log_cb("[WARN] 没有 .enc 文件, 请检查备份目录")
        return {"total": 0, "ok": 0, "fail": 0, "elapsed_sec": 0, "canceled": False}

    Path(dst_dir).mkdir(parents=True, exist_ok=True)

    # 2. 推送初始进度
    if progress_cb:
        progress_cb(0, total, "")

    # 3. 并行执行
    ok_count = 0
    fail_count = 0
    canceled = False
    done_count = 0
    t_start = time.time()

    with ProcessPoolExecutor(max_workers=workers) as pool:
        futures = {
            pool.submit(
                decrypt_single_file,
                str(f),
                password,
                dst_dir,
                expand,
                verbose,
                py,
            ): f
            for f in enc_files
        }

        fname = ""
        ok = False
        msg = "no-result"
        elapsed = 0.0
        for future in as_completed(futures):
            # 取消检查
            if cancel_check and cancel_check():
                log_cb("[CANCEL] 用户中止, 终止未完成任务...")
                canceled = True
                # 取消所有未启动的 future
                for fut in futures:
                    if not fut.done():
                        fut.cancel()
                break

            try:
                enc_file, ok, msg, elapsed = future.result()
                done_count += 1
                fname = Path(enc_file).name
            except Exception as e:
                done_count += 1
                fail_count += 1
                fname = "exception"
                ok = False
                msg = str(e)
                log_cb(f"[{done_count}/{total}] ✗ EXCEPTION: {e}")

            if ok:
                ok_count += 1
                log_cb(f"[{done_count}/{total}] ✓ {fname}  ({elapsed:.1f}s)")
            else:
                # 仅在 try 块失败 (msg 已设) 时打印, exception 分支已单独打印
                if fname != "exception":
                    fail_count += 1
                    log_cb(f"[{done_count}/{total}] ✗ {fname}: {msg}")

            if progress_cb:
                progress_cb(done_count, total, fname)

    elapsed_total = time.time() - t_start

    log_cb("")
    log_cb("=" * 60)
    if canceled:
        log_cb(f"[CANCELED] 已中止: 完成 {done_count}/{total}")
    else:
        log_cb(f"[DONE] 全部完成: {ok_count} ok / {fail_count} fail / {total} total")
    log_cb(f"[TIME] 总耗时 {elapsed_total:.1f}s ({elapsed_total/60:.1f} min)")
    if total > 0:
        log_cb(f"[SPEED] 平均 {elapsed_total/total:.2f}s/file, 并发 {workers} workers")
    log_cb("=" * 60)

    return {
        "total": total,
        "ok": ok_count,
        "fail": fail_count,
        "elapsed_sec": elapsed_total,
        "canceled": canceled,
    }