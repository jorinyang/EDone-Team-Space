"""Admin-managed, per-model API connections. No provider secrets in model records."""
from __future__ import annotations

import os
import re
import stat
from typing import Literal

from pydantic import SecretStr

from . import compute_budget as budget, compute_endpoint as endpoint, core as C
from .core import Field, Model, Problem, require

# The dot is illegal in Sub2API channel names and protection configurations.
CHANNEL = "direct.api"


class ConnectionInput(Model):
    provider: str = Field(max_length=24)
    base_url: str = Field(min_length=1, max_length=512, exclude=True)
    api_key: SecretStr | None = Field(default=None, max_length=2048, exclude=True, repr=False)


class Catalog(ConnectionInput):
    id: budget.ModelID | None = None
    revision: budget.Count | None = None


class DirectEntry(budget.ModelFields, ConnectionInput):
    channel: Literal["direct.api"] = CHANNEL


def _cipher(*, create=False):
    """Create once under the workspace write lock. Back up separately from SQLite."""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError:
        raise Problem(503, "直连密钥加密组件不可用，请联系运维核对服务依赖") from None
    path = C.STATE / "compute-direct.key"
    flags = getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    try:
        if create and not path.exists():
            with os.fdopen(os.open(path, flags | os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as dst:
                dst.write(AESGCM.generate_key(bit_length=256))
                dst.flush()
                os.fsync(dst.fileno())
        if path.is_symlink():
            raise ValueError
        with os.fdopen(os.open(path, flags | os.O_RDONLY | getattr(os, "O_NONBLOCK", 0)), "rb") as src:
            info = os.fstat(src.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_size != 32 or
                    os.name == "posix" and (info.st_mode & 0o077 or info.st_uid != os.geteuid())):
                raise ValueError
            return AESGCM(src.read(32))
    except (OSError, ValueError):
        raise Problem(503, "直连密钥文件不可用，请由运维检查文件、权限或恢复备份") from None


def key_available():
    try:
        _cipher()
        return True
    except Problem:
        return False


def _binding(model, provider, base_url, revision):
    return C.dump([model, provider, base_url, revision]).encode()


def _saved(db, model, revision, *, enabled=False):
    row = C.one(db, """SELECT m.provider,m.enabled,d.base_url,d.sealed_key
                    FROM compute_models m JOIN compute_direct d ON d.id=m.id
                    WHERE m.id=? AND m.revision=? AND m.channel=?""", (model, revision, CHANNEL))
    require(row and (not enabled or row["enabled"]), "直连配置已变更，请刷新后重试", 409)
    return row


def _open(row, model, revision):
    cipher = _cipher()
    from cryptography.exceptions import InvalidTag

    blob = row["sealed_key"]
    aad = _binding(model, row["provider"], row["base_url"], revision)
    try:
        return cipher.decrypt(blob[:12], blob[12:], aad).decode("ascii")
    except (ValueError, InvalidTag, TypeError):
        raise Problem(503, "直连密钥无法读取，请联系管理员核对配置") from None


def destination(entry):
    # Recheck the reserved revision before dispatch. Never send a pending prompt
    # to a newly configured destination, even if it uses the same model ID.
    with C.connection() as db:
        row = _saved(db, entry["id"], entry["revision"], enabled=True)
    return row["base_url"], _open(row, entry["id"], entry["revision"])


def resolve(db, data: Catalog | DirectEntry):
    require(data.provider in budget.PROVIDERS, "请选择模型厂商", 422)
    url = endpoint.normalize(data.base_url)
    secret = data.api_key.get_secret_value().strip() if data.api_key else ""
    if secret:
        require(re.fullmatch(r"[!-~]{1,2048}", secret) and not secret.startswith("sk-edc-"),
                "请填写服务商的 API Key，不含 Bearer 前缀", 422)
    else:
        require(data.id and data.revision, "请填写服务商的 API Key", 422)
        row = _saved(db, data.id, data.revision)
        require(row["provider"] == data.provider and row["base_url"] == url,
                "服务商或地址已更改，请重新填写 API Key", 422)
        secret = _open(row, data.id, data.revision)
    return url, secret


def save(db, data: DirectEntry):
    url, secret = resolve(db, data)
    # ConnectionInput excludes both connection fields from the shared table.
    # The model revision check and both writes share console's transaction.
    budget.save(db, "compute_models", data)
    cipher = _cipher(create=not C.scalar(db, "SELECT 1 FROM compute_direct LIMIT 1"))
    nonce = os.urandom(12)
    aad = _binding(data.id, data.provider, url, data.revision + 1)
    sealed = nonce + cipher.encrypt(nonce, secret.encode("ascii"), aad)
    db.execute("""INSERT INTO compute_direct(id,base_url,sealed_key) VALUES (?,?,?)
                  ON CONFLICT(id) DO UPDATE SET base_url=excluded.base_url,sealed_key=excluded.sealed_key""",
               (data.id, url, sealed))
