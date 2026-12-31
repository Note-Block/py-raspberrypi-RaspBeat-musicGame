"""在树莓派上同步并测试：SSH 登录 → git pull（或首次 clone）→ 运行 -playMusic。

用法：
    python tools/pi_deploy.py --host 192.168.2.105 --user pi --path ~/RaspBeat
    python tools/pi_deploy.py --host 192.168.2.105 --user pi --password xxxx --path ~/RaspBeat

优先用本机 `~/.ssh/id_ed25519` 免密登录；没有密钥时才回到密码。
同步方式：仓库在 GitHub 上，所以树莓派侧执行 `git pull` 即可，无需传文件。
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import paramiko

SSH_KEY = Path.home() / ".ssh" / "id_ed25519"
REPO_URL = "https://github.com/Note-Block/py-raspberrypi-RaspBeat-musicGame.git"


def connect(host: str, port: int, user: str, password: str | None = None) -> paramiko.SSHClient:
    cli = paramiko.SSHClient()
    cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    kw = dict(timeout=15, look_for_keys=False, allow_agent=False)
    if SSH_KEY.exists():
        kw["key_filename"] = str(SSH_KEY)
    else:
        kw["password"] = password or ""
    cli.connect(host, port=port, username=user, **kw)
    return cli


def run(cli: paramiko.SSHClient, cmd: str, timeout: int = 120) -> tuple[int, str]:
    _in, out, err = cli.exec_command(cmd, timeout=timeout)
    code = out.channel.recv_exit_status()
    text = out.read().decode("utf-8", "ignore") + err.read().decode("utf-8", "ignore")
    print(f"$ {cmd}\n{text}".rstrip())
    return code, text


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="192.168.2.105")
    ap.add_argument("--port", type=int, default=22)
    ap.add_argument("--user", default="pi")
    ap.add_argument("--password", default=None)
    ap.add_argument("--path", default="~/py-raspberrypi-RaspBeat-musicGame")
    ap.add_argument("--play", default="testSong", help="同步后试播的曲目名")
    ap.add_argument("--no-play", action="store_true", help="只同步不试播")
    args = ap.parse_args()

    cli = connect(args.host, args.port, args.user, args.password)
    try:
        run(cli, "hostname; uname -m; python3 --version")
        # 目录存在就 pull，不存在就 clone
        code, _ = run(cli, f"test -d {args.path}/.git")
        if code != 0:
            run(cli, f"git clone --depth 1 {REPO_URL} {args.path}")
        else:
            run(cli, f"cd {args.path} && git fetch --all && git reset --hard origin/main")
        run(cli, f"cd {args.path} && git --no-pager log --oneline -3")
        if not args.no_play:
            # 试播 5 秒（Ctrl+C 中断），只看能否解析并起音
            run(cli, f"cd {args.path} && timeout 6 python3 main.py -playMusic {args.play} || true",
                timeout=30)
        run(cli, f"cd {args.path} && timeout 8 python3 main.py -playMusic {args.play} -loop -simulate || true",
            timeout=40)
    finally:
        cli.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
