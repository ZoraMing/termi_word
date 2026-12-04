"""应用内检查更新与安装更新。"""
from __future__ import annotations

import os
import platform
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from termi_word import __version__

LATEST_RELEASE_PAGE = "https://github.com/ZoraMing/termi_word/releases/latest"
LATEST_DOWNLOAD_BASE = "https://github.com/ZoraMing/termi_word/releases/latest/download"
REQUEST_HEADERS = {"User-Agent": "termi-word-updater"}


class UpdateError(Exception):
    """更新流程中可以展示给用户的错误。"""


@dataclass(frozen=True)
class UpdateInfo:
    """一条可安装的新版本信息。"""

    version: str
    asset_name: str
    download_url: str


def is_packaged() -> bool:
    """判断当前是否为打包后的发布版本（只有发布版支持应用内覆盖更新）。"""
    exe_stem = Path(sys.executable).stem.lower()
    return (
        bool(getattr(sys, "frozen", False))
        or "__compiled__" in globals()
        or hasattr(sys, "__compiled__")
        or "python" not in exe_stem
    )


def check_for_update(timeout: float = 15.0) -> UpdateInfo | None:
    """查询 GitHub 最新 Release；无新版本时返回 None。"""
    request = urllib.request.Request(LATEST_RELEASE_PAGE, headers=REQUEST_HEADERS)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            final_url = response.geturl()
    except Exception as exc:
        raise UpdateError(f"无法连接更新服务器：{exc}") from exc

    match = re.search(r"/releases/tag/([^/?#]+)", final_url)
    if match is None:
        raise UpdateError("无法解析最新版本号")
    version = urllib.parse.unquote(match.group(1)).strip()
    version = version[1:] if version[:1] in {"v", "V"} else version
    if not _version_key(version) or _version_key(version) <= _version_key(__version__):
        return None

    asset_name = _current_asset_name()
    return UpdateInfo(
        version,
        asset_name,
        f"{LATEST_DOWNLOAD_BASE}/{asset_name}",
    )


def download_and_extract(
    info: UpdateInfo,
    progress: Callable[[int, int], None] | None = None,
) -> Path:
    """下载安装包并解压，返回解压后的程序目录。"""
    work_dir = Path(tempfile.mkdtemp(prefix="termi_word_update_"))
    archive_path = work_dir / info.asset_name
    try:
        _download(info.download_url, archive_path, progress)
        extract_dir = work_dir / "extracted"
        extract_dir.mkdir()
        if info.asset_name.endswith(".zip"):
            with zipfile.ZipFile(archive_path) as archive:
                archive.extractall(extract_dir)
        else:
            with tarfile.open(archive_path, "r:gz") as archive:
                archive.extractall(extract_dir, filter="data")
    except UpdateError:
        raise
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("最新版本未提供适用于当前系统的安装包") from exc
        raise UpdateError(f"下载或解压更新失败：{exc}") from exc
    except Exception as exc:
        raise UpdateError(f"下载或解压更新失败：{exc}") from exc

    entries = list(extract_dir.iterdir())
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return extract_dir


def launch_update(new_dir: Path, app_root: Path, exe_path: Path) -> None:
    """启动后台更新脚本：等待当前进程退出后覆盖程序文件并重启。"""
    _ensure_writable(app_root)
    pid = os.getpid()

    if sys.platform.startswith("win"):
        script = Path(tempfile.gettempdir()) / f"termi_word_update_{pid}.ps1"
        script.write_text(
            _windows_update_script(new_dir, app_root, exe_path, pid),
            encoding="utf-8-sig",
        )
        subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script),
            ],
            creationflags=(
                subprocess.DETACHED_PROCESS
                | subprocess.CREATE_NEW_PROCESS_GROUP
                | subprocess.CREATE_NO_WINDOW
            ),
            close_fds=True,
        )
        return

    script = Path(tempfile.gettempdir()) / f"termi_word_update_{pid}.sh"
    script.write_text(
        _posix_update_script(new_dir, app_root, exe_path, pid),
        encoding="utf-8",
    )
    script.chmod(0o700)
    subprocess.Popen(["/bin/sh", str(script)], start_new_session=True, close_fds=True)


def _version_key(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", text))


def _current_asset_name() -> str:
    machine = platform.machine().lower()
    arch = {
        "x86_64": "amd64",
        "amd64": "amd64",
        "aarch64": "arm64",
        "arm64": "arm64",
    }.get(machine, machine)
    if sys.platform.startswith("win"):
        return "termi_word_windows.zip"
    if sys.platform == "darwin":
        return f"termi_word_mac_{arch}.tar.gz"
    return f"termi_word_linux_{arch}.tar.gz"


def _download(
    url: str,
    target: Path,
    progress: Callable[[int, int], None] | None,
) -> None:
    request = urllib.request.Request(url, headers=REQUEST_HEADERS)
    with urllib.request.urlopen(request, timeout=60) as response, target.open("wb") as file:
        total = int(response.headers.get("Content-Length") or 0)
        downloaded = 0
        while True:
            chunk = response.read(1024 * 256)
            if not chunk:
                break
            file.write(chunk)
            downloaded += len(chunk)
            if progress is not None:
                progress(downloaded, total)


def _ensure_writable(app_root: Path) -> None:
    probe = app_root / ".termi_word_write_test"
    try:
        probe.write_text("", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise UpdateError("程序目录不可写，请手动下载更新") from exc


def _powershell_literal(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _shell_literal(value: str) -> str:
    return "'" + str(value).replace("'", "'\\''") + "'"


def _windows_update_script(
    new_dir: Path,
    app_root: Path,
    exe_path: Path,
    pid: int,
) -> str:
    src = _powershell_literal(new_dir)
    dst = _powershell_literal(app_root)
    exe = _powershell_literal(exe_path)
    return f"""$ErrorActionPreference = 'SilentlyContinue'
Wait-Process -Id {pid}
Start-Sleep -Milliseconds 500
$src = {src}
$dst = {dst}
robocopy $src $dst /E /XD termi_data /R:3 /W:1 /NFL /NDL /NJH /NJS | Out-Null
if ($LASTEXITCODE -ge 8) {{
    Add-Type -AssemblyName System.Windows.Forms
    [System.Windows.Forms.MessageBox]::Show('更新失败，请重新下载最新版本。', 'Termi Word')
}} else {{
    Start-Process -FilePath {exe} -WorkingDirectory $dst
    Remove-Item -LiteralPath $src -Recurse -Force
}}
Remove-Item -LiteralPath $MyInvocation.MyCommand.Path -Force
"""


def _posix_update_script(
    new_dir: Path,
    app_root: Path,
    exe_path: Path,
    pid: int,
) -> str:
    src = _shell_literal(new_dir)
    dst = _shell_literal(app_root)
    exe = _shell_literal(exe_path)
    return f"""#!/bin/sh
while kill -0 {pid} 2>/dev/null; do sleep 0.5; done
sleep 0.3
cd {src} || exit 1
for entry in *; do
    [ "$entry" = "termi_data" ] && continue
    cp -R -- "$entry" {dst}/
done
cd {dst} || exit 1
rm -f "$0"
rm -rf {src}
exec {exe}
"""
