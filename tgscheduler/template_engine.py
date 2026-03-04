from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

TEMPLATES_DIR = Path("templates")


def render(template_name: str, vars: dict) -> str:
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=False)
    env.filters["strftime"] = lambda dt, fmt="%d.%m.%Y": dt.strftime(fmt)
    return env.get_template(template_name).render(now=datetime.now(), **vars)


def list_templates() -> list[str]:
    if not TEMPLATES_DIR.exists():
        return []
    return sorted(f.name for f in TEMPLATES_DIR.glob("*.j2"))
