"""Per-flow candidate lists: the only claims and screens a flow's brief may cite (checked by `teardown-kit check-brief`).

A flow is a named set of axis blocks; subject.yml names the flows. Web screens are the classified screens placed on the
flow's blocks; a frame belongs to the flow whose `videos` list (subject.yml) holds its source video; video claims follow
their source_url the same way. The output keeps each record whole, so the brief checker and a site both read it.
"""

from __future__ import annotations

from teardown_kit.contracts import Assignment, Block, Claim, Screen


def build(
    name: str,
    blocks: dict[str, Block],
    claims: list[Claim],
    assignments: list[Assignment],
    screens: list[Screen],
    frames: list[Screen] | None = None,
    videos: list[str] | None = None,
    origins: dict[str, str] | None = None,
) -> dict:
    """{flow, blocks, claims, video_claims, screens, frames}; `origins` maps a video url to vendor | third_party."""
    on: dict[str, str] = {
        a.claim_id: a.block_id for a in assignments if a.block_id in blocks
    }
    vids = set(videos or [])
    origins = origins or {}
    web = [
        s.model_dump()
        for s in screens
        if s.kind == "web_page" and s.block_id in blocks and not s.gap
    ]
    fr = [
        {**s.model_dump(), "origin": origins.get(s.source_video or "", "third_party")}
        for s in frames or []
        if s.kind == "video_frame" and s.source_video in vids and not s.gap
    ]
    return {
        "flow": name,
        "blocks": sorted(blocks),
        "claims": [{**c.model_dump(), "block": on[c.id]} for c in claims if c.id in on],
        "video_claims": [
            {**c.model_dump(), "origin": origins.get(c.source_url, "third_party")}
            for c in claims
            if c.source_url in vids
        ],
        "screens": web,
        "frames": fr,
    }
