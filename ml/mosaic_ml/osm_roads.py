"""Delhi OpenStreetMap (.osm.pbf) highway & walkway audit and speed defaults."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import osmium

HIGHWAY_FREE_FLOW_KMH: dict[str, float] = {
    "motorway": 60.0,
    "trunk": 45.0,
    "primary": 35.0,
    "secondary": 30.0,
    "tertiary": 25.0,
    "unclassified": 20.0,
    "residential": 18.0,
    "service": 15.0,
}


@dataclass(frozen=True, slots=True)
class OsmSummary:
    """Measured counts and bounding box from a Delhi .osm.pbf extract."""

    bounds: tuple[float, float, float, float]  # min_lon, min_lat, max_lon, max_lat
    nodes: int
    ways: int
    highways: int
    walkways: int
    highway_classes: dict[str, int]


def audit_osm_pbf(pbf_path: str | Path) -> OsmSummary:
    """Inspect bounding box, road classes, and walkway coverage in an .osm.pbf file."""
    path = Path(pbf_path)
    if not path.exists():
        raise FileNotFoundError(f"OSM PBF not found: {path}")

    reader = osmium.io.Reader(str(path))
    box = reader.header().box()
    reader.close()

    class _Counter(osmium.SimpleHandler):
        def __init__(self) -> None:
            super().__init__()
            self.nodes = 0
            self.ways = 0
            self.highways = 0
            self.walkways = 0
            self.classes: Counter[str] = Counter()

        def node(self, _n: Any) -> None:
            self.nodes += 1

        def way(self, w: Any) -> None:
            self.ways += 1
            hw = w.tags.get("highway")
            if hw:
                self.highways += 1
                self.classes[str(hw)] += 1
                if hw in {"footway", "pedestrian", "path", "steps"}:
                    self.walkways += 1

    handler = _Counter()
    handler.apply_file(str(path), locations=False)
    return OsmSummary(
        bounds=(
            round(box.bottom_left.lon, 5),
            round(box.bottom_left.lat, 5),
            round(box.top_right.lon, 5),
            round(box.top_right.lat, 5),
        ),
        nodes=handler.nodes,
        ways=handler.ways,
        highways=handler.highways,
        walkways=handler.walkways,
        highway_classes=dict(handler.classes.most_common(15)),
    )

