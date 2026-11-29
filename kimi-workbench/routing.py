"""Fast paths for unambiguous turns. Other questions can request tools from a lightweight first pass."""
import re
from pathlib import Path

from attachments import IMAGE_TYPES


_GREETING = re.compile(r"(?:你好(?:呀|啊|哇)?|您好|嗨|哈[喽啰罗]|早上好|晚上好|hello|hi|hey)[\s!！。,.，~～👋]*", re.I)
_ACTION = re.compile(
    r"^(?:(?:请你?|麻烦你?|能不能|帮我|帮忙|直接|先|再|现在|把|去)\s*)*"
    r"(?:读(?:取|一下|一读)?|打开|查看|检查|修改|编辑|改(?:一下|一改)?|写入|创建|新建|删除|重命名|搜索|查找|运行|执行|测试|修复|更新|提交)"
    r".{0,60}?(?:文件|目录|仓库|项目|代码|脚本|分支|测试|命令|终端|网页|网址|README\b|[\w./\\-]+\.[a-z0-9]{1,10}\b)"
    r"|^(?:(?:请你?|麻烦你?|帮我|现在)\s*)*(?:把|将).{0,45}?(?:文件|代码|脚本|项目|[\w./\\-]+\.[a-z0-9]{1,10})[^。！？!?\n]*?(?:改|更新|重命名|写入|移到)"
    r"|^(?:(?:please|can you|could you)\s+)*(?:read|open|edit|modify|inspect|list|search|run|fix|update|create)\s+"
    r".{0,60}?(?:\b(?:file|folder|directory|repo|tests?|code|script|command|readme)\b|[\w./\\-]+\.[a-z0-9]{1,10}\b)",
    re.I)
_EXPLANATION = re.compile(r"怎么|如何|是什么|什么意思|为什么|示例|举例|只(?:想|需|要).{0,5}解释|不要(?:实际)?(?:执行|修改|读)|\bhow (?:do|to|can)|\bwhat (?:is|does)", re.I)
_CONTINUE = re.compile(r"(?:继续(?:吧|做|改|执行)?|按(?:刚才|上面|这个|计划).{0,8}(?:做|改|执行)|接着(?:做|改)|go ahead|continue|proceed)[\s.!！。]*", re.I)


def auto_route(text, files=(), previous_tools=False):
    if any(Path(f).suffix.lower() not in IMAGE_TYPES or Path(f).is_dir() for f in files):
        return "project"
    text = text.strip()
    if not files and _GREETING.fullmatch(text):
        return "greeting"
    if _ACTION.search(text) and not _EXPLANATION.search(text):
        return "project"
    if previous_tools and _CONTINUE.fullmatch(text):
        return "project"
    return "decide"
