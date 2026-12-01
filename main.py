import json
import os
import pathlib
import shutil
import threading
import tkinter as tk
from tkinter import ttk
from tkinter import simpledialog
from tkinter import messagebox
from tkinter import filedialog
from typing import Callable, Generator, TypedDict
from requests_toolbelt.sessions import BaseUrlSession
from requests.auth import HTTPDigestAuth
from splashscreen.splashscreen import SplashScreen


class check_system_response(TypedDict):
    success: bool
    name: str
    version: str


class list_remote_response(TypedDict):
    dirs: list[str]
    files: list[str]


class download_file_response(TypedDict):
    success: bool
    downloaded: int
    total: int


class App(tk.Tk):
    base_dir = pathlib.Path.home() / "abbman"
    robots_file = base_dir / "robots.json"
    last_select_robot = ""

    def __init__(self):
        super().__init__()

        if not self.base_dir.exists() or not self.base_dir.is_dir():
            self.base_dir.unlink(missing_ok=True)
            self.base_dir.mkdir()

        if not self.robots_file.exists() or not self.robots_file.is_file():
            shutil.rmtree(self.robots_file, ignore_errors=True)
            self.robots_file.write_text("[]")

        self.title("abbman - 适用于 RobotWare 6 的 ABB 机器人运维工具")
        self.geometry("600x400")
        self.minsize(600, 400)

        left = tk.Frame(self, width=200)
        left.pack(side="left", fill="y", padx=(0, 5))

        right = tk.Frame(self)
        right.pack(side="right", fill="both", expand=True)

        rtop = tk.Frame(right)
        rtop.pack(side="top", fill="both", expand=True)

        rbottom = tk.Frame(right)
        rbottom.pack(side="bottom", fill="x", pady=(5, 0))

        ltop = tk.Frame(left)
        ltop.pack(side="top", fill="x")

        tk.Button(
            ltop,
            text="添加控制器",
            command=self.add_controller,
        ).pack(side="left", fill="both", expand=True)

        tk.Button(
            ltop,
            text="删除控制器",
            command=self.del_controller,
        ).pack(side="right", fill="both", expand=True)

        self.robot_list = tk.Listbox(left)
        self.robot_list.pack(side="bottom", fill="both", expand=True)
        self.robot_list.bind("<Double-Button-1>", lambda _: self.connect())
        self.refresh_robot_list()

        rttop = tk.Frame(rtop)
        rttop.pack(side="top", fill="x")

        self.file_list = tk.Listbox(rtop)
        self.file_list.pack(side="bottom", fill="both", expand=True)
        self.file_list.bind("<Double-Button-1>", lambda _: self.cd_dir())

        tk.Button(
            rttop,
            text="上传",
            command=self.upload,
        ).pack(side="left", fill="y")

        tk.Button(
            rttop,
            text="下载",
            command=self.download,
        ).pack(side="left", fill="y")

        tk.Button(
            rttop,
            text="删除",
            command=self.delete,
        ).pack(side="left", fill="y")

        tk.Button(
            rttop,
            text="改名",
            command=self.rename,
        ).pack(side="left", fill="y")

        self.remote_dir_base = tk.StringVar()
        dir_base_select = ttk.Combobox(
            rttop,
            values=[
                "$home",
                "$release",
                "$system",
                "$syspar",
                "$temp",
                "$options",
                "$backup",
                "$internal",
            ],
            textvariable=self.remote_dir_base,
            state="readonly",
            width=9,
        )
        dir_base_select.pack(side="left", fill="y")
        dir_base_select.bind("<<ComboboxSelected>>", lambda _: self.list_remote())

        self.remote_dir = tk.StringVar()
        remote_dir_input = tk.Entry(rttop, textvariable=self.remote_dir)
        remote_dir_input.pack(side="right", fill="both", expand=True)
        remote_dir_input.bind("<Return>", lambda _: self.list_remote())

        self.system_name = tk.StringVar()
        tk.Label(rbottom, text="系统名称").pack(side="left", fill="y")
        tk.Label(rbottom, textvariable=self.system_name).pack(side="left", fill="y")

        self.system_version = tk.StringVar()
        tk.Label(rbottom, text="系统版本").pack(side="left", fill="y")
        tk.Label(rbottom, textvariable=self.system_version).pack(side="left", fill="y")

    def refresh_robot_list(self):
        self.robot_list.delete(0, tk.END)
        for robot in self.get_robots_from_file():
            self.robot_list.insert(tk.END, robot)

    def add_controller(self):
        result = self.ask_string("添加控制器", "控制器 IP 地址")
        if result:
            robots = self.get_robots_from_file()
            robots.append(result)
            robots = list(dict.fromkeys(robots))

            self.write_robots_to_file(robots)
            self.refresh_robot_list()

    def del_controller(self):
        robot = self.get_select_robot()
        if not robot:
            return

        if not messagebox.askyesno("二次确认", f"确定删除控制器 {robot} 吗"):
            return

        robots = self.get_robots_from_file()
        if robot not in robots:
            return

        robots.remove(robot)
        robots = list(dict.fromkeys(robots))

        self.write_robots_to_file(robots)
        self.refresh_robot_list()

    def connect(self):
        robot = self.get_select_robot()
        if not robot:
            return

        def do_in_new_thread():
            with RWSApi(robot) as api:
                info = api.check_system()
                self.after(0, self.system_name.set, info["name"])
                self.after(0, self.system_version.set, info["version"])
                if not info["success"]:
                    return

                self.after(0, self.remote_dir_base.set, "$home")
                self.after(0, self.remote_dir.set, "/")
                self.after(0, self.list_remote)

        threading.Thread(target=do_in_new_thread, daemon=True).start()

    def upload(self):
        remote_dir_base = self.remote_dir_base.get()
        remote_dir = self.remote_dir.get().removeprefix("/").removesuffix("/")
        remote_path = remote_dir_base + "/" + remote_dir

        file_path = filedialog.askopenfilename(
            title="上传文件",
            initialdir=os.path.expanduser("~"),
        )

        if not file_path:
            return

        splash = SplashScreen(
            "正在上传文件...",
            mainwindow=self,
            block_main=True,
            progressbar={"mode": "determinate", "maximum": 100},
        )

        def update_splash(uploaded: int, total: int):
            if total > 0:
                percent = uploaded / total * 100
                self.after(0, splash.set_progress, percent)
                self.after(0, splash.update_message, f"已上传 {uploaded}/{total} 字节")

            else:
                self.after(0, splash.update_message, f"已上传 {uploaded} 字节")

        splash.show()
        update_splash(0, 0)

        def do_in_new_thread():
            with RWSApi(self.last_select_robot) as api:
                if not api.upload_file(file_path, remote_path, update_splash):
                    self.after(0, splash.update_message, "上传失败")
                    self.after(0, splash.close, 3)

                else:
                    self.after(0, splash.close, 0)

                self.after(0, self.list_remote)

        threading.Thread(target=do_in_new_thread, daemon=True).start()

    def download(self):
        file = self.get_select_file()
        if not file or file.endswith("/"):
            return

        remote_dir_base = self.remote_dir_base.get()
        remote_dir = self.remote_dir.get().removeprefix("/").removesuffix("/")
        remote_path = remote_dir_base + "/"

        if remote_dir == "":
            remote_path += file

        else:
            remote_path += remote_dir + "/" + file

        file_path = filedialog.asksaveasfilename(
            title="保存文件",
            initialdir=os.path.expanduser("~"),
            initialfile=file,
        )

        if not file_path:
            return

        splash = SplashScreen(
            "正在下载文件...",
            mainwindow=self,
            block_main=True,
            progressbar={"mode": "determinate", "maximum": 100},
        )

        def update_splash(downloaded: int, total: int):
            if total > 0:
                percent = downloaded / total * 100
                splash.set_progress(percent)
                splash.update_message(f"已下载 {downloaded}/{total} 字节")

            else:
                splash.update_message(f"已下载 {downloaded} 字节")

        splash.show()
        update_splash(0, 0)

        def do_in_new_thread():
            with RWSApi(self.last_select_robot) as api:
                for status in api.download_file(remote_path, file_path):
                    if not status["success"]:
                        self.after(0, splash.update_message, "下载失败")
                        self.after(0, splash.close, 3)
                        return

                    self.after(0, update_splash, status["downloaded"], status["total"])
                self.after(0, splash.close, 0)

        threading.Thread(target=do_in_new_thread, daemon=True).start()

    def delete(self):
        file = self.get_select_file()
        if not file:
            return

        if not messagebox.askyesno("二次确认", f"确定删除 {file} 吗"):
            return

        remote_dir_base = self.remote_dir_base.get()
        remote_dir = self.remote_dir.get().removeprefix("/").removesuffix("/")
        remote_path = remote_dir_base + "/"

        if remote_dir == "":
            remote_path += file

        else:
            remote_path += remote_dir + "/" + file

        remote_path = remote_path.removesuffix("/")

        def do_in_new_thread():
            with RWSApi(self.last_select_robot) as api:
                if not api.delete(remote_path):
                    self.after(0, messagebox.showerror, "错误", "删除失败")

                self.after(0, self.list_remote)

        threading.Thread(target=do_in_new_thread, daemon=True).start()

    def rename(self):
        file = self.get_select_file()
        if not file:
            return

        new_name = self.ask_string("重命名", file)
        if not new_name:
            return

        remote_dir_base = self.remote_dir_base.get()
        remote_dir = self.remote_dir.get().removeprefix("/").removesuffix("/")
        remote_path = remote_dir_base + "/"

        if remote_dir == "":
            remote_path += file

        else:
            remote_path += remote_dir + "/" + file

        remote_path = remote_path.removesuffix("/")
        new_name = new_name.removesuffix("/")

        def do_in_new_thread():
            with RWSApi(self.last_select_robot) as api:
                if not api.rename(remote_path, new_name):
                    self.after(0, messagebox.showerror, "错误", "改名失败")

                self.after(0, self.list_remote)

        threading.Thread(target=do_in_new_thread, daemon=True).start()

    def cd_dir(self):
        dir = self.get_select_file()
        if not dir or not dir.endswith("/"):
            return

        dir = dir.removesuffix("/")
        remote_dir = self.remote_dir.get().removeprefix("/")

        if dir == "..":
            remote_dir = "/" + "/".join(remote_dir.split("/")[:-1])

        else:
            if remote_dir == "":
                remote_dir = "/" + dir

            else:
                remote_dir = "/" + remote_dir + "/" + dir

        self.remote_dir.set(remote_dir)
        self.list_remote()

    def list_remote(self):
        remote_dir_base = self.remote_dir_base.get()
        remote_dir = self.remote_dir.get().removeprefix("/")
        remote_path = remote_dir_base + "/" + remote_dir

        self.file_list.delete(0, tk.END)

        def do_in_new_thread():
            with RWSApi(self.last_select_robot) as api:
                data = api.list_remote(remote_path)

                if remote_dir != "":
                    self.after(0, self.file_list.insert, tk.END, "../")

                for dir in data["dirs"]:
                    self.after(0, self.file_list.insert, tk.END, dir + "/")

                for file in data["files"]:
                    self.after(0, self.file_list.insert, tk.END, file)

        threading.Thread(target=do_in_new_thread, daemon=True).start()

    def get_robots_from_file(self) -> list[str]:
        with self.robots_file.open() as f:
            return json.load(f)

    def write_robots_to_file(self, robots: list[str]):
        with self.robots_file.open("w") as f:
            json.dump(robots, f, ensure_ascii=False, indent=2)

    def get_select_robot(self) -> str | None:
        index: tuple[int] = tuple(self.robot_list.curselection())  # type: ignore
        if not index:
            return

        robot = str(self.robot_list.get(index[0]))  # type: ignore
        self.last_select_robot = robot
        return robot

    def get_select_file(self) -> str | None:
        index: tuple[int] = tuple(self.file_list.curselection())  # type: ignore
        if not index:
            return

        return str(self.file_list.get(index[0]))  # type: ignore

    def ask_string(self, title: str, prompt: str):
        return AskStringDialog(self, title, prompt).result


