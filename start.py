"""本机启动器。提供 DATABASE_URL 时使用外部 PostgreSQL。"""

import os
import secrets
import shutil
import subprocess
import sys

from db import BASE, DB_PORT, ROOT, URL, initialize


def postgres(stop=False):
    BASE.mkdir(exist_ok=True)
    native = BASE / "native"
    if not native.exists():
        native = BASE / "node_modules/@embedded-postgres/windows-x64/native"
    if not (native / "bin/pg_ctl.exe").exists():
        if stop:
            return
        if os.name != "nt" or not shutil.which("npm.cmd"):
            sys.exit("请安装 Node.js / npm 或设置 DATABASE_URL 连接 PostgreSQL")
        subprocess.run(
            [
                shutil.which("npm.cmd"),
                "install",
                "--prefix",
                str(BASE),
                "--ignore-scripts",
                "--no-audit",
                "--no-fund",
                "@embedded-postgres/windows-x64@17.10.0-beta.17",
            ],
            cwd=BASE,
            check=True,
        )

    def run(tool, *args, check=False, **options):
        return subprocess.run(
            [str(native / "bin" / (tool + ".exe")), *args],
            cwd=BASE,
            check=check,
            **options,
        )

    if stop:
        return run("pg_ctl", "-D", "db", "-w", "stop", "-m", "fast", check=True)
    if not (BASE / "db/PG_VERSION").exists():
        key = BASE / "db.key"
        if not key.exists():
            key.write_text(secrets.token_hex(24))
        run(
            "initdb",
            "-D",
            "db",
            "--username=yingji",
            "--pwfile=db.key",
            "--auth=scram-sha-256",
            "--encoding=UTF8",
            "--locale=C",
            check=True,
        )
    if run("pg_ctl", "-D", "db", "status", capture_output=True).returncode:
        run(
            "pg_ctl",
            "-D",
            "db",
            "-l",
            "pg.log",
            "-o",
            f"-p {DB_PORT} -h 127.0.0.1",
            "-w",
            "start",
            check=True,
        )


if __name__ == "__main__":
    os.chdir(ROOT)
    stop = "--stop-db" in sys.argv
    if not URL:
        postgres(stop)
    if not stop:
        initialize()
        if "--init" not in sys.argv:
            from app import app

            port = int(os.getenv("PORT", "5086"))
            if "--open" in sys.argv:
                import webbrowser
                from threading import Timer

                Timer(1, webbrowser.open, args=[f"http://127.0.0.1:{port}/"]).start()
            app.run(host="127.0.0.1", port=port, debug=False)
