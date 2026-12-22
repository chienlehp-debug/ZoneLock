from dataclasses import dataclass
import math
from typing import Dict, List, Optional, Set, Tuple, Union
from win32_api import Rect

MIN_PANE_PX = 80

LAYOUT_PRESETS: Dict[int, List[str]] = {
    1: ["Toàn vùng làm việc (100%)"],
    2: [
        "2 Cột đều (50 / 50)",
        "Chính - Phụ ngang (65 / 35)",
        "Chính - Phụ ngang (70 / 30)",
        "2 Hàng dọc (50 / 50)",
    ],
    3: [
        "1 Chính trái + 2 Phụ phải (55 / 45)",
        "3 Cột đều nhau (33 / 33 / 33)",
        "1 Chính trên + 2 Phụ dưới (55 / 45)",
    ],
    4: [
        "Lưới 2x2 đều nhau",
        "1 Chính trái + 3 Phụ phải (60 / 40)",
    ],
    5: [
        "1 Chính trái + 4 Phụ lưới 2x2 (45 / 55)",
        "2 Trên + 3 Dưới (50 / 50)",
        "1 Chính giữa + 4 Phụ hai bên (25 / 50 / 25)",
    ],
}


@dataclass
class LeafNode:
    slot_index: int


@dataclass
class SplitNode:
    orientation: str  # "H" (cột trái->phải) | "V" (hàng trên->dưới)
    weights: List[float]
    children: List["LayoutNode"]


LayoutNode = Union[LeafNode, SplitNode]


@dataclass
class DividerInfo:
    node: SplitNode
    child_index: int
    orientation: str
    bar_rect: Rect
    container_rect: Rect


@dataclass
class RestoreHint:
    sibling_group: Tuple[int, ...]
    orientation: str
    insert_before: bool
    self_weight: float = 0.5
    global_share: float = 0.5
    flat_sibling: bool = False
    fallback: Optional["RestoreHint"] = None


def _build_auto_grid_for_slots(slot_ids: List[int]) -> LayoutNode:
    """Tạo cây lưới cân đối tự động cho danh sách slot_ids bất kỳ (N >= 1)."""
    n = len(slot_ids)
    if n == 1:
        return LeafNode(slot_ids[0])
    if n == 2:
        return SplitNode("H", [0.5, 0.5], [LeafNode(slot_ids[0]), LeafNode(slot_ids[1])])
    if n == 3:
        return SplitNode(
            "H",
            [1 / 3, 1 / 3, 1 / 3],
            [LeafNode(slot_ids[0]), LeafNode(slot_ids[1]), LeafNode(slot_ids[2])],
        )
    if n == 4:
        return SplitNode(
            "V",
            [0.5, 0.5],
            [
                SplitNode("H", [0.5, 0.5], [LeafNode(slot_ids[0]), LeafNode(slot_ids[1])]),
                SplitNode("H", [0.5, 0.5], [LeafNode(slot_ids[2]), LeafNode(slot_ids[3])]),
            ],
        )

    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    base, rem = divmod(n, rows)

    row_nodes: List[LayoutNode] = []
    cursor = 0
    for r in range(rows):
        cnt = base + (1 if r < rem else 0)
        chunk = slot_ids[cursor : cursor + cnt]
        cursor += cnt
        if cnt == 1:
            row_nodes.append(LeafNode(chunk[0]))
        else:
            row_nodes.append(
                SplitNode("H", [1.0 / cnt] * cnt, [LeafNode(s) for s in chunk])
            )

    if len(row_nodes) == 1:
        return row_nodes[0]
    return SplitNode("V", [1.0 / len(row_nodes)] * len(row_nodes), row_nodes)


def get_presets_for_count(count: int) -> List[str]:
    if count <= 0:
        return []
    if count in LAYOUT_PRESETS:
        return LAYOUT_PRESETS[count]
    return [
        f"Lưới tự động cân đối ({count} ô)",
        f"1 Chính trái + {count - 1} Phụ phải (Lưới tự động)",
        f"1 Chính trên + {count - 1} Phụ dưới (50 / 50)",
        f"{count} Cột dọc đều nhau",
    ]


