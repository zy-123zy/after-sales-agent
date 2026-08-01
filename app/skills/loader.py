"""Skill 加载器:扫描 skills/<name>/SKILL.md,解析 YAML frontmatter。

两级渐进披露:
  一级(常驻提示词):只有 name + description,几十 token;
  二级(按需):load_skill 工具读正文,模型只在任务命中时才付全文字数。

不缓存:文案改动下一轮就生效;目录小、每步只读几个小文件,成本可忽略。
"""
import re
from dataclasses import dataclass
from pathlib import Path

SKILLS_DIR = Path(__file__).resolve().parents[2] / "skills"
MAX_BODY_CHARS = 8000          # 单个技能正文硬上限,防一份超长手册把窗口顶掉

_FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?(.*)\Z", re.S)


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    body: str


def _parse(text: str) -> tuple[dict[str, str], str]:
    """极简 frontmatter 解析:只认单行 key: value,不引入额外 YAML 依赖。"""
    m = _FRONTMATTER.match(text)
    if not m:
        return {}, text.strip()
    meta: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip('"').strip("'")
    return meta, m.group(2).strip()


def all_skills() -> list[Skill]:
    if not SKILLS_DIR.is_dir():
        return []
    out: list[Skill] = []
    for path in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        meta, body = _parse(path.read_text(encoding="utf-8", errors="replace"))
        description = " ".join(meta.get("description", "").split())
        if not description:                 # 没有描述 = 模型无从判断何时用,不进清单
            continue
        out.append(Skill(name=meta.get("name") or path.parent.name,
                         description=description, body=body[:MAX_BODY_CHARS]))
    return out


def get(name: str) -> Skill | None:
    """按名字精确取;名字来自 system 清单,不拼路径,天然挡掉目录穿越。"""
    return next((s for s in all_skills() if s.name == name), None)


def prompt_block() -> str:
    """一级披露:拼在 AGENT_SYSTEM 末尾的静态清单;没有技能时返回空串。"""
    skills = all_skills()
    if not skills:
        return ""
    lines = ["", "## 可用技能(Skill)",
             "下列技能是处理对应任务的操作手册。命中主题时必须先调用 load_skill 读全文,"
             "再按手册步骤执行,不要凭猜测代替手册:",
             *(f"- {s.name}:{s.description}" for s in skills)]
    return "\n".join(lines)
