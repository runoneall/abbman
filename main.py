from __future__ import annotations


import json
import os
import pathlib
import shutil
import tempfile
import threading
import tkinter as tk
from collections.abc import Callable, Generator
from tkinter import filedialog, messagebox, simpledialog, ttk
from typing import Self, TypeGuard, TypedDict, cast
from urllib.parse import quote


import requests
from requests.auth import HTTPDigestAuth
from requests_toolbelt.sessions import BaseUrlSession
from splashscreen.splashscreen import SplashScreen


class CheckSystemResponse(TypedDict):
    success: bool
    name: str
    version: str


class ListRemoteResponse(TypedDict):
    dirs: list[str]
    files: list[str]


class DownloadFileResponse(TypedDict):
    success: bool
    downloaded: int
    total: int


def _is_json_object(value: object) -> TypeGuard[dict[str, object]]:
    return isinstance(value, dict)


def _is_json_array(value: object) -> TypeGuard[list[object]]:
    return isinstance(value, list)


def _is_string_list(value: object) -> TypeGuard[list[str]]:
    if not isinstance(value, list):
        return False
    items = cast(list[object], value)
    return all(isinstance(item, str) for item in items)


def _response_states(response: requests.Response) -> list[object]:
    payload: object = response.json()
    if not _is_json_object(payload):
        raise ValueError("控制器返回了无效的 JSON 对象")

    embedded = payload.get("_embedded")
    if not _is_json_object(embedded):
        raise ValueError("控制器响应缺少状态列表")

    states = embedded.get("_state")
    if not _is_json_array(states):
        raise ValueError("控制器响应中的状态列表无效")

    return states


def build_remote_path(base: str, directory: str, name: str | None = None) -> str:
    path = "/".join(
        [part.strip("/") for part in (base, directory, name or "") if part.strip("/")]
    )

    return f"{path}/" if name is None and path else path