def build_preset_tree(count: int, preset_name: str = "") -> LayoutNode:
    """Xây dựng cây bố cục phân cấp tự động theo số lượng app bất kỳ (N >= 1)."""
    if count <= 0:
        raise ValueError("Số lượng cửa sổ phải lớn hơn hoặc bằng 1.")

    if count == 1:
        return LeafNode(0)

    if count == 2:
        if preset_name == "Chính - Phụ ngang (65 / 35)":
            return SplitNode("H", [0.65, 0.35], [LeafNode(0), LeafNode(1)])
        if preset_name == "Chính - Phụ ngang (70 / 30)":
            return SplitNode("H", [0.70, 0.30], [LeafNode(0), LeafNode(1)])
        if preset_name == "2 Hàng dọc (50 / 50)":
            return SplitNode("V", [0.50, 0.50], [LeafNode(0), LeafNode(1)])
        return SplitNode("H", [0.50, 0.50], [LeafNode(0), LeafNode(1)])

    if count == 3:
        if preset_name == "3 Cột đều nhau (33 / 33 / 33)":
            return SplitNode(
                "H", [1 / 3, 1 / 3, 1 / 3], [LeafNode(0), LeafNode(1), LeafNode(2)]
            )
        if preset_name == "1 Chính trên + 2 Phụ dưới (55 / 45)":
            return SplitNode(
                "V",
                [0.55, 0.45],
                [
                    LeafNode(0),
                    SplitNode("H", [0.50, 0.50], [LeafNode(1), LeafNode(2)]),
                ],
            )
        return SplitNode(
            "H",
            [0.55, 0.45],
            [
                LeafNode(0),
                SplitNode("V", [0.50, 0.50], [LeafNode(1), LeafNode(2)]),
            ],
        )

    if count == 4:
        if preset_name == "1 Chính trái + 3 Phụ phải (60 / 40)":
            return SplitNode(
                "H",
                [0.60, 0.40],
                [
                    LeafNode(0),
                    SplitNode(
                        "V",
                        [1 / 3, 1 / 3, 1 / 3],
                        [LeafNode(1), LeafNode(2), LeafNode(3)],
                    ),
                ],
            )
        return SplitNode(
            "V",
            [0.50, 0.50],
            [
                SplitNode("H", [0.50, 0.50], [LeafNode(0), LeafNode(1)]),
                SplitNode("H", [0.50, 0.50], [LeafNode(2), LeafNode(3)]),
            ],
        )

    if count == 5:
        if preset_name == "2 Trên + 3 Dưới (50 / 50)":
            return SplitNode(
                "V",
                [0.50, 0.50],
                [
                    SplitNode("H", [0.50, 0.50], [LeafNode(0), LeafNode(1)]),
                    SplitNode(
                        "H",
                        [1 / 3, 1 / 3, 1 / 3],
                        [LeafNode(2), LeafNode(3), LeafNode(4)],
                    ),
                ],
            )
        if preset_name == "1 Chính giữa + 4 Phụ hai bên (25 / 50 / 25)":
            return SplitNode(
                "H",
                [0.25, 0.50, 0.25],
                [
                    SplitNode("V", [0.50, 0.50], [LeafNode(1), LeafNode(2)]),
                    LeafNode(0),
                    SplitNode("V", [0.50, 0.50], [LeafNode(3), LeafNode(4)]),
                ],
            )
        return SplitNode(
            "H",
            [0.45, 0.55],
            [
                LeafNode(0),
                SplitNode(
                    "V",
                    [0.50, 0.50],
                    [
                        SplitNode("H", [0.50, 0.50], [LeafNode(1), LeafNode(2)]),
                        SplitNode("H", [0.50, 0.50], [LeafNode(3), LeafNode(4)]),
                    ],
                ),
            ],
        )

    # count >= 6: Chia tự động theo số lượng app
    if preset_name.startswith("1 Chính trái"):
        return SplitNode(
            "H",
            [0.45, 0.55],
            [LeafNode(0), _build_auto_grid_for_slots(list(range(1, count)))],
        )
    if preset_name.startswith("1 Chính trên"):
        return SplitNode(
            "V",
            [0.50, 0.50],
            [LeafNode(0), _build_auto_grid_for_slots(list(range(1, count)))],
        )
    if preset_name.endswith("Cột dọc đều nhau"):
        return SplitNode(
            "H", [1.0 / count] * count, [LeafNode(i) for i in range(count)]
        )
    return _build_auto_grid_for_slots(list(range(count)))


def _safe_ratios(weights: List[float], n: int) -> List[float]:
    if len(weights) == n and all(math.isfinite(w) and w > 0.0 for w in weights):
        total_w = sum(weights)
        if total_w > 0.0 and math.isfinite(total_w):
            return [w / total_w for w in weights]
    return [1.0 / n] * n


