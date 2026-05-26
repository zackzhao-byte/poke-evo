"""模块 E —— Showdown 子进程生命周期(同步,context-manager 协议)。

每实例 = 一个独立 Showdown 子进程,端口可显式指定或构造期自动挑空闲端口。
启动后轮询 TCP connect 直到端口监听就绪(超时 15s)。stop() 先 SIGTERM、
5s 超时后 SIGKILL;再确认端口已释放,否则报 RuntimeError。
atexit 钩子兜底防进程泄漏。

设计要点(对照 design.md §5.1):
  - "每进程一服务器 / 一端口" —— 本类是该模式的单元;Step 6 模块 G 在
    multiprocessing 子进程里各持一个该类实例,端口 = BASE_PORT + island_index。
  - 不复用 / 不池化 —— 一对一绑生命周期,简单到 Occam。
"""
from __future__ import annotations

import atexit
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import IO, Optional

_READY_TIMEOUT_S: float = 15.0
_READY_POLL_INTERVAL_S: float = 0.1
_STOP_GRACE_S: float = 5.0


def _pick_free_port() -> int:
    """让内核分配一个空闲 TCP 端口;close 后端口短时间内可用。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _tcp_ready(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.2)
        try:
            s.connect(("127.0.0.1", port))
            return True
        except (ConnectionRefusedError, socket.timeout, OSError):
            return False


class ShowdownServer:
    """本地 Pokémon Showdown 服务器子进程的同步包装。"""

    def __init__(
        self,
        exec_path: str | Path,
        port: Optional[int] = None,
        *,
        log_dir: Optional[Path] = None,
    ) -> None:
        self._exec_path = Path(exec_path)
        self._port = port if port is not None else _pick_free_port()
        self._proc: Optional[subprocess.Popen] = None
        if log_dir is not None:
            log_dir.mkdir(parents=True, exist_ok=True)
            self._log_dir = log_dir
        else:
            self._log_dir = Path(tempfile.mkdtemp(prefix="showdown-"))
        self._stdout_thread: Optional[threading.Thread] = None
        self._stderr_thread: Optional[threading.Thread] = None
        # 兜底杀进程:若实例未调 stop() 就被丢弃(如 crash),atexit 会 kill 子进程。
        # 每实例注册一条回调;stop() 后 _proc=None,回调变 no-op,无副作用。
        atexit.register(self._atexit_kill)

    @property
    def port(self) -> int:
        return self._port

    @property
    def log_dir(self) -> Path:
        return self._log_dir

    def start(self) -> None:
        if self._proc is not None:
            raise RuntimeError("ShowdownServer already started")
        if not self._exec_path.exists():
            raise FileNotFoundError(
                f"Showdown exec not found at {self._exec_path}; run scripts/setup_showdown.sh"
            )
        # --no-repl: Showdown REPL 用 UNIX socket,iCloud 路径含空格会 EINVAL;
        # 主服务器不依赖 REPL,关掉它消除 stderr 噪音(Task 1 实测发现)。
        # cwd=showdown 目录(关键):入口 `start` 会 ensureBuilt() → 判 `fs.existsSync('./dist')`
        #   是【相对本进程 CWD】的。若从项目根起子进程,'./dist'=项目根/dist(恒不存在)→
        #   每次启动都 `node build`;N 个服务器并发启动 = N 个 build 竞争写 vendor/dist,
        #   且 build >_READY_TIMEOUT_S 会触发 "did not become ready" abort 整个 run
        #   (2026-05-22 定位的 validate 全 0 同源 CWD bug)。设 cwd=vendor 后 './dist'
        #   解析到 vendor/dist(由 setup_showdown.sh 预构建,存在)→ ensureBuilt 跳过构建。
        #   (不传 --skip-build:保留 dist 万一缺失时的 build 兜底;server 每 run 仅起几次。)
        self._proc = subprocess.Popen(
            [str(self._exec_path), "start", "--no-security", "--no-repl",
             "--port", str(self._port)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(self._exec_path.parent),
            # bufsize=-1 (默认):binary PIPE 不支持 bufsize=1 行缓冲(Python 3 限制),
            # 用默认块缓冲即可,_drain 线程逐行读取依然正常。
        )
        # 异步抽 PIPE 防阻塞,落盘到 log_dir
        self._stdout_thread = threading.Thread(
            target=self._drain, args=(self._proc.stdout, self._log_dir / "stdout.log"),
            daemon=True,
        )
        self._stderr_thread = threading.Thread(
            target=self._drain, args=(self._proc.stderr, self._log_dir / "stderr.log"),
            daemon=True,
        )
        self._stdout_thread.start()
        self._stderr_thread.start()

        if not self._wait_ready(_READY_TIMEOUT_S):
            self.stop()
            raise RuntimeError(
                f"Showdown server did not become ready on port {self._port} "
                f"within {_READY_TIMEOUT_S}s. Logs in {self._log_dir}"
            )

    def _wait_ready(self, timeout: float) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            # 子进程提前死了就别再等
            if self._proc is not None and self._proc.poll() is not None:
                return False
            if _tcp_ready(self._port):
                return True
            time.sleep(_READY_POLL_INTERVAL_S)
        return False

    def stop(self) -> None:
        if self._proc is None:
            return
        try:
            if self._proc.poll() is None:
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=_STOP_GRACE_S)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait()
            # 端口释放确认
            if _tcp_ready(self._port):
                raise RuntimeError(
                    f"Showdown server stopped but port {self._port} still listening"
                )
        finally:
            self._proc = None

    def _drain(self, stream: IO[bytes], dest: Path) -> None:
        try:
            with open(dest, "ab") as f:
                for line in iter(stream.readline, b""):
                    f.write(line)
        except Exception:
            pass  # 主路径不依赖日志,落盘失败静默(诊断时手工看进程状态)

    def _atexit_kill(self) -> None:
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.kill()
            except Exception:
                pass

    def __enter__(self) -> "ShowdownServer":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.stop()
