"""Associate standalone source IDs with the requirement text that follows them."""
import re


SOURCE_ID = re.compile(r"^(?:[-*]\s*)?(?:\*\*)?([A-ZА-Я]{1,8}[-–]\d+)\.?\*\*?$", re.I)


def _same_source_unit(left, right):
    left_location = str(left.get("location", ""))
    right_location = str(right.get("location", ""))
    left_page = re.match(r"стр\.\s*(\d+)", left_location)
    right_page = re.match(r"стр\.\s*(\d+)", right_location)
    if left_page and right_page:
        return left_page.group(1) == right_page.group(1)
    return True


def attach_standalone_source_ids(blocks):
    """Return text blocks plus {text_block_id: original_id} for adjacent IDs."""
    attached = {}
    skipped = set()
    for index, block in enumerate(blocks[:-1]):
        match = SOURCE_ID.fullmatch(str(block.get("text", "")).strip())
        if not match:
            continue
        following = blocks[index + 1]
        next_text = str(following.get("text", "")).strip()
        if (not next_text or next_text.startswith(("#", "---", "```"))
                or SOURCE_ID.fullmatch(next_text) or not _same_source_unit(block, following)):
            continue
        attached[following["id"]] = match.group(1)
        skipped.add(block["id"])
    return [block for block in blocks if block.get("id") not in skipped], attached
