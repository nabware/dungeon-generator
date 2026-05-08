from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple


GRID_SIZE = 32
TILE_COUNT = GRID_SIZE * GRID_SIZE


@dataclass(frozen=True)
class TileNode:
    node_id: int
    x: int
    y: int
    bottom_tile: int
    top_tile: int
    neighbors: Tuple[int, ...]


@dataclass(frozen=True)
class TileGraph:
    width: int
    height: int
    nodes: Tuple[TileNode, ...]

    @property
    def by_id(self) -> Dict[int, TileNode]:
        return {node.node_id: node for node in self.nodes}


@dataclass(frozen=True)
class RoomNode:
    room_id: int
    tile_node_ids: Tuple[int, ...]


@dataclass(frozen=True)
class RoomGraph:
    rooms: Tuple[RoomNode, ...]
    room_edges: Dict[int, Tuple[int, ...]]


@dataclass(frozen=True)
class ParsedLevel:
    set_id: str
    level_number: int
    level_index: int
    dat_path: str
    title: str
    time_limit: int
    chips_required: int
    bottom_layer: Tuple[int, ...]
    top_layer: Tuple[int, ...]
    metadata: Dict[str, str] = field(default_factory=dict)

    def tile_at(self, x: int, y: int) -> Tuple[int, int]:
        idx = y * GRID_SIZE + x
        return self.bottom_layer[idx], self.top_layer[idx]

