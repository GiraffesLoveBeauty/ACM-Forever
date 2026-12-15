"""Read public Nowcoder contest problem catalog pages and statements."""

import hashlib
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from .problem_content import HEADING_TAGS, Node, TreeParser

ORIGIN = "https://ac.nowcoder.com"
CATALOG_PAGE_SIZE = 50
EQUATION_HOSTS = {"www.nowcoder.com", "hr.nowcoder.com", "ac.nowcoder.com"}
SAMPLE_FIELDS = {"输入": "input", "输出": "output", "返回值": "output", "说明": "explanation"}


def problem_id(value):
    if not isinstance(value, str):
        raise ValueError("牛客题号须为正整数或 NC 题号，例如 NC330166")
    match = re.fullmatch(r"(?:NC)?([1-9][0-9]{0,8})", value.strip(), re.IGNORECASE)
    if not match:
        raise ValueError("牛客题号须为正整数或 NC 题号，例如 NC330166")
    return match[1]


def problem_url(pid):
    return f"{ORIGIN}/acm/problem/{problem_id(pid)}"


def _parse(raw):
    parser = TreeParser()
    parser.feed(raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw)
    parser.close()
    return parser.root


def _has_class(node, name):
    return name in (node.attrs.get("class") or "").split()


def _find_class(root, name):
    return next((node for node in root.walk() if _has_class(node, name)), None)


def _text(node):
    return " ".join(node.text().split())


def _metadata(pid, title):
    return {
        "platform": "nowcoder",
        "problem_id": pid,
        "contest_id": "",
        "problem_name": title,
        "problem_url": problem_url(pid),
    }


def _catalog_empty(root):
    return any(
        re.fullmatch(
            r"共\s*0\s*条|本题单暂未收录题目[，,]\s*点击此处\s*查看题库全部题目",
            _text(node),
        )
        for node in root.walk()
    )


def _catalog_container(raw):
    root = _parse(raw)
    container = _find_class(root, "js-problem-list")
    if container is None:
        container = _find_class(root, "js-problem-list-container")
    if container is None:
        raise ValueError("牛客目录结构异常")
    return container


def parse_catalog_page(raw):
    return _catalog_rows(_catalog_container(raw))


def parse_catalog_batch(raw, page):
    """Validate the page actually served before marking a portion of the catalog complete."""
    container = _catalog_container(raw)
    pagination = _find_class(container, "pagination")
    if pagination is None:
        raise ValueError("牛客目录缺少分页信息")
    count = re.search(r"共\s*([0-9]+)\s*条", _text(pagination))
    pager = next((node for node in pagination.walk() if node.tag == "ul"), None)
    if not count or pager is None:
        raise ValueError("牛客目录缺少题目总数或页数")
    total = int(count[1])
    pages = (total + CATALOG_PAGE_SIZE - 1) // CATALOG_PAGE_SIZE
    active = _find_class(pager, "active")
    if not 1 <= page <= pages or pager.attrs.get("data-total") != str(pages):
        raise ValueError("牛客目录页数与题目总数不符")
    if active is None or _text(active) != str(page):
        raise ValueError(f"牛客返回的目录页码与请求的第 {page} 页不符")
    rows = _catalog_rows(container)
    expected = min(CATALOG_PAGE_SIZE, total - (page - 1) * CATALOG_PAGE_SIZE)
    if len(rows) != expected:
        raise ValueError(f"牛客目录第 {page} 页应有 {expected} 道题，实际解析到 {len(rows)} 道")
    return rows, pages, total