class App(tk.Tk):
    base_dir = pathlib.Path.home() / "abbman"
    robots_file = base_dir / "robots.json"
    remote_bases = (
        "$home",
        "$release",
        "$system",
        "$syspar",
        "$temp",
        "$options",
        "$backup",
        "$internal",
    )

    def __init__(self) -> None:
        super().__init__()
        self.last_selected_robot = ""
        self._ensure_storage()

        self.title("abbman - 适用于 RobotWare 6 的 ABB 机器人文件管理工具")
        self.geometry("600x400")
        self.minsize(600, 400)

        left = tk.Frame(self, width=200)
        left.pack(side="left", fill="y", padx=(0, 5))

        right = tk.Frame(self)
        right.pack(side="right", fill="both", expand=True)

        remote_panel = tk.Frame(right)
        remote_panel.pack(side="top", fill="both", expand=True)

        status_panel = tk.Frame(right)
        status_panel.pack(side="bottom", fill="x", pady=(5, 0))

        controller_buttons = tk.Frame(left)
        controller_buttons.pack(side="top", fill="x")
        tk.Button(
            controller_buttons,
            text="添加控制器",
            command=self.add_controller,
        ).pack(side="left", fill="both", expand=True)
        tk.Button(
            controller_buttons,
            text="删除控制器",
            command=self.del_controller,
        ).pack(side="right", fill="both", expand=True)

        self.robot_list = tk.Listbox(left)
        self.robot_list.pack(side="bottom", fill="both", expand=True)
        self.robot_list.bind("<Double-Button-1>", lambda _: self.connect())
        self.refresh_robot_list()

        remote_controls = tk.Frame(remote_panel)
        remote_controls.pack(side="top", fill="x")

        self.file_list = tk.Listbox(remote_panel)
        self.file_list.pack(side="bottom", fill="both", expand=True)
        self.file_list.bind("<Double-Button-1>", lambda _: self.cd_dir())

        for label, command in (
            ("上传", self.upload),
            ("下载", self.download),
            ("删除", self.delete),
            ("改名", self.rename),
        ):
            tk.Button(
                remote_controls,
                text=label,
                command=command,
            ).pack(side="left", fill="y")

        self.remote_dir_base = tk.StringVar()
        base_selector = ttk.Combobox(
            remote_controls,
            values=self.remote_bases,
            textvariable=self.remote_dir_base,
            state="readonly",
            width=9,
        )
        base_selector.pack(side="left", fill="y")
        base_selector.bind("<<ComboboxSelected>>", lambda _: self.list_remote())

        self.remote_dir = tk.StringVar()
        remote_dir_input = tk.Entry(remote_controls, textvariable=self.remote_dir)
        remote_dir_input.pack(side="right", fill="both", expand=True)
        remote_dir_input.bind("<Return>", lambda _: self.list_remote())

        self.system_name = tk.StringVar()
        tk.Label(status_panel, text="系统名称").pack(side="left", fill="y")
        tk.Label(
            status_panel,
            textvariable=self.system_name,
        ).pack(side="left", fill="y")

        self.system_version = tk.StringVar()
        tk.Label(status_panel, text="系统版本").pack(side="left", fill="y")
        tk.Label(
            status_panel,
            textvariable=self.system_version,
        ).pack(side="left", fill="y")

    def _ensure_storage(self) -> None:
        if self.base_dir.exists() and not self.base_dir.is_dir():
            self.base_dir.unlink()
        self.base_dir.mkdir(parents=True, exist_ok=True)

        if self.robots_file.is_dir() and not self.robots_file.is_symlink():
            shutil.rmtree(self.robots_file)
        elif self.robots_file.exists() and not self.robots_file.is_file():
            self.robots_file.unlink()

        if not self.robots_file.exists():
            self.robots_file.write_text("[]\n", encoding="utf-8")

    def refresh_robot_list(self) -> None:
        robots = self._read_robots_or_report()
        if robots is None:
            return

        self.robot_list.delete(0, tk.END)
        for robot in robots:
            self.robot_list.insert(tk.END, robot)

    def add_controller(self) -> None:
        robot = self.ask_string("添加控制器", "控制器 IP 地址")
        if not robot:
            return

        robots = self._read_robots_or_report()
        if robots is None:
            return
        if robot not in robots:
            robots.append(robot)
            if self.write_robots_to_file(robots):
                self.refresh_robot_list()

    def del_controller(self) -> None:
        robot = self.get_select_robot()
        if not robot or not messagebox.askyesno(
            "二次确认", f"确定删除控制器 {robot} 吗"
        ):
            return

        robots = self._read_robots_or_report()
        if robots is None or robot not in robots:
            return

        robots.remove(robot)
        if self.write_robots_to_file(robots):
            self.refresh_robot_list()

    def connect(self) -> None:
        robot = self.get_select_robot()
        if not robot:
            return

        def connect_to_robot(api: RWSApi) -> None:
            info = api.check_system()
            self.after(0, self.system_name.set, info["name"])
            self.after(0, self.system_version.set, info["version"])
            if info["success"]:
                self.after(0, self.remote_dir_base.set, "$home")
                self.after(0, self.remote_dir.set, "/")
                self.after(0, self.list_remote)
            else:
                self.after(0, messagebox.showerror, "错误", "无法读取控制器系统信息")

        self._start_api_task(connect_to_robot, robot)

    def upload(self) -> None:
        robot = self._active_robot()
        if robot is None:
            return

        file_path = filedialog.askopenfilename(
            title="上传文件",
            initialdir=os.path.expanduser("~"),
        )
        if not file_path:
            return

        splash, update_progress = self._show_transfer_splash(
            "正在上传文件...", "已上传"
        )
        update_progress(0, 0)
        remote_path = self._remote_path()

        def upload_to_robot(api: RWSApi) -> None:
            if api.upload_file(file_path, remote_path, update_progress):
                self.after(0, splash.close, 0)
            else:
                self.after(0, splash.update_message, "上传失败")
                self.after(0, splash.close, 3)
            self.after(0, self.list_remote)

        def upload_failed(_: Exception) -> None:
            splash.update_message("上传失败")
            splash.close(3)

        self._start_api_task(upload_to_robot, robot, upload_failed)

    def download(self) -> None:
        robot = self._active_robot()
        file_name = self.get_select_file()
        if robot is None or not file_name or file_name.endswith("/"):
            return

        file_path = filedialog.asksaveasfilename(
            title="保存文件",
            initialdir=os.path.expanduser("~"),
            initialfile=file_name,
        )
        if not file_path:
            return

        splash, update_progress = self._show_transfer_splash(
            "正在下载文件...", "已下载"
        )
        update_progress(0, 0)
        remote_path = self._remote_path(file_name)

        def download_from_robot(api: RWSApi) -> None:
            for status in api.download_file(remote_path, file_path):
                if not status["success"]:
                    self.after(0, splash.update_message, "下载失败")
                    self.after(0, splash.close, 3)
                    return
                update_progress(status["downloaded"], status["total"])
            self.after(0, splash.close, 0)

        def download_failed(_: Exception) -> None:
            splash.update_message("下载失败")
            splash.close(3)

        self._start_api_task(download_from_robot, robot, download_failed)

    def delete(self) -> None:
        robot = self._active_robot()
        file_name = self.get_select_file()
        if robot is None or not file_name:
            return
        if not messagebox.askyesno("二次确认", f"确定删除 {file_name} 吗"):
            return

        remote_path = self._remote_path(file_name)

        def delete_from_robot(api: RWSApi) -> None:
            if not api.delete(remote_path):
                self.after(0, messagebox.showerror, "错误", "删除失败")
            self.after(0, self.list_remote)

        self._start_api_task(delete_from_robot, robot)

    def rename(self) -> None:
        robot = self._active_robot()
        file_name = self.get_select_file()
        if robot is None or not file_name:
            return

        new_name = self.ask_string("重命名", file_name.rstrip("/"))
        if not new_name:
            return

        remote_path = self._remote_path(file_name)

        def rename_on_robot(api: RWSApi) -> None:
            if not api.rename(remote_path, new_name):
                self.after(0, messagebox.showerror, "错误", "改名失败")
            self.after(0, self.list_remote)

        self._start_api_task(rename_on_robot, robot)

    def cd_dir(self) -> None:
        selected_dir = self.get_select_file()
        if not selected_dir or not selected_dir.endswith("/"):
            return

        current_dir = self.remote_dir.get().strip("/")
        if selected_dir == "../":
            current_dir = "/".join(current_dir.split("/")[:-1])
        else:
            current_dir = "/".join(
                part for part in (current_dir, selected_dir.rstrip("/")) if part
            )

        self.remote_dir.set(f"/{current_dir}" if current_dir else "/")
        self.list_remote()

    def list_remote(self) -> None:
        remote_path = self._remote_path()
        self.file_list.delete(0, tk.END)
        has_parent = bool(self.remote_dir.get().strip("/"))

        def populate_file_list(api: RWSApi) -> None:
            data = api.list_remote(remote_path)
            if has_parent:
                self.after(0, self.file_list.insert, tk.END, "../")
            for directory in data["dirs"]:
                self.after(0, self.file_list.insert, tk.END, f"{directory}/")
            for file_name in data["files"]:
                self.after(0, self.file_list.insert, tk.END, file_name)

        self._start_api_task(populate_file_list)

    def get_robots_from_file(self) -> list[str]:
        with self.robots_file.open(encoding="utf-8") as robots_file:
            data: object = json.load(robots_file)
        if not _is_string_list(data):
            raise ValueError("控制器配置必须是字符串数组")
        return data

    def _read_robots_or_report(self) -> list[str] | None:
        try:
            return self.get_robots_from_file()
        except (OSError, ValueError) as error:
            messagebox.showerror("错误", f"无法读取控制器配置：{error}")
            return None

    def write_robots_to_file(self, robots: list[str]) -> bool:
        temporary_path: pathlib.Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.base_dir,
                prefix=".robots-",
                suffix=".tmp",
                delete=False,
            ) as temporary_file:
                temporary_path = pathlib.Path(temporary_file.name)
                json.dump(robots, temporary_file, ensure_ascii=False, indent=2)
                temporary_file.write("\n")
            os.replace(temporary_path, self.robots_file)
            return True
        except OSError as error:
            messagebox.showerror("错误", f"无法保存控制器配置：{error}")
            return False
        finally:
            if temporary_path is not None:
                try:
                    temporary_path.unlink(missing_ok=True)
                except OSError:
                    pass

    def get_select_robot(self) -> str | None:
        get_selection = cast(
            Callable[[], tuple[int, ...]], getattr(self.robot_list, "curselection")
        )
        selection = get_selection()
        if not selection:
            return None

        get_item = cast(Callable[[int], str], getattr(self.robot_list, "get"))
        robot = get_item(selection[0])
        self.last_selected_robot = robot
        return robot

    def get_select_file(self) -> str | None:
        get_selection = cast(
            Callable[[], tuple[int, ...]], getattr(self.file_list, "curselection")
        )
        selection = get_selection()
        if not selection:
            return None

        get_item = cast(Callable[[int], str], getattr(self.file_list, "get"))
        return get_item(selection[0])

    def ask_string(self, title: str, prompt: str) -> str | None:
        return AskStringDialog(self, title, prompt).result

    def _active_robot(self) -> str | None:
        robot = self.get_select_robot() or self.last_selected_robot
        if not robot:
            messagebox.showwarning("提示", "请先选择一个控制器")
            return None
        return robot

    def _remote_path(self, name: str | None = None) -> str:
        return build_remote_path(
            self.remote_dir_base.get(),
            self.remote_dir.get(),
            name,
        )

    def _show_transfer_splash(
        self, title: str, action: str
    ) -> tuple[SplashScreen, Callable[[int, int], None]]:
        splash = SplashScreen(
            title,
            mainwindow=self,
            block_main=True,
            progressbar={"mode": "determinate", "maximum": 100},
        )
        splash.show()

        def update_progress(current: int, total: int) -> None:
            def update() -> None:
                if total > 0:
                    splash.set_progress(current / total * 100)
                    splash.update_message(f"{action} {current}/{total} 字节")
                else:
                    splash.update_message(f"{action} {current} 字节")

            self.after(0, update)

        return splash, update_progress

    def _start_api_task(
        self,
        task: Callable[[RWSApi], None],
        robot: str | None = None,
        on_error: Callable[[Exception], None] | None = None,
    ) -> None:
        controller = robot or self.get_select_robot() or self.last_selected_robot
        if not controller:
            messagebox.showwarning("提示", "请先选择一个控制器")
            return

        def run_task() -> None:
            try:
                with RWSApi(controller) as api:
                    task(api)
            except Exception as error:
                if on_error is not None:
                    self.after(0, on_error, error)
                else:
                    self.after(
                        0,
                        messagebox.showerror,
                        "错误",
                        f"操作失败：{error}",
                    )

        threading.Thread(target=run_task, daemon=True).start()


