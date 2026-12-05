"""Tag strings of the form "group:value" over the closed vocabulary."""

from dish_common.vocabulary import GROUP_ENUMS, TagGroup


def tag(group: str, value: str) -> str:
    return f"{group}:{value}"


def parse_tag(raw: str) -> str:
    group, sep, value = raw.partition(":")
    if not sep or not group or not value:
        raise ValueError(f"bad tag format: {raw!r}")
    try:
        tag_group = TagGroup(group)
    except ValueError:
        raise ValueError(f"unknown tag group: {group!r}") from None
    if value not in {m.value for m in GROUP_ENUMS[tag_group]}:
        raise ValueError(f"unknown value {value!r} for group {group!r}")
    return tag(group, value)
