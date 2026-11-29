import json
import pathlib
import shutil
import tkinter as tk
from tkinter import ttk


class App(tk.Tk):
    base_dir = pathlib.Path.home() / "abbman"
    robots_file = base_dir / "robots.json"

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

        self.remote_dir_base = tk.StringVar()
        dir_base_select = ttk.Combobox(
            rttop,
            values=[
                "$home",
                "$release",
                "$system",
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

        tk.Button(
            rbottom,
            text="恢复备份",
            command=self.restore_backup,
        ).pack(side="right", fill="y")

        tk.Button(
            rbottom,
            text="创建备份",
            command=self.create_backup,
        ).pack(side="right", fill="y")

    def refresh_robot_list(self):
        with self.robots_file.open() as f:
            robots: list[str] = json.load(f)

        self.robot_list.delete(0, tk.END)
        for robot in robots:
            self.robot_list.insert(tk.END, robot)

    def add_controller(self):
        pass

    def del_controller(self):
        pass

    def connect(self):
        pass

    def upload(self):
        pass

    def download(self):
        pass

    def list_remote(self):
        pass

    def create_backup(self):
        pass

    def restore_backup(self):
        pass


if __name__ == "__main__":
    app = App()
    app.mainloop()