class AskStringDialog(simpledialog.Dialog):
    def __init__(self, parent: tk.Tk, title: str, prompt: str) -> None:
        self.prompt = prompt
        self.entry: tk.Entry
        self.result: str | None = None
        super().__init__(parent, title)

    def body(self, master: tk.Misc) -> tk.Entry:
        tk.Label(
            master,
            text=self.prompt,
            justify="left",
        ).grid(row=0, padx=5, sticky="w")

        self.entry = tk.Entry(master, name="entry")
        self.entry.grid(row=1, padx=5, sticky="we")
        return self.entry

    def buttonbox(self) -> None:
        box = tk.Frame(self)
        box.pack()

        tk.Button(
            box,
            text="确定",
            width=10,
            command=self.ok,
            default="active",
        ).pack(side="left", padx=5, pady=5)
        tk.Button(
            box,
            text="取消",
            width=10,
            command=self.cancel,
        ).pack(side="left", padx=5, pady=5)

        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)

    def apply(self) -> None:
        self.result = self.entry.get().strip() or None


class RWSApi:
    username = "Default User"
    password = "robotics"

    def __init__(self, controller_ip: str) -> None:
        self.session = BaseUrlSession(base_url=f"http://{controller_ip}")
        self.session.auth = HTTPDigestAuth(self.username, self.password)
        self.session.params = {"json": "1"}

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_) -> None:
        self.session.close()

    def _file_service_url(self, path: str) -> str:
        return f"/fileservice/{quote(path, safe='/$')}"

    def check_system(self) -> CheckSystemResponse:
        try:
            with self.session.get("/rw/system") as response:
                response.raise_for_status()
                for state in _response_states(response):
                    if (
                        not _is_json_object(state)
                        or state.get("_type") != "sys-system-li"
                    ):
                        continue
                    name = state.get("name")
                    version = state.get("rwversion")
                    if isinstance(name, str) and isinstance(version, str):
                        return {"success": True, "name": name, "version": version}
            return {"success": False, "name": "解析失败", "version": "解析失败"}
        except (requests.RequestException, ValueError):
            return {"success": False, "name": "获取失败", "version": "获取失败"}

    def list_remote(self, path: str) -> ListRemoteResponse:
        directories: list[str] = []
        files: list[str] = []
        with self.session.get(self._file_service_url(path)) as response:
            response.raise_for_status()
            for state in _response_states(response):
                if not _is_json_object(state):
                    continue
                entry_type = state.get("_type")
                name = state.get("_title")
                if not isinstance(name, str):
                    continue
                if entry_type == "fs-dir":
                    directories.append(name)
                elif entry_type == "fs-file":
                    files.append(name)
        return {"dirs": directories, "files": files}

    def download_file(
        self,
        file: str,
        save_to: str,
    ) -> Generator[DownloadFileResponse, None, None]:
        destination = pathlib.Path(save_to)
        temporary_path: pathlib.Path | None = None
        downloaded = 0
        total = 0
        try:
            with self.session.get(
                self._file_service_url(file), stream=True
            ) as response:
                response.raise_for_status()
                try:
                    total = int(response.headers.get("Content-Length", "0"))
                except ValueError:
                    total = 0

                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    dir=destination.parent,
                    prefix=f".{destination.name}.",
                    suffix=".tmp",
                    delete=False,
                ) as temporary_file:
                    temporary_path = pathlib.Path(temporary_file.name)
                    for chunk in response.iter_content(chunk_size=1024):
                        if not chunk:
                            continue
                        temporary_file.write(chunk)
                        downloaded += len(chunk)
                        yield {
                            "success": True,
                            "downloaded": downloaded,
                            "total": total,
                        }

            os.replace(temporary_path, destination)
            temporary_path = None
            yield {"success": True, "downloaded": downloaded, "total": total}
        except (requests.RequestException, OSError, ValueError):
            yield {"success": False, "downloaded": downloaded, "total": total}
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    def upload_file(
        self,
        file: str,
        remote: str,
        updater: Callable[[int, int], None],
    ) -> bool:
        try:
            total = os.path.getsize(file)
            updater(0, total)
            file_name = pathlib.Path(file).name
            with open(file, "rb") as content:
                with self.session.put(
                    self._file_service_url(build_remote_path(remote, "", file_name)),
                    data=content,
                    headers={"Content-Type": "application/octet-stream"},
                ) as response:
                    response.raise_for_status()
            updater(total, total)
            return True
        except (OSError, requests.RequestException):
            updater(0, 0)
            return False

    def rename(self, path: str, new_name: str) -> bool:
        try:
            with self.session.post(
                self._file_service_url(path),
                data={"fs-action": "rename", "fs-newname": new_name},
            ) as response:
                response.raise_for_status()
            return True
        except requests.RequestException:
            return False

    def delete(self, path: str) -> bool:
        try:
            with self.session.delete(self._file_service_url(path)) as response:
                response.raise_for_status()
            return True
        except requests.RequestException:
            return False


if __name__ == "__main__":
    app = App()
    app.mainloop()
