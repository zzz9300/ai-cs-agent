import re

CHUNK_MAX_CHARS = 700


def chunk_markdown(text: str, doc_name: str) -> list[dict]:
    """按 markdown 二级标题切块，块内保留文档标题与版本信息作为上下文前缀。"""
    title_match = re.search(r"^#\s+(.+)$", text, re.MULTILINE)
    doc_title = title_match.group(1).strip() if title_match else doc_name

    meta = _extract_meta(text)
    sections = re.split(r"(?m)^##\s+", text)
    chunks: list[dict] = []
    for raw in sections:
        raw = raw.strip()
        if not raw or raw.startswith("#"):
            continue
        lines = raw.split("\n")
        section_title = lines[0].strip()
        body = "\n".join(lines[1:]).strip()
        if not body:
            continue
        content = f"【{doc_title} · {section_title}】{meta}\n{body}"
        for part in _split_long(content):
            chunks.append(
                {"doc": doc_name, "doc_title": doc_title, "section": section_title, "text": part}
            )
    return chunks


def _extract_meta(text: str) -> str:
    """抽取文档头的生效日期与版本号，拼进每个块，避免答复引用过期政策。"""
    head = text.split("##")[0]
    found = re.findall(r"((?:生效日期|文档版本|密级)[：:]\s*[^\s　|，,]+)", head)
    return f"（{'，'.join(found)}）" if found else ""


def _split_long(content: str) -> list[str]:
    if len(content) <= CHUNK_MAX_CHARS:
        return [content]
    parts, buf = [], ""
    for line in content.split("\n"):
        if len(buf) + len(line) + 1 > CHUNK_MAX_CHARS and buf:
            parts.append(buf)
            buf = line
        else:
            buf = f"{buf}\n{line}" if buf else line
    if buf:
        parts.append(buf)
    return parts