def _catalog_rows(container):
    table = next((node for node in container.walk() if node.tag == "table"), None)
    rows = [] if table is None else [
        node for node in table.walk() if node.tag == "tr" and "data-problemid" in node.attrs
    ]
    if not rows:
        if _catalog_empty(container):
            return []
        raise ValueError("牛客目录未找到题目或明确的空结果")
    headers = {_text(node) for node in table.walk() if node.tag == "th"}
    if not {"题号", "标题", "难度"} <= headers:
        raise ValueError("牛客目录缺少题号、标题或难度列")

    items = {}
    for row in rows:
        pid = problem_id(row.attrs["data-problemid"])
        cells = [node for node in row.children if isinstance(node, Node) and node.tag == "td"]
        if len(cells) < 3 or _text(cells[0]).upper() != f"NC{pid}":
            raise ValueError("牛客目录行缺少有效题号或列")
        link = _find_class(cells[1], "title")
        if link is None or link.tag != "a" or not _text(link):
            raise ValueError(f"牛客目录 NC{pid} 缺少题名")
        if urljoin(ORIGIN, link.attrs.get("href") or "") != problem_url(pid):
            raise ValueError(f"牛客目录 NC{pid} 的题目链接不匹配")
        difficulty = _text(cells[2])
        native_tags = {}
        for node in cells[1].walk():
            if _has_class(node, "tag-label") and (name := _text(node)):
                ident = node.attrs.get("data-id") or ""
                native_tags.setdefault(name, {"id": ident, "name": name})
        items.setdefault(pid, {
            **_metadata(pid, _text(link)),
            "problem_rating": int(difficulty) if re.fullmatch(r"[0-9]+", difficulty) else None,
            "tags": list(native_tags),
            "nowcoder": {"native_tags": list(native_tags.values())},
        })
    return list(items.values())


def _equation(node, url):
    try:
        source = urlsplit(urljoin(url, node.attrs.get("src") or ""))
        if not (
            source.scheme == "https" and source.hostname in EQUATION_HOSTS
            and source.port is None and source.username is None and source.password is None
            and source.path == "/equation"
        ):
            return None
        formula = (node.attrs.get("alt") or "").strip()
        if not formula:
            # A literal plus is an operator, not a form-encoded space.
            query = source.query.replace("+", "%2B")
            values = parse_qs(query, errors="strict", max_num_fields=16).get("tex", [])
            if len(values) != 1:
                return None
            formula = values[0].strip()
    except ValueError:
        return None
    # Some older formulas end in a lone escape that would swallow the closing delimiter.
    if formula.endswith("\\") and not formula.endswith("\\\\"):
        formula = formula[:-1].rstrip()
    return r"\(" + formula + r"\)" if formula else None


def _markup(node, url, *, prose=False):
    if node.tag == "img":
        return _equation(node, url) or node
    if node.tag in {"pre", "code"} and not prose:
        return node
    children = []
    for child in node.children:
        if isinstance(child, Node):
            children.append(_markup(child, url, prose=prose))
        elif prose and node.tag == "pre":
            for index, line in enumerate(re.split(r"\r\n?|\n", child)):
                if index:
                    children.append(Node("br"))
                children.append(line)
        else:
            children.append(child)
    # Nowcoder wraps prose and inline equations in pre; KaTeX skips literal blocks.
    return Node("div" if prose and node.tag == "pre" else node.tag, node.attrs, children)


def _sample(group, url):
    marker = _find_class(group, "question-oi-hd")
    number = re.fullmatch(r"(?:示例|样例)\s*([1-9][0-9]*)", _text(marker)) if marker else None
    if not number:
        raise ValueError("牛客样例编号缺失或格式异常")
    index = int(number[1])
    sample = {"index": index}
    explanation = None
    for section in group.walk():
        if not _has_class(section, "question-oi-mod"):
            continue
        heading = next((node for node in section.walk() if node.tag in HEADING_TAGS), None)
        kind = SAMPLE_FIELDS.get(_text(heading)) if heading else None
        if not kind:
            continue
        body = _find_class(section, "question-oi-cont")
        pre = next((node for node in body.walk() if node.tag == "pre"), None) if body else None
        if pre is None or kind in sample:
            raise ValueError(f"牛客样例 {index} 的输入、输出或说明格式异常")
        if kind == "explanation":
            explanation = _markup(pre, url, prose=True)
            sample[kind] = explanation.text(blocks=True).strip()
        else:
            sample[kind] = pre.text().replace("\r\n", "\n").replace("\r", "\n")
    if not {"input", "output"} <= sample.keys():
        raise ValueError(f"牛客样例 {index} 的输入或输出不完整")
    return sample, explanation


