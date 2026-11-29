import json
import os
import sqlite3
import tempfile
from http.client import HTTPException
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from PyQt5.QtCore import QObject, pyqtSignal


BASES = {"https://api.kimi.com/coding", "https://api.kimi.ai/coding"}
KEY_FIELDS = ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY")


def settings_path():
    return Path.home() / ".claude/settings.json"


def endpoint(env):
    return env.get("ANTHROPIC_BASE_URL", "").rstrip("/").removesuffix("/v1")


def connection():
    try:
        env = json.loads(settings_path().read_bytes())["env"]
        base = endpoint(env)
        if base in BASES:
            return base, next((env[k] for k in KEY_FIELDS if env.get(k)), "")
    except (OSError, KeyError, ValueError, AttributeError, TypeError):
        pass
    raise ValueError("请先在 CC Switch 中选择 Kimi For Coding。")


def kimi_request(resource, *, base=None, key=None):
    if base is None:
        base, key = connection()
    if base not in BASES or not isinstance(key, str) or not key:
        raise ValueError("请先设置 Kimi API Key。")
    if not key.isascii() or any(not 33 <= ord(ch) <= 126 for ch in key):
        raise ValueError("密钥格式不正确，请粘贴完整的 API Key。")
    return Request(base + "/v1/" + resource,
                   headers={"Authorization": "Bearer " + key, "Accept": "application/json"})


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Reply:
    def __init__(self):
        self.status = None
        self.data = b""
        self.cancelled = False

    def abort(self):
        self.cancelled = True


class ProviderNetwork(QObject):
    finished = pyqtSignal(object)

    def get(self, request):
        reply = Reply()

        def fetch():
            try:
                with build_opener(NoRedirect()).open(request, timeout=12) as response:
                    data = response.read(2_000_001)
                    if len(data) <= 2_000_000:
                        reply.status = response.status
                        reply.data = data
            except HTTPError as exc:
                reply.status = exc.code
                exc.close()
            except (OSError, HTTPException, ValueError):
                pass
            if not reply.cancelled:
                try:
                    self.finished.emit(reply)
                except RuntimeError:
                    pass  # The owning dialog closed while the request was in flight.

        Thread(target=fetch, daemon=True).start()
        return reply


def available_models(reply):
    status = reply.status
    if status in (401, 403):
        raise ValueError(f"Kimi 拒绝了这把密钥（HTTP {status}），请检查密钥或会员权限。")
    if status != 200:
        raise ValueError(f"无法读取模型列表（HTTP {status}）。" if status else "连接 Kimi 失败，请稍后重试。")
    try:
        data = json.loads(reply.data)["data"]
        models = list(dict.fromkeys(row["id"] for row in data
                                    if isinstance(row, dict) and isinstance(row.get("id"), str) and row["id"]))
    except (ValueError, TypeError, KeyError):
        models = []
    if not models:
        raise ValueError("Kimi 没有返回可用模型。")
    return models


def private_replace(path, content):
    f = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    tmp = Path(f.name)
    try:
        with f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def save_verified_key(new_key, expected):
    # The validation reply belongs to the endpoint and account captured when it started.
    live = settings_path()
    original = live.read_bytes()
    doc = json.loads(original)
    env = doc["env"]
    old_key = next((env[k] for k in KEY_FIELDS if env.get(k)), "")
    if (endpoint(env), old_key) != expected:
        raise ValueError("验证期间当前 API 配置已改变，请重新验证。")
    cc = Path.home() / ".cc-switch"
    db = sqlite3.connect((cc / "cc-switch.db").as_uri() + "?mode=rw", uri=True, timeout=2)
    installed = None
    try:
        db.execute("BEGIN IMMEDIATE")
        prefs = json.loads((cc / "settings.json").read_bytes())
        provider = prefs.get("currentProviderClaude")
        row = db.execute("""SELECT id, settings_config, meta FROM providers WHERE app_type='claude'
                            AND ((? IS NULL AND is_current=1) OR id=?)""", (provider, provider)).fetchone()
        if not row:
            raise ValueError("CC Switch 的 Claude 配置已改变，请重新选择 Kimi 后再试。")
        stored = json.loads(row[1])
        saved_env = stored["env"]
        if endpoint(saved_env) != expected[0]:
            raise ValueError("CC Switch 和 Claude Code 当前使用不同的 API 地址，请先选中同一个 Kimi 配置。")
        field = json.loads(row[2] or "{}").get("apiKeyField")
        if field not in KEY_FIELDS:
            field = next((k for k in KEY_FIELDS if k in saved_env or k in env), "ANTHROPIC_API_KEY")
        for target in (saved_env, env):
            for k in KEY_FIELDS:
                target.pop(k, None)
            target[field] = new_key
        db.execute("UPDATE providers SET settings_config=? WHERE app_type='claude' AND id=?",
                   (json.dumps(stored, ensure_ascii=False), row[0]))
        if live.read_bytes() != original:
            raise ValueError("Claude Code 配置刚被其他程序修改，请重新验证。")
        replacement = (json.dumps(doc, ensure_ascii=False, indent=2) + "\n").encode()
        private_replace(live, replacement)
        installed = replacement
        db.commit()
    except Exception:
        db.rollback()
        if installed is not None and live.read_bytes() == installed:
            private_replace(live, original)
        raise
    finally:
        db.close()