def _compute_node_min_size(
    node: LayoutNode,
    min_sizes: Dict[int, Tuple[int, int]],
    gap: int,
) -> Tuple[int, int]:
    """Tính kích thước tối thiểu tổng hợp (min_w, min_h) của 1 nhánh cây bố cục."""
    if isinstance(node, LeafNode):
        mw, mh = min_sizes.get(node.slot_index, (0, 0))
        return (max(0, mw), max(0, mh))
    if not node.children:
        return (0, 0)
    child_mins = [_compute_node_min_size(c, min_sizes, gap) for c in node.children]
    total_gap = gap * (len(node.children) - 1)
    if node.orientation == "H":
        return (
            sum(w for w, _ in child_mins) + total_gap,
            max(h for _, h in child_mins),
        )
    return (
        max(w for w, _ in child_mins),
        sum(h for _, h in child_mins) + total_gap,
    )


def _allocate_spans_with_mins(
    usable: int,
    ratios: List[float],
    mins: List[int],
) -> List[int]:
    """Phân bổ pixel theo tỉ lệ ratios nhưng ưu tiên nhường chỗ cho các ô chạm kích thước tối thiểu."""
    n = len(ratios)
    if n <= 0:
        return []
    safe_mins = [max(1, m) for m in mins]
    total_min = sum(safe_mins)
    if usable <= n:
        return [1] * n
    if total_min > usable:
        # Không đủ chỗ vật lý cho tất cả min_size -> giữ tỷ lệ dựa trên min_size để hạn chế tràn tối đa
        span_ratios = [m / total_min for m in safe_mins]
        alloc = [max(1, round(usable * r)) for r in span_ratios]
        alloc[-1] = max(1, usable - sum(alloc[:-1]))
        return alloc

    fixed: List[Optional[int]] = [None] * n
    free_indices = list(range(n))
    rem_usable = usable

    while free_indices:
        rem_ratio_sum = sum(ratios[i] for i in free_indices)
        desired: Dict[int, float] = {}
        for i in free_indices:
            share = (ratios[i] / rem_ratio_sum) if rem_ratio_sum > 0 else (1.0 / len(free_indices))
            desired[i] = rem_usable * share
        violated = [i for i in free_indices if desired[i] < safe_mins[i]]
        if not violated:
            raw_vals = {i: round(desired[i]) for i in free_indices}
            for i in free_indices:
                if raw_vals[i] < safe_mins[i]:
                    raw_vals[i] = safe_mins[i]
            diff = rem_usable - sum(raw_vals.values())
            if diff != 0:
                adjustable = sorted(
                    free_indices,
                    key=lambda idx: raw_vals[idx] - safe_mins[idx],
                    reverse=True,
                )
                step = 1 if diff > 0 else -1
                left_diff = abs(diff)
                while left_diff > 0:
                    progressed = False
                    for idx in adjustable:
                        if step < 0 and raw_vals[idx] <= safe_mins[idx]:
                            continue
                        raw_vals[idx] += step
                        left_diff -= 1
                        progressed = True
                        if left_diff == 0:
                            break
                    if not progressed:
                        break
            for i in free_indices:
                fixed[i] = raw_vals[i]
            break
        for i in violated:
            fixed[i] = safe_mins[i]
            rem_usable -= safe_mins[i]
        free_indices = [i for i in free_indices if fixed[i] is None]

    return [v if v is not None else 1 for v in fixed]