def _has_io_descriptions(description, url):
    # Only count top-level descriptions, never headings or copy buffers inside examples.
    nodes = [node for node in description.children if isinstance(node, Node)]
    sections = {
        _text(heading).rstrip(":：").strip()
        for heading, body in zip(nodes, nodes[1:])
        if heading.tag in HEADING_TAGS and body.tag == "pre" and _text(_markup(body, url, prose=True))
    }
    return {"输入描述", "输出描述"} <= sections


def parse_problem_page(raw, pid):
    pid = problem_id(pid)
    root = _parse(raw)
    topic = _find_class(root, "terminal-topic")
    header = _find_class(topic, "question-intr") if topic else None
    description = _find_class(topic, "subject-describe") if topic else None
    statement = _find_class(description, "subject-question") if description else None
    title = _find_class(root, "question-title")
    if title is None:
        title = next((node for node in root.walk() if node.tag == "title"), None)
    if not all((header, description, statement, title)) or not _text(title):
        raise ValueError("牛客题面结构异常或题面不可访问")
    header_lines = [line.strip() for line in header.text().splitlines() if line.strip()]
    if not any(re.fullmatch(rf"题号\s*[:：]\s*NC{pid}", line, re.IGNORECASE) for line in header_lines):
        raise ValueError(f"牛客题面题号与 NC{pid} 不匹配")
    missing_description = not _text(statement) and not any(
        node.tag == "img" and node.attrs.get("src") for node in statement.walk()
    )

    limits = {"special_judge": any("special judge" in line.lower() for line in header_lines)}
    for field, label in (("time", "时间限制"), ("memory", "空间限制")):
        for line in header_lines:
            match = re.fullmatch(rf"{label}\s*[:：]\s*(.+)", line)
            if match:
                limits[field] = match[1]
                break
    metadata = {
        **_metadata(pid, _text(title)),
        "nowcoder": {"limits": limits, "description_missing": missing_description},
    }
    url = metadata["problem_url"]

    parts = [
        Node("div", {"class": field + "-limit"}, [label + "：" + limits[field]])
        for field, label in (("time", "时间限制"), ("memory", "空间限制"))
        if field in limits
    ]
    if limits["special_judge"]:
        parts.append(Node("div", children=["特殊评测（Special Judge）"]))
    parts.append(Node("h2", children=["题目描述"]))
    if missing_description:
        parts.append(Node("p", children=["原站未提供题目描述，以下为原站的输入输出说明和样例。"]))
    samples = []
    for node in description.children:
        if isinstance(node, Node) and _has_class(node, "question-oi"):
            sample, explanation = _sample(node, url)
            if sample["index"] != len(samples) + 1:
                raise ValueError("牛客样例编号不连续或重复")
            samples.append(sample)
            if explanation is not None:
                parts.extend([Node("h3", children=[f"样例 {sample['index']} 说明"]), explanation])
        elif isinstance(node, Node):
            parts.append(_markup(node, url, prose=node.tag == "pre"))
        else:
            parts.append(node)
    if missing_description and not (
        _has_io_descriptions(description, url)
        and any(sample["input"].strip() and sample["output"].strip() for sample in samples)
    ):
        raise ValueError("牛客题面正文为空，缺少完整的输入输出描述或有效样例")
    rendered = Node("div", children=parts)
    return metadata, {
        "statement_html": rendered.render(url),
        "statement_text": rendered.text(blocks=True).strip(),
        "statement_language": "zh-CN",
        "requested_language": "zh-CN",
        "samples": samples,
        "source_url": url,
        "sha256": hashlib.sha256(raw if isinstance(raw, bytes) else raw.encode()).hexdigest(),
    }
