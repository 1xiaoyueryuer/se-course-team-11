#!/usr/bin/env python3
"""启动隔离测试库、七个后端进程与四个前端开发服务器，再运行 Playwright E2E。

用法（推荐在仓库根目录用后端虚拟环境执行）::

    backend/.venv/Scripts/python.exe scripts/run_frontend_e2e.py
    backend/.venv/bin/python scripts/run_frontend_e2e.py --headed

脚本不修改开发库或正在运行的 5173—5176／8080 服务：
- 复用 tests/conftest.py 的隔离测试库 ``se_course_it_test`` 与种子；
- 后端服务分配到动态端口，四个 Vite 服务也分配到动态端口；
- 所有临时日志与上传文件写入 ``work/e2e-logs/``（已被 Git 忽略）。
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_VENV_PYTHON = ROOT / "backend" / (
    ".venv/Scripts/python.exe" if os.name == "nt" else ".venv/bin/python"
)


def _ensure_backend_dependencies() -> None:
    try:
        import httpx  # noqa: F401
        import pytest  # noqa: F401
        import sqlalchemy  # noqa: F401
    except ImportError:
        if (
            BACKEND_VENV_PYTHON.exists()
            and Path(sys.executable).resolve() != BACKEND_VENV_PYTHON.resolve()
        ):
            os.execv(
                str(BACKEND_VENV_PYTHON),
                [str(BACKEND_VENV_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]],
            )
        raise


def _clean_env() -> dict[str, str]:
    env = {**os.environ}
    for key in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        env.pop(key, None)
    env["NO_PROXY"] = "*"
    env["no_proxy"] = "*"
    return env


def _free_port(used: set[int]) -> int:
    while True:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = int(sock.getsockname()[1])
        if port not in used:
            used.add(port)
            return port


def _start(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str],
    log_path: Path,
    processes: list[subprocess.Popen],
) -> subprocess.Popen:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    handle = log_path.open("w", encoding="utf-8")
    process = subprocess.Popen(
        command,
        cwd=str(cwd),
        env=env,
        stdout=handle,
        stderr=subprocess.STDOUT,
    )
    process._e2e_log_handle = handle  # type: ignore[attr-defined]
    processes.append(process)
    return process


def _stop_process(process: subprocess.Popen) -> None:
    if process.poll() is None:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
    handle = getattr(process, "_e2e_log_handle", None)
    if handle is not None:
        handle.close()


def _wait_http(
    url: str,
    *,
    timeout: float,
    process: subprocess.Popen,
    label: str,
    log_path: Path,
) -> None:
    deadline = time.time() + timeout
    last_error = ""
    while time.time() < deadline:
        if process.poll() is not None:
            tail = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
            raise RuntimeError(f"{label} 进程提前退出（退出码 {process.returncode}）\n{tail}")
        try:
            with urllib.request.urlopen(url, timeout=6) as response:
                if response.status == 200:
                    return
                last_error = f"HTTP {response.status}"
        except urllib.error.HTTPError as exc:
            last_error = f"HTTP {exc.code}"
        except Exception as exc:  # noqa: BLE001 - 等待服务启动期间记录最后错误
            last_error = type(exc).__name__
        time.sleep(0.3)
    tail = log_path.read_text(encoding="utf-8", errors="replace")[-2000:]
    raise RuntimeError(
        f"{label} 未在 {timeout} 秒内就绪（最后错误：{last_error}）\n日志尾部：\n{tail}"
    )


def start_backend(
    env: dict[str, str],
    processes: list[subprocess.Popen],
    logs: dict[str, Path],
) -> str:
    sys.path.insert(0, str(ROOT / "tests"))
    import conftest as backend  # noqa: PLC0415

    backend._prepare_database()  # noqa: SLF001 - 复用集成测试隔离库准备逻辑
    role_urls = {
        domain: backend.database_url(backend.TEST_DB_NAME, domain=domain)
        for domain in backend.DOMAINS
    }
    base_env = {
        **env,
        "JWT_SECRET": backend.JWT_SECRET,
        "INTERNAL_TOKEN": backend.INTERNAL_TOKEN,
        "LOG_LEVEL": "WARNING",
        "PYTHONUNBUFFERED": "1",
        "NOTIFICATION_WORKER_ENABLED": "false",
        "NOTIFICATION_WORKER_MAX_ATTEMPTS": "2",
        "NOTIFICATION_WORKER_BASE_BACKOFF_SECONDS": "5",
        # E2E 同一回环地址会频繁登录；限流与锁定由专门用例与容器实时验证。
        "GATEWAY_RATE_LIMIT_PER_MINUTE": "100000",
        "GATEWAY_LOGIN_RATE_LIMIT_PER_MINUTE": "100000",
        "MONITOR_INTERVAL_SECONDS": "0",
        "IDENTITY_LOGIN_LOCK_SECONDS": "2",
    }
    migration_env = {
        **base_env,
        **{db_env: role_urls[domain] for domain, _, db_env, _ in backend.SERVICES},
    }
    backend._run_migrations(migration_env)  # noqa: SLF001
    backend._seed_all(migration_env)  # noqa: SLF001

    used_ports: set[int] = set()
    service_ports = {
        domain: _free_port(used_ports) for domain, _, _, _ in backend.SERVICES
    }
    for domain, package, db_env, _ in backend.SERVICES:
        port = service_ports[domain]
        log_path = ROOT / "work" / "e2e-logs" / f"{domain}.log"
        logs[domain] = log_path
        service_env = {**base_env, db_env: role_urls[domain]}
        if domain in ("directory", "consultation", "analytics"):
            service_env["IDENTITY_BASE_URL"] = f"http://127.0.0.1:{service_ports['identity']}"
        if domain == "analytics":
            service_env["CONSULTATION_BASE_URL"] = (
                f"http://127.0.0.1:{service_ports['consultation']}"
            )
        if domain == "consultation":
            service_env["DIRECTORY_BASE_URL"] = (
                f"http://127.0.0.1:{service_ports['directory']}"
            )
            service_env["CONSULTATION_UPLOAD_DIR"] = str(
                ROOT / "work" / "e2e-logs" / "consultation-uploads"
            )
        if domain in ("ai", "notification"):
            service_env["CONSULTATION_BASE_URL"] = (
                f"http://127.0.0.1:{service_ports['consultation']}"
            )
        if domain == "notification":
            service_env["IDENTITY_BASE_URL"] = f"http://127.0.0.1:{service_ports['identity']}"
        process = _start(
            [
                sys.executable,
                "-m",
                "uvicorn",
                f"{package}.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=ROOT,
            env=service_env,
            log_path=log_path,
            processes=processes,
        )
        _wait_http(
            f"http://127.0.0.1:{port}/healthz",
            timeout=40,
            process=process,
            label=domain,
            log_path=log_path,
        )

    gateway_port = _free_port(used_ports)
    gateway_log = ROOT / "work" / "e2e-logs" / "gateway.log"
    logs["gateway"] = gateway_log
    gateway_env = {
        **base_env,
        **{
            f"{domain.upper()}_BASE_URL": f"http://127.0.0.1:{service_ports[domain]}"
            for domain in backend.DOMAINS
        },
        "HEALTH_TIMEOUT_SECONDS": "2",
    }
    gateway_process = _start(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "gateway.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(gateway_port),
            "--log-level",
            "warning",
        ],
        cwd=ROOT,
        env=gateway_env,
        log_path=gateway_log,
        processes=processes,
    )
    gateway_url = f"http://127.0.0.1:{gateway_port}"
    _wait_http(
        f"{gateway_url}/healthz",
        timeout=40,
        process=gateway_process,
        label="gateway",
        log_path=gateway_log,
    )
    return gateway_url


def start_frontends(
    env: dict[str, str],
    *,
    gateway_url: str,
    processes: list[subprocess.Popen],
) -> dict[str, str]:
    node = shutil.which("node")
    if not node:
        raise RuntimeError("未找到 node，可先安装 Node.js 或将其加入 PATH")

    used_ports: set[int] = set()
    ports = {
        "auth": _free_port(used_ports),
        "student": _free_port(used_ports),
        "unit": _free_port(used_ports),
        "admin": _free_port(used_ports),
    }
    urls = {name: f"http://127.0.0.1:{port}" for name, port in ports.items()}
    proxy_target = gateway_url
    apps: dict[str, tuple[str, dict[str, str]]] = {
        "auth": (
            "auth-web",
            {
                "VITE_STUDENT_APP_URL": urls["student"],
                "VITE_UNIT_APP_URL": urls["unit"],
                "VITE_ADMIN_APP_URL": urls["admin"],
            },
        ),
        "student": (
            "student-web",
            {"VITE_AUTH_APP_URL": urls["auth"]},
        ),
        "unit": (
            "unit-web",
            {"VITE_AUTH_APP_URL": urls["auth"]},
        ),
        "admin": (
            "admin-web",
            {"VITE_AUTH_APP_URL": urls["auth"]},
        ),
    }
    for name, (folder, extra_env) in apps.items():
        front_dir = ROOT / "frontend" / folder
        vite_bin = front_dir / "node_modules" / "vite" / "bin" / "vite.js"
        if not vite_bin.exists():
            raise RuntimeError(
                f"缺少 {vite_bin}，请先在 frontend/{folder} 执行 pnpm install"
            )
        log_path = ROOT / "work" / "e2e-logs" / f"{name}-web.log"
        app_env = {**env, "VITE_PROXY_TARGET": proxy_target, **extra_env}
        process = _start(
            [
                node,
                str(vite_bin),
                "--host",
                "127.0.0.1",
                "--port",
                str(ports[name]),
                "--strictPort",
            ],
            cwd=front_dir,
            env=app_env,
            log_path=log_path,
            processes=processes,
        )
        _wait_http(
            urls[name] + "/",
            timeout=60,
            process=process,
            label=f"{name}-web",
            log_path=log_path,
        )
    return urls


def run_playwright(
    env: dict[str, str],
    *,
    gateway_url: str,
    frontend_urls: dict[str, str],
    extra_args: list[str],
) -> int:
    node = shutil.which("node")
    if not node:
        raise RuntimeError("未找到 node")
    e2e_dir = ROOT / "frontend" / "e2e"
    cli = e2e_dir / "node_modules" / "@playwright" / "test" / "cli.js"
    if not cli.exists():
        raise RuntimeError(
            f"缺少 {cli}，请先在 frontend/e2e 执行 pnpm install；"
            "或执行 pnpm exec playwright install chromium"
        )
    sys.path.insert(0, str(ROOT / "tests"))
    import conftest as backend  # noqa: PLC0415

    playwright_env = {
        **env,
        "E2E_AUTH_URL": frontend_urls["auth"],
        "E2E_STUDENT_URL": frontend_urls["student"],
        "E2E_UNIT_URL": frontend_urls["unit"],
        "E2E_ADMIN_URL": frontend_urls["admin"],
        "E2E_GATEWAY_URL": gateway_url,
        "E2E_ADMIN_USERNAME": backend.SEED_ADMIN_USERNAME,
        "E2E_ADMIN_PASSWORD": backend.SEED_ADMIN_PASSWORD,
        "E2E_DEMO_PASSWORD": backend.SEED_DEMO_PASSWORD,
    }
    return subprocess.run(
        [node, str(cli), "test", *extra_args],
        cwd=str(e2e_dir),
        env=playwright_env,
    ).returncode


def main() -> int:
    _ensure_backend_dependencies()
    env = _clean_env()
    processes: list[subprocess.Popen] = []
    logs: dict[str, Path] = {}
    try:
        gateway_url = start_backend(env, processes, logs)
        # 主题—单位关联由隔离库的真实种子脚本预置，E2E 同时回归种子默认映射。
        frontend_urls = start_frontends(env, gateway_url=gateway_url, processes=processes)
        return run_playwright(
            env,
            gateway_url=gateway_url,
            frontend_urls=frontend_urls,
            extra_args=sys.argv[1:],
        )
    finally:
        for process in reversed(processes):
            _stop_process(process)


if __name__ == "__main__":
    raise SystemExit(main())