class AskStringDialog(simpledialog.Dialog):
    def __init__(self, parent: tk.Tk, title: str, prompt: str):
        self.prompt = prompt
        super().__init__(parent, title)

    def body(self, master: tk.Frame) -> tk.Entry:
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
        self.result = self.entry.get() or None


class RWSApi:
    username = "Default User"
    password = "robotics"

    def __init__(self, controller_ip: str):
        self.session = BaseUrlSession()
        self.session.auth = HTTPDigestAuth(self.username, self.password)
        self.session.base_url = f"http://{controller_ip}"
        self.session.params.update({"json": "1"})

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.session.close()

    def check_system(self) -> check_system_response:
        try:
            resp = self.session.get("/rw/system")
            resp.raise_for_status()

            for state in resp.json()["_embedded"]["_state"]:
                if state["_type"] == "sys-system-li":
                    return {
                        "success": True,
                        "name": state["name"],
                        "version": state["rwversion"],
                    }

            return {
                "success": False,
                "name": "解析失败",
                "version": "解析失败",
            }

        except:
            return {
                "success": False,
                "name": "获取失败",
                "version": "获取失败",
            }

    def list_remote(self, path: str) -> list_remote_response:
        try:
            dirs: list[str] = []
            files: list[str] = []

            resp = self.session.get(f"/fileservice/{path}")
            resp.raise_for_status()

            for state in resp.json()["_embedded"]["_state"]:
                type = state["_type"]
                name = state["_title"]

                if type == "fs-dir":
                    dirs.append(name)

                elif type == "fs-file":
                    files.append(name)

            return {"dirs": dirs, "files": files}

        except:
            return {"dirs": [], "files": []}

    def download_file(
        self,
        file: str,
        save_to: str,
    ) -> Generator[download_file_response]:
        try:
            with self.session.get(f"/fileservice/{file}", stream=True) as resp:
                resp.raise_for_status()

                downloaded = 0
                total = int(resp.headers.get("Content-Length", 0))

                with open(save_to, "wb") as f:
                    for chunk in resp.iter_content(chunk_size=1024):
                        if chunk:
                            f.write(chunk)

                            downloaded += len(chunk)
                            yield {
                                "success": True,
                                "downloaded": downloaded,
                                "total": total,
                            }

        except:
            yield {
                "success": False,
                "downloaded": 0,
                "total": 0,
            }

    def upload_file(
        self,
        file: str,
        remote: str,
        updater: Callable[[int, int], None],
    ) -> bool:
        total = os.path.getsize(file)
        updater(0, total)

        try:
            with open(file, "rb") as f:
                content = f.read()

            resp = self.session.put(
                f"/fileservice/{remote}/{pathlib.Path(file).name}",
                data=content,
                headers={"Content-Type": "application/octet-stream"},
            )

            resp.raise_for_status()

            updater(total, total)
            return True

        except:
            updater(0, 0)
            return False

    def rename(self, path: str, new_name: str) -> bool:
        try:
            resp = self.session.post(
                f"/fileservice/{path}",
                data={
                    "fs-action": "rename",
                    "fs-newname": new_name,
                },
            )

            resp.raise_for_status()
            return True

        except:
            return False

    def delete(self, path: str) -> bool:
        try:
            resp = self.session.delete(f"/fileservice/{path}")
            resp.raise_for_status()
            return True

        except:
            return False


if __name__ == "__main__":
    app = App()
    app.mainloop()
