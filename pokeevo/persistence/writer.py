"""EvolutionLogWriter —— 演化日志写入。

设计要点(对应 spec §3、§5):
- role="manager":主进程,负责 meta / timeline / global hof / migrations
- role="island":岛子进程,负责自己的 generation detail / island hof
- 跨进程不加锁,靠文件分工 + 进程隔离;越权调用方法直接 AssertionError
- JSONL 用 append+flush(不 fsync);整代 JSON 用 write+rename 原子
"""
from __future__ import annotations

import dataclasses
import json
import os
from pathlib import Path
from typing import IO, Any, Literal

import orjson

from pokeevo.logging_setup import get_logger
from pokeevo.persistence.schema import (
    GenerationDetail,
    GenerationSummary,
    HallOfFameEvent,
    MigrationEvent,
    RunMeta,
)

_logger = get_logger("persistence.writer")

Role = Literal["manager", "island"]


class EvolutionLogWriter:
    """演化日志写入器。每进程持有一个;不可跨进程共享实例。"""

    _VALID_ROLES: tuple[Role, ...] = ("manager", "island")

    def __init__(
        self,
        run_dir: Path | str,
        role: Role,
        *,
        island_id: int | None = None,
        resume: bool = False,
    ) -> None:
        if role not in self._VALID_ROLES:
            raise ValueError(f"role must be one of {self._VALID_ROLES}, got {role!r}")
        if role == "manager" and island_id is not None:
            raise ValueError("manager role must not pass island_id")
        if role == "island" and island_id is None:
            raise ValueError("island role requires island_id (int)")

        self._role: Role = role
        self._island_id: int | None = island_id
        self._run_dir = Path(run_dir)
        self._closed = False
        self._meta_written = False

        if resume:
            self._meta_written = True

        # run_dir 创建 / 非空检查:manager 是 run 的创建者,拒绝复用已有 run;
        # island 在子进程后启动,manager 已经写过 meta,run_dir 必然非空 —— 容忍。
        # resume=True 时跳过非空守卫,允许续写既有 run_dir。
        if self._run_dir.exists():
            if role == "manager" and not resume and any(self._run_dir.iterdir()):
                raise FileExistsError(
                    f"run_dir {self._run_dir} already exists and is non-empty"
                )
        else:
            self._run_dir.mkdir(parents=True)

        # 子目录(无论 role 都建齐,reader 不区分写入者)
        for sub in ("generations", "halloffame", "cache", "logs", "replays"):
            (self._run_dir / sub).mkdir(exist_ok=True)

        # append-only 句柄,按 role 打开不同文件
        self._append_handles: dict[str, IO[bytes]] = {}
        if role == "manager":
            self._append_handles["timeline"] = self._open_append("timeline.jsonl")
            self._append_handles["global_hof"] = self._open_append(
                Path("halloffame") / "global.jsonl"
            )
            self._append_handles["migrations"] = self._open_append("migrations.jsonl")
        else:
            if island_id is None:
                raise AssertionError("island role requires island_id (int) — already validated above")
            self._append_handles["island_hof"] = self._open_append(
                Path("halloffame") / f"island{island_id}.jsonl"
            )

        _logger.info(
            "writer init: run_dir=%s role=%s island_id=%s",
            self._run_dir, role, island_id,
        )

    # ---------- 内部 ----------

    def _open_append(self, relative: str | Path) -> IO[bytes]:
        # 默认 io.DEFAULT_BUFFER_SIZE(8192B) 缓冲;每行写后由调用方显式 flush,
        # 不传 buffering=1(行缓冲不支持 binary mode,Step 3 已踩过这个坑)。
        path = self._run_dir / relative
        return open(path, "ab")

    def _require_role(self, allowed: Role) -> None:
        if self._role != allowed:
            raise AssertionError(
                f"method requires role={allowed!r}, but writer has role={self._role!r}"
            )

    def _require_open(self) -> None:
        if self._closed:
            raise RuntimeError("writer is closed")

    # ---------- 生命周期 ----------

    def close(self) -> None:
        """flush 并关闭所有 append 句柄。幂等。"""
        if self._closed:
            return
        for name, fh in self._append_handles.items():
            try:
                fh.flush()
                fh.close()
            except Exception:  # noqa: BLE001
                _logger.exception("error closing handle %s", name)
        self._append_handles.clear()
        self._closed = True

    def __enter__(self) -> "EvolutionLogWriter":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    # ---------- manager-only 方法 ----------

    def write_meta(self, meta: RunMeta) -> None:
        """写 meta.json;只能调一次。"""
        self._require_open()
        self._require_role("manager")
        if self._meta_written:
            raise RuntimeError("meta.json already written; only one write_meta per run")
        path = self._run_dir / "meta.json"
        payload = dataclasses.asdict(meta)
        path.write_bytes(orjson.dumps(payload, option=orjson.OPT_INDENT_2))
        self._meta_written = True
        _logger.info("meta.json written: run_id=%s", meta.run_id)

    def finalize_meta(self, finished_at: str) -> None:
        """关停时补 finished_at + status=finished;read-modify-write 整体重写。"""
        self._require_open()
        self._require_role("manager")
        if not self._meta_written:
            raise RuntimeError("write_meta must be called before finalize_meta")
        path = self._run_dir / "meta.json"
        loaded = json.loads(path.read_text())
        loaded["finished_at"] = finished_at
        loaded["status"] = "finished"
        path.write_bytes(orjson.dumps(loaded, option=orjson.OPT_INDENT_2))
        _logger.info("meta.json finalized: finished_at=%s", finished_at)

    def mark_paused(self) -> None:
        """优雅中断收尾:status=paused,finished_at 保持 None。"""
        self._require_open()
        self._require_role("manager")
        if not self._meta_written:
            raise RuntimeError("write_meta must be called before mark_paused")
        path = self._run_dir / "meta.json"
        loaded = json.loads(path.read_text())
        loaded["status"] = "paused"
        path.write_bytes(orjson.dumps(loaded, option=orjson.OPT_INDENT_2))
        _logger.info("meta.json marked paused")

    def mark_running(self) -> None:
        """续跑启动:status 标回 running(可能此前是 paused)。"""
        self._require_open()
        self._require_role("manager")
        if not self._meta_written:
            raise RuntimeError("write_meta must be called before mark_running")
        path = self._run_dir / "meta.json"
        loaded = json.loads(path.read_text())
        loaded["status"] = "running"
        path.write_bytes(orjson.dumps(loaded, option=orjson.OPT_INDENT_2))
        _logger.info("meta.json marked running")

    def append_timeline(self, summary: GenerationSummary) -> None:
        self._require_open()
        self._require_role("manager")
        self._append_jsonl("timeline", summary)

    def append_global_hof_event(self, event: HallOfFameEvent) -> None:
        self._require_open()
        self._require_role("manager")
        self._append_jsonl("global_hof", event)

    def append_migration(self, event: MigrationEvent) -> None:
        self._require_open()
        self._require_role("manager")
        self._append_jsonl("migrations", event)

    # ---------- 内部 helper:JSONL ----------

    def _append_jsonl(self, handle_key: str, record: Any) -> None:
        fh = self._append_handles[handle_key]
        line = orjson.dumps(dataclasses.asdict(record)) + b"\n"
        fh.write(line)
        fh.flush()

    # ---------- island-only 方法 ----------

    def write_generation_detail(self, detail: GenerationDetail) -> None:
        """整代写入,write+fsync+rename 原子;失败不破坏旧文件。

        同 ``(island_id, generation)`` 二次调用合法(原子替换,等价幂等重试)——
        spec 未禁止,语义为 checkpoint 重写。reader 始终读到最新一次成功写入。
        """
        self._require_open()
        self._require_role("island")
        if self._island_id is None:
            raise AssertionError("island writer invariant violated: _island_id is None")
        if detail.island_id != self._island_id:
            raise ValueError(
                f"detail.island_id={detail.island_id!r} does not match "
                f"writer.island_id={self._island_id!r}"
            )
        rel_dir = self._run_dir / "generations"
        target = rel_dir / f"island{detail.island_id}_gen{detail.generation}.json"
        tmp = rel_dir / f"island{detail.island_id}_gen{detail.generation}.json.tmp"
        payload = dataclasses.asdict(detail)
        data = orjson.dumps(payload, option=orjson.OPT_INDENT_2)
        # write+fsync+rename
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, target)

    def append_island_hof_event(self, event: HallOfFameEvent) -> None:
        self._require_open()
        self._require_role("island")
        self._append_jsonl("island_hof", event)

    # ---------- role-free 方法(replays/ 子目录跨 manager / island 共享) ----------

    def write_replay(self, filename: str, text: str) -> None:
        """写入 runs/<id>/replays/<filename>。

        filename 必须是 bare basename(不含路径分隔符、不含 .. / "." / 空串、
        不以 "." 开头)。该方法不强制 role,因 replays/ 子目录跨 manager /
        island 共享(单文件粒度,文件名按 (generation, island_id, hash) 编码
        互不冲突)。
        """
        if (
            not filename
            or "/" in filename
            or "\\" in filename
            or filename in (".", "..")
            or filename.startswith(".")
        ):
            raise ValueError(
                f"replay filename must be a bare filename, got {filename!r}"
            )
        self._require_open()
        path = self._run_dir / "replays" / filename
        path.write_text(text, encoding="utf-8")
        _logger.debug("wrote replay %s (%d bytes)", path.name, len(text))
