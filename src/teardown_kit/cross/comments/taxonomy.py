"""The topics, read from the table in taxonomy.md."""

import re

GROUP_ORDER = ("Learning", "Teaching work", "Product", "Money and trust", "General")


def topics(here):
    return {
        m[1]: {"group": m[2].strip(), "name": m[3].strip(), "def": m[4].strip()}
        for m in re.finditer(
            r"^\| `(\w+)` \| ([^|]+) \| ([^|]+) \| ([^|]+) \|$",
            (here / "taxonomy.md").read_text(),
            re.MULTILINE,
        )
    }