def _split_rects_for_node(
    node: SplitNode,
    area: Rect,
    gap: int,
    min_sizes: Optional[Dict[int, Tuple[int, int]]] = None,
) -> List[Rect]:
    n = len(node.children)
    if n <= 0:
        return []
    ratios = _safe_ratios(node.weights, n)
    total_gap = gap * (n - 1)
    rects: List[Rect] = []

    if node.orientation == "H":
        usable_w = max(n, area.width - total_gap)
        req_mins = (
            [_compute_node_min_size(c, min_sizes, gap)[0] for c in node.children]
            if min_sizes
            else []
        )
        if req_mins and any(
            usable_w * r < m for r, m in zip(ratios, req_mins, strict=True)
        ):
            widths = _allocate_spans_with_mins(usable_w, ratios, req_mins)
            cur_x = area.left
            for i, w in enumerate(widths):
                if i == n - 1:
                    right = max(cur_x + 1, area.right)
                else:
                    remaining_slots = n - 1 - i
                    max_right = max(cur_x + 1, area.right - remaining_slots * (1 + gap))
                    right = min(max_right, max(cur_x + 1, cur_x + w))
                rects.append(Rect(cur_x, area.top, right, area.bottom))
                cur_x = right + gap
            return rects

        cur_x = area.left
        for i, r in enumerate(ratios):
            if i == n - 1:
                right = max(cur_x + 1, area.right)
            else:
                remaining_slots = n - 1 - i
                max_right = max(cur_x + 1, area.right - remaining_slots * (1 + gap))
                right = min(max_right, max(cur_x + 1, cur_x + round(usable_w * r)))
            rects.append(Rect(cur_x, area.top, right, area.bottom))
            cur_x = right + gap
    else:
        usable_h = max(n, area.height - total_gap)
        req_mins = (
            [_compute_node_min_size(c, min_sizes, gap)[1] for c in node.children]
            if min_sizes
            else []
        )
        if req_mins and any(
            usable_h * r < m for r, m in zip(ratios, req_mins, strict=True)
        ):
            heights = _allocate_spans_with_mins(usable_h, ratios, req_mins)
            cur_y = area.top
            for i, h in enumerate(heights):
                if i == n - 1:
                    bottom = max(cur_y + 1, area.bottom)
                else:
                    remaining_slots = n - 1 - i
                    max_bottom = max(cur_y + 1, area.bottom - remaining_slots * (1 + gap))
                    bottom = min(max_bottom, max(cur_y + 1, cur_y + h))
                rects.append(Rect(area.left, cur_y, area.right, bottom))
                cur_y = bottom + gap
            return rects

        cur_y = area.top
        for i, r in enumerate(ratios):
            if i == n - 1:
                bottom = max(cur_y + 1, area.bottom)
            else:
                remaining_slots = n - 1 - i
                max_bottom = max(cur_y + 1, area.bottom - remaining_slots * (1 + gap))
                bottom = min(max_bottom, max(cur_y + 1, cur_y + round(usable_h * r)))
            rects.append(Rect(area.left, cur_y, area.right, bottom))
            cur_y = bottom + gap

    return rects


