"""Private deployment and channel files. No request to a model or gateway is made."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server.compute_config import CHANNEL, read_config, validate

DEFAULT_HOSTS=(
    "api.openai.com","api.anthropic.com","generativelanguage.googleapis.com","open.bigmodel.cn",
    "api.deepseek.com","dashscope.aliyuncs.com","dashscope-intl.aliyuncs.com",
    "api.minimaxi.com","api.minimax.io","api.moonshot.cn","api.moonshot.ai","api.kimi.com",
)


class Invalid(Exception):
    pass


def check(ok, message):
    if not ok:
        raise Invalid(message)


@contextmanager
def locked(path, *, read_only=False):
    parent=path.parent
    check(path.is_absolute() and parent.is_dir() and not path.is_symlink() and parent==parent.resolve(),
          "请指定独立私有目录中的绝对路径，不能使用符号链接。")
    if os.name!="posix":
        yield
        return
    import fcntl
    check(not parent.stat().st_mode & 0o022, "请先取消目录的组写和其他用户写权限。")
    # The service can traverse a 0711 directory but cannot list its files.
    # Readers validate one descriptor and writers always replace atomically.
    if read_only:
        yield
        return
    fd=os.open(parent,os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def private_write(path, data, group=None):
    with tempfile.NamedTemporaryFile("w",prefix=".edone-",delete=False,encoding="utf-8",
                                     newline="\n",dir=path.parent) as out:
        temp=Path(out.name)
        try:
            if os.name=="posix":
                if group:
                    import grp
                    os.fchown(out.fileno(),-1,grp.getgrnam(group).gr_gid)
                elif path.exists():
                    info=path.stat()
                    if info.st_mode & 0o040:
                        os.fchown(out.fileno(),-1,info.st_gid)
                        group="preserved"
                os.fchmod(out.fileno(),0o640 if group else 0o600)
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            out.close()
            os.replace(temp,path)
        finally:
            out.close()
            temp.unlink(missing_ok=True)


def initialize(args):
    check(not args.file.exists(),"环境文件已存在，请妥善保管，禁止重建覆盖。")
    check(re.fullmatch(r"[A-Za-z0-9_.+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}",args.admin)
          and len(args.admin)<=180,"请使用有效的管理员邮箱。")
    check(1024<=args.port<=65535,"网关端口须为 1024 至 65535。")
    hosts=args.host or list(DEFAULT_HOSTS)
    check(all(re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9.-]{0,248}\.[a-zA-Z]{2,}",h) for h in hosts),
          "请填写允许的厂商域名，不含协议、端口和路径。")
    values={
        "EDONE_GATEWAY_PORT":args.port, "EDONE_GATEWAY_ADMIN":args.admin,
        "EDONE_GATEWAY_PASSWORD":"Ed1-"+secrets.token_urlsafe(24),
        "EDONE_PG_PASSWORD":secrets.token_hex(32), "EDONE_REDIS_PASSWORD":secrets.token_hex(32),
        "EDONE_GATEWAY_JWT":secrets.token_hex(32), "EDONE_GATEWAY_TOTP":secrets.token_hex(32),
        "EDONE_GATEWAY_HOSTS":",".join(dict.fromkeys(hosts)),
    }
    private_write(args.file,"".join(f"{k}={v}\n" for k,v in values.items()))
    print("已创建独立环境文件。首次管理凭据请在服务器私有终端查看，并安全备份整个文件。")


def channels(args):
    if args.file.exists():
        origin,items=read_config(args.file)
        check(not getattr(args,"origin",None) or args.origin.rstrip("/")==origin,
              "现有网关地址与指定地址不一致，请单独核验新的通道文件。")
    else:
        check(args.command=="put","未找到现有通道配置。")
        origin,items=validate(args.origin or "http://127.0.0.1:19326",{})
    if args.command=="check":
        print("通道文件有效，仅检查本地格式与权限。")
    elif args.command=="put":
        check(CHANNEL.fullmatch(args.name),"通道名称限 1 至 48 个字母、数字、下划线和连字符。")
        check(args.name not in items or args.rotate,"已有同名通道，轮换时请使用 --rotate。")
        check(not args.rotate or args.name in items,"要轮换的通道不存在。")
        check(args.stdin or sys.stdin.isatty(),"请在交互式终端输入，或通过 --stdin 从密钥管理器读取。")
        secret=(sys.stdin.readline(514).rstrip("\r\n") if args.stdin
                else getpass.getpass("输入受限的 Sub2API 分组密钥，输入不会回显："))
        items[args.name]=secret
        validate(origin,items)
    else:
        check(args.name in items,"指定通道不存在。")
        del items[args.name]
    if args.command!="check":
        data=json.dumps(dict(origin=origin,channels=items),indent=2,sort_keys=True)
        private_write(args.file,data+"\n",args.group)
    print("已配置通道数量",len(items))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="command",required=True)
    for name in ("init","put","drop","check"):
        cmd=commands.add_parser(name)
        cmd.add_argument("--file",type=Path,required=True)
        if name=="init":
            cmd.add_argument("--admin",required=True)
            cmd.add_argument("--port",type=int,default=19326)
            cmd.add_argument("--host",action="append",help="Approved vendor hostname. May be repeated.")
        if name in ("put","drop"):
            cmd.add_argument("--name",required=True)
            cmd.add_argument("--group",help="POSIX group permitted to read the private channel file.")
        if name=="put":
            cmd.add_argument("--origin",help="For a new file only. Defaults to http://127.0.0.1:19326.")
            cmd.add_argument("--rotate",action="store_true")
            cmd.add_argument("--stdin",action="store_true")
    args=parser.parse_args(argv)
    try:
        with locked(args.file,read_only=args.command=="check"):
            (initialize if args.command=="init" else channels)(args)
    except Invalid as exc:
        parser.error(str(exc))
    except (ValueError,KeyError,TypeError,AttributeError,OSError,EOFError,RecursionError):
        parser.error("无法读写安全配置。请核对目标路径、通道密钥、文件格式和权限。")


if __name__=="__main__":
    main()
