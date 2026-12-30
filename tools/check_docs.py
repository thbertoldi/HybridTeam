"""Check the product guides, linked illustrations and recorded metrics offline."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def prose(path):
    """Skip fenced examples so their comments and sample links are not part of the guide."""
    fence = None
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if fence:
            if line.strip() == fence:
                fence = None
        elif match := re.match(r"^\s*(`{3,}|~{3,})", line):
            fence = match[1]
        else:
            yield number, line


def anchors(path):
    for _, line in prose(path):
        if match := re.match(r"^#{1,6}\s+(.+)", line):
            yield re.sub(r"[^\w -]", "", match[1].lower().strip()).replace(" ", "-")


def check_links(root):
    start = root / "README.md"
    if not start.is_file():
        yield "Missing README.md"
        return
    docs = root / "docs"
    guides = set(docs.rglob("*.md"))
    illustrations = {
        path
        for folder in ("images", "diagrams")
        for path in (docs / folder).rglob("*")
        if path.suffix.lower() in {".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif"}
        and path.is_file()
    }
    pending = [start]
    seen = set()
    while pending:
        page = pending.pop()
        if page in seen:
            continue
        seen.add(page)
        for number, line in prose(page):
            line = re.sub(r"`[^`]*`", "", line)
            for link in re.findall(r"\]\(([^\s)]+)\)", line):
                if re.match(r"(?:[\w+.-]+:|//)", link):
                    continue
                name, _, fragment = link.partition("#")
                target = (page.parent / name).resolve() if name else page
                location = f"{page.relative_to(root)}:{number}"
                if not target.is_relative_to(root) or not target.exists():
                    yield f"{location} invalid local link {link}"
                    continue
                if (
                    fragment
                    and target.suffix == ".md"
                    and fragment not in anchors(target)
                ):
                    yield f"{location} missing heading {link}"
                illustrations.discard(target)
                if target.suffix == ".md" and target.is_file():
                    pending.append(target)

    for guide in sorted(guides - seen):
        yield f"{guide.relative_to(root)} is unreachable from README.md"
    for path in sorted(illustrations):
        yield f"{path.relative_to(root)} has no link from a reachable guide"


def check_metrics(root):
    source = root / "workspace/hybridteam_workspace/metrics.py"
    guide = root / "docs/usage.md"
    for path in (source, guide):
        if not path.is_file():
            yield f"Missing {path.relative_to(root)}"
            return
    exported = set(
        re.findall(r"# HELP (hybridteam_\w+) ", source.read_text(encoding="utf-8"))
    )
    documented = {
        match[1]
        for _, line in prose(guide)
        if (match := re.match(r"^\|\s*`(hybridteam_\w+)[`{]", line))
    }
    if not exported:
        yield "No metric declarations found in metrics.py"
    for name in sorted(exported - documented):
        yield f"docs/usage.md is missing exported metric {name}"
    for name in sorted(documented - exported):
        yield f"docs/usage.md describes unknown metric {name}"


def check(root=ROOT):
    return [*check_links(root), *check_metrics(root)]


if __name__ == "__main__":
    errors = check()
    if errors:
        sys.exit("\n".join(errors))
    print("Product guide links, navigation and metric names match the checkout.")