def compute_tree_layout(
    tree: LayoutNode,
    area: Rect,
    gap: int = 0,
    min_sizes: Optional[Dict[int, Tuple[int, int]]] = None,
) -> Tuple[Dict[int, Rect], List[DividerInfo]]:
    """Tính tọa độ từng ô (theo slot_index) và danh sách vách ngăn có thể kéo."""
    rects: Dict[int, Rect] = {}
    dividers: List[DividerInfo] = []

    def _walk(node: LayoutNode, cur_area: Rect) -> None:
        if isinstance(node, LeafNode):
            rects[node.slot_index] = cur_area
            return

        child_rects = _split_rects_for_node(node, cur_area, gap, min_sizes=min_sizes)
        half_bar = max(6, gap // 2)
        for i in range(len(node.children) - 1):
            c_cur = child_rects[i]
            c_nxt = child_rects[i + 1]
            if node.orientation == "H":
                mid = (c_cur.right + c_nxt.left) // 2
                bar = Rect(mid - half_bar, cur_area.top, mid + half_bar, cur_area.bottom)
            else:
                mid = (c_cur.bottom + c_nxt.top) // 2
                bar = Rect(cur_area.left, mid - half_bar, cur_area.right, mid + half_bar)
            dividers.append(
                DividerInfo(
                    node=node,
                    child_index=i,
                    orientation=node.orientation,
                    bar_rect=bar,
                    container_rect=cur_area,
                )
            )

        for child, child_rect in zip(node.children, child_rects, strict=True):
            _walk(child, child_rect)

    _walk(tree, area)
    return rects, dividers


def apply_divider_drag(divider: DividerInfo, pos: int, gap: int = 0) -> None:
    """Cập nhật tỷ lệ 2 ô kề nhau khi kéo thanh vách ngăn tại tọa độ màn hình pos."""
    node = divider.node
    i = divider.child_index
    n = len(node.children)
    if i < 0 or i + 1 >= n:
        return

    node.weights = _safe_ratios(node.weights, n)
    area = divider.container_rect
    child_rects = _split_rects_for_node(node, area, gap)
    pair_start = child_rects[i].left if node.orientation == "H" else child_rects[i].top
    pair_end = (
        child_rects[i + 1].right
        if node.orientation == "H"
        else child_rects[i + 1].bottom
    )
    pair_usable = max(40, (pair_end - pair_start) - gap)
    pair_weight_sum = node.weights[i] + node.weights[i + 1]

    min_px = min(MIN_PANE_PX, pair_usable // 3)
    desired_first_px = pos - pair_start - (gap // 2)
    clamped_first_px = max(min_px, min(pair_usable - min_px, desired_first_px))

    w_first = pair_weight_sum * (clamped_first_px / pair_usable)
    w_second = max(1e-4, pair_weight_sum - w_first)
    node.weights[i] = w_first
    node.weights[i + 1] = w_second


def build_preset_tree_for_slots(
    slot_ids: List[int], preset_name: str = ""
) -> LayoutNode:
    """Xây dựng cây bố cục cho danh sách slot_index tùy ý (phục vụ chia đa màn hình)."""
    if not slot_ids:
        raise ValueError("Danh sách slot_ids không được rỗng.")
    if not preset_name:
        presets = get_presets_for_count(len(slot_ids))
        preset_name = presets[0] if presets else ""
    base = build_preset_tree(len(slot_ids), preset_name)

    def _remap(node: LayoutNode) -> LayoutNode:
        if isinstance(node, LeafNode):
            return LeafNode(slot_ids[node.slot_index])
        return SplitNode(
            orientation=node.orientation,
            weights=list(node.weights),
            children=[_remap(c) for c in node.children],
        )

    return _remap(base)


def collect_tree_slots(node: Optional[LayoutNode]) -> List[int]:
    """Trả về danh sách slot_index theo thứ tự duyệt cây."""
    if node is None:
        return []
    if isinstance(node, LeafNode):
        return [node.slot_index]
    out: List[int] = []
    for c in node.children:
        out.extend(collect_tree_slots(c))
    return out


def swap_slots_in_tree(node: LayoutNode, slot_a: int, slot_b: int) -> LayoutNode:
    """Đổi chỗ 2 ô slot_a và slot_b trong cây, giữ nguyên toàn bộ cấu trúc và tỉ lệ."""
    if isinstance(node, LeafNode):
        if node.slot_index == slot_a:
            return LeafNode(slot_b)
        if node.slot_index == slot_b:
            return LeafNode(slot_a)
        return node
    return SplitNode(
        orientation=node.orientation,
        weights=list(node.weights),
        children=[swap_slots_in_tree(c, slot_a, slot_b) for c in node.children],
    )


def remove_slot_from_tree(
    node: Optional[LayoutNode], slot_index: int
) -> Optional[LayoutNode]:
    """Xóa 1 ô khỏi cây và tự thu gọn để các ô còn lại lấp đầy 100%."""
    if node is None:
        return None
    if isinstance(node, LeafNode):
        return None if node.slot_index == slot_index else node

    new_children: List[LayoutNode] = []
    new_weights: List[float] = []
    for child, w in zip(node.children, _safe_ratios(node.weights, len(node.children)), strict=True):
        updated = remove_slot_from_tree(child, slot_index)
        if updated is not None:
            new_children.append(updated)
            new_weights.append(w)

    if not new_children:
        return None
    if len(new_children) == 1:
        return new_children[0]
    total_w = sum(new_weights)
    norm_w = (
        [w / total_w for w in new_weights]
        if total_w > 0
        else [1.0 / len(new_children)] * len(new_children)
    )
    return SplitNode(
        orientation=node.orientation,
        weights=norm_w,
        children=new_children,
    )


def get_restore_hint(
    node: Optional[LayoutNode], slot_index: int
) -> Optional[RestoreHint]:
    """Ghi nhớ chuỗi vị trí tương đối theo cây phân cấp trước khi ẩn/thu nhỏ để khôi phục đúng bố cục."""
    if node is None or isinstance(node, LeafNode):
        return None

    total_w = sum(node.weights)
    weights = (
        [w / total_w for w in node.weights]
        if total_w > 0
        else [1.0 / len(node.children)] * len(node.children)
    )

    for i, child in enumerate(node.children):
        child_slots = collect_tree_slots(child)
        if slot_index not in child_slots:
            continue

        adj_idx = i + 1 if i + 1 < len(node.children) else i - 1
        level_hint: Optional[RestoreHint] = None
        if adj_idx >= 0:
            adj_slots = collect_tree_slots(node.children[adj_idx])
            if adj_slots:
                pair_sum = weights[i] + weights[adj_idx]
                ratio = (weights[i] / pair_sum) if pair_sum > 0 else 0.5
                level_hint = RestoreHint(
                    sibling_group=tuple(adj_slots),
                    orientation=node.orientation,
                    insert_before=(i < adj_idx),
                    self_weight=max(0.15, min(0.85, ratio)),
                    global_share=max(0.10, min(0.80, weights[i])),
                    flat_sibling=(len(node.children) >= 3),
                )

        if isinstance(child, LeafNode) and child.slot_index == slot_index:
            return level_hint

        deeper = get_restore_hint(child, slot_index)
        if deeper is None:
            return level_hint
        if level_hint is not None:
            tail = deeper
            while tail.fallback is not None:
                tail = tail.fallback
            tail.fallback = level_hint
        return deeper

    return None


def _wrap_node_with_hint(
    target_node: LayoutNode, slot_index: int, hint: RestoreHint
) -> LayoutNode:
    w_self = max(0.15, min(0.85, hint.self_weight))
    w_sib = max(0.15, 1.0 - w_self)
    children: List[LayoutNode] = (
        [LeafNode(slot_index), target_node]
        if hint.insert_before
        else [target_node, LeafNode(slot_index)]
    )
    weights = [w_self, w_sib] if hint.insert_before else [w_sib, w_self]
    return SplitNode(hint.orientation, weights, children)


def _insert_adjacent_to_group(
    node: LayoutNode,
    slot_index: int,
    hint: RestoreHint,
    target_set: Set[int],
) -> Tuple[LayoutNode, bool]:
    if isinstance(node, LeafNode):
        if node.slot_index in target_set:
            return _wrap_node_with_hint(node, slot_index, hint), True
        return node, False

    matching_indices = [
        i
        for i, c in enumerate(node.children)
        if target_set & set(collect_tree_slots(c))
    ]
    if not matching_indices:
        return node, False

    # Nếu các slot của sibling_group nằm rải rác trên nhiều nhánh con của node -> node chính là LCA
    if len(matching_indices) > 1:
        return _wrap_node_with_hint(node, slot_index, hint), True

    idx = matching_indices[0]
    chosen_child = node.children[idx]
    chosen_slots = set(collect_tree_slots(chosen_child))

    # Nếu trước khi ẩn đây là nút con phẳng trong dãy >= 3 anh em cùng hướng -> chèn lại đúng vào dãy
    if (
        hint.flat_sibling
        and node.orientation == hint.orientation
        and target_set <= chosen_slots
    ):
        # Kiểm tra nếu tất cả slot trong chosen_child đều thuộc target_set (hoặc chosen_child là Leaf)
        if chosen_slots == target_set or isinstance(chosen_child, LeafNode):
            total_w = sum(node.weights)
            norm = (
                [w / total_w for w in node.weights]
                if total_w > 0
                else [1.0 / len(node.children)] * len(node.children)
            )
            w_self = max(0.10, min(0.80, hint.global_share))
            rem_scale = max(1e-4, 1.0 - w_self)
            new_children = list(node.children)
            new_weights = [w * rem_scale for w in norm]
            ins_pos = idx if hint.insert_before else idx + 1
            new_children.insert(ins_pos, LeafNode(slot_index))
            new_weights.insert(ins_pos, w_self)
            return SplitNode(node.orientation, new_weights, new_children), True

    updated_child, ok = _insert_adjacent_to_group(
        chosen_child, slot_index, hint, target_set
    )
    if not ok:
        return node, False
    new_children = list(node.children)
    new_children[idx] = updated_child
    return SplitNode(node.orientation, list(node.weights), new_children), True


def merge_layout_trees(trees: List[LayoutNode], orientation: str = "H") -> LayoutNode:
    """Ghép nhiều cây bố cục thành một cây duy nhất (phục vụ dồn đa màn hình khi thiếu màn hình phụ)."""
    if not trees:
        raise ValueError("Danh sách cây không được rỗng.")
    if len(trees) == 1:
        return trees[0]
    counts = [max(1, len(collect_tree_slots(t))) for t in trees]
    total = float(sum(counts))
    weights = [c / total for c in counts]
    return SplitNode(orientation, weights, list(trees))


def _replace_leaf_with_split(
    node: LayoutNode, target_slot: int, new_slot: int, orientation: str
) -> LayoutNode:
    if isinstance(node, LeafNode):
        if node.slot_index == target_slot:
            return SplitNode(
                orientation,
                [0.5, 0.5],
                [LeafNode(target_slot), LeafNode(new_slot)],
            )
        return node
    return SplitNode(
        node.orientation,
        list(node.weights),
        [_replace_leaf_with_split(c, target_slot, new_slot, orientation) for c in node.children],
    )


def insert_slot_preserving_layout(
    node: Optional[LayoutNode],
    slot_index: int,
    area: Rect,
    gap: int = 0,
    restore_hint: Optional[RestoreHint] = None,
) -> LayoutNode:
    """
    Thêm 1 ô mới vào cây nhưng GIỮ NGUYÊN cấu trúc & tỉ lệ vách ngăn hiện có.
    - Nếu có restore_hint (app thu nhỏ/ẩn vừa mở lại): tìm nhóm anh em còn sống theo chuỗi fallback để khôi phục đúng vị trí & tỉ lệ cũ.
    - Nếu là app mở mới sau: chia đôi ô có diện tích lớn nhất theo tỉ lệ khung hình tối ưu (ngang/dọc).
    """
    if node is None:
        return LeafNode(slot_index)

    existing = collect_tree_slots(node)
    if slot_index in existing:
        return node

    existing_set = set(existing)
    cur_hint = restore_hint
    while cur_hint is not None:
        target_set = {s for s in cur_hint.sibling_group if s in existing_set}
        if target_set:
            restored, ok = _insert_adjacent_to_group(
                node, slot_index, cur_hint, target_set
            )
            if ok:
                return restored
        cur_hint = cur_hint.fallback

    rects_map, _ = compute_tree_layout(node, area, gap=gap)
    if not rects_map:
        return build_preset_tree_for_slots(existing + [slot_index])

    min_split_span = MIN_PANE_PX * 2 + gap
    best_slot = max(
        rects_map.keys(),
        key=lambda sid: (
            max(rects_map[sid].width, rects_map[sid].height) >= min_split_span,
            rects_map[sid].width * rects_map[sid].height,
            sid,
        ),
    )
    target_rect = rects_map[best_slot]
    can_h = target_rect.width >= min_split_span
    can_v = target_rect.height >= min_split_span
    if can_h and can_v:
        orient = "H" if target_rect.width >= int(target_rect.height * 1.15) else "V"
    elif can_h:
        orient = "H"
    elif can_v:
        orient = "V"
    else:
        orient = "H" if target_rect.width >= target_rect.height else "V"

    return _replace_leaf_with_split(node, best_slot, slot_index, orient)


def apply_window_resize_to_tree(
    tree: LayoutNode,
    area: Rect,
    slot_index: int,
    old_rect: Rect,
    new_rect: Rect,
    gap: int = 0,
) -> bool:
    """
    Phát hiện cạnh cửa sổ mà người dùng vừa kéo giãn trực tiếp (trái/phải/trên/dưới)
    và cập nhật tỷ lệ vách ngăn tương ứng để các cửa sổ lân cận tự co kéo theo.
    """
    path: List[Tuple[SplitNode, int, Rect]] = []

    def _find_path(node: LayoutNode, cur_area: Rect) -> bool:
        if isinstance(node, LeafNode):
            return node.slot_index == slot_index
        child_rects = _split_rects_for_node(node, cur_area, gap)
        for i, (child, cr) in enumerate(zip(node.children, child_rects, strict=True)):
            if _find_path(child, cr):
                path.append((node, i, cur_area))
                return True
        return False

    if not _find_path(tree, area):
        return False

    edge_thresh = 6
    anchor_tol = 16
    dl = new_rect.left - old_rect.left
    dr = new_rect.right - old_rect.right
    dt = new_rect.top - old_rect.top
    db = new_rect.bottom - old_rect.bottom

    changed = False

    def _adjust_axis(orientation: str, edge: str, target_pos: int) -> bool:
        for node, idx, cont_rect in path:
            if node.orientation != orientation:
                continue
            if edge == "START" and idx > 0:
                div = DividerInfo(
                    node=node,
                    child_index=idx - 1,
                    orientation=orientation,
                    bar_rect=cont_rect,
                    container_rect=cont_rect,
                )
                apply_divider_drag(div, target_pos, gap=gap)
                return True
            if edge == "END" and idx + 1 < len(node.children):
                div = DividerInfo(
                    node=node,
                    child_index=idx,
                    orientation=orientation,
                    bar_rect=cont_rect,
                    container_rect=cont_rect,
                )
                apply_divider_drag(div, target_pos, gap=gap)
                return True
        return False

    half_gap = round(gap / 2.0)

    # Kiểm tra cạnh trái/phải (trục H)
    if abs(dr) > edge_thresh and abs(dl) <= anchor_tol:
        if _adjust_axis("H", "END", new_rect.right + half_gap):
            changed = True
    elif abs(dl) > edge_thresh and abs(dr) <= anchor_tol:
        if _adjust_axis("H", "START", new_rect.left - half_gap):
            changed = True

    # Kiểm tra cạnh trên/dưới (trục V)
    if abs(db) > edge_thresh and abs(dt) <= anchor_tol:
        if _adjust_axis("V", "END", new_rect.bottom + half_gap):
            changed = True
    elif abs(dt) > edge_thresh and abs(db) <= anchor_tol:
        if _adjust_axis("V", "START", new_rect.top - half_gap):
            changed = True

    return changed


def parse_split_pattern(pattern_str: str, expected_count: int) -> Optional[List[int]]:
    """
    Phân tích chuỗi chia theo nhóm (VD: '1+2', '2+2', '1+2+1').
    Trả về danh sách số nguyên dương nếu tổng đúng bằng expected_count, ngược lại trả về None.
    """
    if expected_count <= 0:
        return None
    cleaned = pattern_str.strip().replace(",", "+").replace(" ", "+")
    parts = [p for p in cleaned.split("+") if p]
    if not parts:
        return None
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    if any(n <= 0 for n in nums) or sum(nums) != expected_count:
        return None
    return nums


def suggest_patterns_for_count(count: int) -> List[str]:
    """Gợi ý các mẫu chia nhóm (1+2, 2+2...) phù hợp cho số lượng ô trên 1 màn hình."""
    if count <= 0:
        return []
    if count == 1:
        return ["1"]
    if count == 2:
        return ["1+1", "2"]
    if count == 3:
        return ["1+2", "2+1", "1+1+1"]
    if count == 4:
        return ["2+2", "1+3", "3+1", "1+2+1", "1+1+1+1"]
    if count == 5:
        return ["1+4", "2+3", "3+2", "1+2+2", "2+2+1"]
    if count == 6:
        return ["3+3", "2+2+2", "1+2+3", "2+4", "1+5"]

    cols = math.ceil(math.sqrt(count))
    rows = math.ceil(count / cols)
    base, rem = divmod(count, rows)
    balanced = "+".join(str(base + (1 if r < rem else 0)) for r in range(rows))
    candidates = [
        balanced,
        f"1+{count - 1}",
        f"2+{count - 2}",
        f"{count // 2}+{count - count // 2}",
    ]
    out: List[str] = []
    for c in candidates:
        if c not in out:
            out.append(c)
    return out


def build_pattern_tree(
    slot_ids: List[int], groups: List[int], major_orientation: str = "V"
) -> LayoutNode:
    """
    Xây dựng cây bố cục theo Hàng ('V') hoặc theo Cột ('H') với số lượng từng nhóm.
    - major_orientation == 'V': Chia theo Hàng (VD: 1+2 => 1 ô hàng trên, 2 ô hàng dưới).
    - major_orientation == 'H': Chia theo Cột (VD: 1+2 => 1 ô cột trái, 2 ô cột phải).
    """
    if not slot_ids:
        raise ValueError("Danh sách slot_ids không được rỗng.")
    if sum(groups) != len(slot_ids):
        raise ValueError("Tổng số ô trong mẫu phải bằng số lượng slot_ids.")

    minor_orientation = "H" if major_orientation == "V" else "V"
    children: List[LayoutNode] = []
    cursor = 0
    for g_cnt in groups:
        chunk = slot_ids[cursor : cursor + g_cnt]
        cursor += g_cnt
        if len(chunk) == 1:
            children.append(LeafNode(chunk[0]))
        else:
            children.append(
                SplitNode(
                    minor_orientation,
                    [1.0 / len(chunk)] * len(chunk),
                    [LeafNode(s) for s in chunk],
                )
            )

    if len(children) == 1:
        return children[0]
    return SplitNode(
        major_orientation, [1.0 / len(children)] * len(children), children
    )
