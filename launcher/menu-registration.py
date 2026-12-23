#!/usr/bin/python3 -I
"""Explicit user-local registration for the adjacent, extracted SkyPilot Linux bundle."""
import argparse
import os
from pathlib import Path
import secrets
import stat
import sys

ENTRY = "org.skypilot.LinuxDesk.desktop"
MAX_ENTRY = 16 * 1024
DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
SAFE_PUNCT = frozenset(" .,_()+-")
ME = os.geteuid()


def fail(message):
    raise ValueError(message)


def absolute(raw):
    if not raw or not raw.startswith("/") or raw.startswith("//") or ".." in raw.split("/"):
        fail("需要规范的绝对路径，不接受相对路径、// 或 ..。")
    return Path(raw)


def checked_directory(fd, own=False, allow_sticky=True):
    info = os.fstat(fd)
    if info.st_uid not in (0, ME) or own and info.st_uid != ME:
        fail("目录不属于当前用户或可信的系统位置。")
    writable_by_others = bool(info.st_mode & 0o022)
    if writable_by_others and (own or not allow_sticky or not info.st_mode & stat.S_ISVTX):
        fail("目录可被其他用户改写；未操作菜单。")


def traverse(path, create=False, own_last=False, allow_sticky=True):
    # Open every component without following any symlink (including parents).
    fd = os.open("/", DIR)
    try:
        for n, part in enumerate(path.parts[1:], 1):
            try:
                child = os.open(part, DIR, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    os.mkdir(part, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
                child = os.open(part, DIR, dir_fd=fd)
            try:
                checked_directory(child, own_last and n == len(path.parts) - 1, allow_sticky)
            except BaseException:
                os.close(child)
                raise
            os.close(fd)
            fd = child
        checked_directory(fd, own_last, allow_sticky)
        return fd
    except BaseException:
        os.close(fd)
        raise


def trusted_file(fd, name, executable=False):
    info = os.stat(name, dir_fd=fd, follow_symlinks=False)
    if (not stat.S_ISREG(info.st_mode) or info.st_uid not in (0, ME) or
            info.st_mode & 0o022 or executable and not info.st_mode & stat.S_IXUSR):
        fail("需要同一解压目录中可信的普通文件和可执行文件，不能使用符号链接。")


def checked_bundle(action):
    script = absolute(os.path.abspath(__file__))
    if script.name != "menu-registration.py":
        fail("请从完整解压目录运行 menu-registration.py。")
    root = script.parent
    if root == Path("/") or len(str(root).encode("utf-8")) > 2000:
        fail("应用目录路径过长或不合法。")
    if any(not (ch == "/" or ch in SAFE_PUNCT or ch.isalnum()) for ch in str(root)):
        fail("应用目录含无法安全注册到菜单的字符；可用中文、数字、空格及 .,_()+-。")
    fd = traverse(root, allow_sticky=False)
    try:
        trusted_file(fd, script.name)
        # Uninstall still works if the app was deleted, provided this helper remains
        # at the same original path and the registration matches exactly.
        if action == "install":
            trusted_file(fd, "run-skypilot", executable=True)
            app = os.open("app", DIR, dir_fd=fd)
            try:
                checked_directory(app, allow_sticky=False)
                trusted_file(app, "SkyPilot.LinuxDesk", executable=True)
            finally:
                os.close(app)
    finally:
        os.close(fd)
    # Restrictive path grammar above excludes both Desktop Entry and shell
    # metacharacters. No interpolation, field codes, relative args, or shell -c.
    command = f'/bin/bash -p "{root}/run-skypilot" --open'
    return (f'[Desktop Entry]\nType=Application\nName=SkyPilot\n'
            'Comment=Local desktop workbench\nComment[zh_CN]=本机桌面工作台\n'
            f'Exec={command}\nTerminal=true\nIcon=applications-utilities\n'
            'Categories=Utility;\nStartupNotify=false\nX-SkyPilot-Managed=true\n').encode("utf-8")


def current_entry(fd, expected):
    try:
        before = os.stat(ENTRY, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(before.st_mode):
        fail("同名入口不是普通文件；未操作。")
    handle = os.open(ENTRY, READ, dir_fd=fd)
    try:
        info = os.fstat(handle)
        if (before.st_dev, before.st_ino) != (info.st_dev, info.st_ino):
            fail("入口在验证期间变化；未操作。")
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != ME or info.st_nlink != 1 or
                info.st_mode & 0o022 or info.st_size != len(expected) or info.st_size > MAX_ENTRY):
            fail("同名入口不属于本工具、来自其他解压位置或曾被改动；未操作。")
        with os.fdopen(os.dup(handle), "rb") as stream:
            if stream.read(MAX_ENTRY + 1) != expected:
                fail("同名入口内容不同；未覆盖或删除。")
        return info
    finally:
        os.close(handle)


def install(fd, expected):
    current = current_entry(fd, expected)
    if current:
        print("应用菜单入口已注册；没有修改。")
        return
    pending = ".skypilot-menu-" + secrets.token_hex(16)
    handle = os.open(pending, os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_EXCL | os.O_CREAT,
                     0o600, dir_fd=fd)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(expected)
            out.flush()
            os.fsync(out.fileno())
        # Atomic publish, and fails instead of replacing even under competing installs.
        try:
            os.link(pending, ENTRY, src_dir_fd=fd, dst_dir_fd=fd, follow_symlinks=False)
        except FileExistsError:
            fail("另一个程序已创建同名入口；未覆盖。")
    finally:
        os.unlink(pending, dir_fd=fd)
    print("已注册当前解压位置的应用菜单入口；没有打开应用或浏览器。")


def uninstall(fd, expected):
    info = current_entry(fd, expected)
    if not info:
        print("没有可移除的应用菜单入口；没有修改。")
        return
    named = os.stat(ENTRY, dir_fd=fd, follow_symlinks=False)
    if (named.st_dev, named.st_ino) != (info.st_dev, info.st_ino):
        fail("入口在验证期间变化；未删除。")
    os.unlink(ENTRY, dir_fd=fd)
    print("已移除匹配的应用菜单入口；没有改动应用或数据。")


def main():
    parser = argparse.ArgumentParser(description="仅在明确调用 install/uninstall 时改动个人应用菜单；不会启动 SkyPilot。")
    parser.add_argument("action", choices=["install", "uninstall"])
    action = parser.parse_args().action
    try:
        if sys.platform != "linux" or ME == 0:
            fail("请使用普通 Linux 用户，不要用 sudo 或 root。")
        expected = checked_bundle(action)
        home = os.environ.get("XDG_DATA_HOME")
        data = absolute(home) if home else absolute(os.environ.get("HOME")) / ".local" / "share"
        if data == Path("/"):
            fail("个人应用数据目录不能是系统根目录。")
        try:
            parent = traverse(data, create=action == "install", own_last=True)
            try:
                try:
                    fd = os.open("applications", DIR, dir_fd=parent)
                except FileNotFoundError:
                    if action != "install":
                        raise
                    try:
                        os.mkdir("applications", 0o700, dir_fd=parent)
                    except FileExistsError:
                        pass
                    fd = os.open("applications", DIR, dir_fd=parent)
            finally:
                os.close(parent)
        except FileNotFoundError:
            if action != "uninstall":
                raise
            print("没有个人应用菜单目录；没有修改。")
            return 0
        try:
            checked_directory(fd, own=True)
            (install if action == "install" else uninstall)(fd, expected)
        finally:
            os.close(fd)
    except (OSError, ValueError):
        # Paths may contain controls on a foreign entry; avoid printing path data.
        detail = sys.exc_info()[1]
        if isinstance(detail, ValueError):
            print("SkyPilot: " + str(detail), file=sys.stderr)
        else:
            print("SkyPilot: 无法安全访问普通文件和目录，未替换现有入口。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
