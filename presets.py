from dataclasses import dataclass
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
import tempfile
import threading
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import layout_engine
import win32_api

_LOG_LOCK = threading.Lock()
_LOGGER: Optional[logging.Logger] = None


@dataclass
class PresetSlotRule:
    slot_index: int
    process_name: str
    exe_path: str
    title_hint: str
    read_only: bool = False
    monitor_device: str = ""


@dataclass
class WorkspacePreset:
    name: str
    monitor_device: str
    gap: int
    tree: layout_engine.LayoutNode
    slots: List[PresetSlotRule]
    monitor_trees: Optional[Dict[str, layout_engine.LayoutNode]] = None
    free_move_processes: Optional[List[str]] = None


def normalize_process_name(name: str) -> str:
    """Chuẩn hóa tên tiến trình (.exe) về chữ thường; trả về chuỗi rỗng nếu không hợp lệ."""
    cleaned = (name or "").strip().lower()
    if not cleaned or cleaned == "unknown":
        return ""
    return cleaned


def sanitize_free_move_processes(raw: Any) -> List[str]:
    """Lọc, chuẩn hóa và sắp xếp danh sách tên phần mềm được phép di chuyển tự do."""
    if not isinstance(raw, (list, tuple, set)):
        return []
    seen: Set[str] = set()
    for item in raw:
        norm = normalize_process_name(str(item))
        if norm:
            seen.add(norm)
    return sorted(seen)


def get_app_data_dir() -> str:
    appdata = os.environ.get("APPDATA")
    base_dir = (
        os.path.join(appdata, "ZoneLock")
        if appdata
        else os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
    )
    os.makedirs(base_dir, exist_ok=True)
    return base_dir


def _get_logger() -> Optional[logging.Logger]:
    global _LOGGER
    if _LOGGER is not None:
        return _LOGGER
    with _LOG_LOCK:
        if _LOGGER is not None:
            return _LOGGER
        try:
            log_path = os.path.join(get_app_data_dir(), "zonelock.log")
            logger = logging.getLogger("ZoneLock")
            logger.setLevel(logging.INFO)
            logger.propagate = False
            if not logger.handlers:
                handler = RotatingFileHandler(
                    log_path,
                    maxBytes=512 * 1024,
                    backupCount=1,
                    encoding="utf-8",
                )
                handler.setFormatter(
                    logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
                )
                logger.addHandler(handler)
            _LOGGER = logger
        except Exception:
            return None
        return _LOGGER


def log_info(message: str) -> None:
    logger = _get_logger()
    if logger is not None:
        try:
            logger.info("%s", message)
        except Exception:
            pass


def log_error(context: str, exc: Optional[BaseException] = None) -> None:
    logger = _get_logger()
    if logger is not None:
        try:
            if exc is not None:
                logger.error("%s: %s", context, exc, exc_info=(type(exc), exc, exc.__traceback__))
            else:
                logger.error("%s", context)
        except Exception:
            pass


def get_presets_file_path() -> str:
    return os.path.join(get_app_data_dir(), "presets.json")


def serialize_tree(node: layout_engine.LayoutNode) -> Dict[str, Any]:
    if isinstance(node, layout_engine.LeafNode):
        return {"type": "leaf", "slot_index": node.slot_index}
    return {
        "type": "split",
        "orientation": node.orientation,
        "weights": list(node.weights),
        "children": [serialize_tree(c) for c in node.children],
    }


def _sanitize_weights(raw_weights: Any, count: int) -> List[float]:
    if isinstance(raw_weights, (list, tuple)) and len(raw_weights) == count:
        parsed: List[float] = []
        valid = True
        for w in raw_weights:
            try:
                wf = float(w)
            except (TypeError, ValueError):
                valid = False
                break
            if not math.isfinite(wf) or wf <= 0.0:
                valid = False
                break
            parsed.append(wf)
        if valid and parsed:
            return parsed
    return [1.0 / count] * count


def deserialize_tree(data: Dict[str, Any]) -> layout_engine.LayoutNode:
    if not isinstance(data, dict):
        raise ValueError("Tree node must be a dict")
    if data.get("type") == "leaf":
        return layout_engine.LeafNode(int(data["slot_index"]))
    orientation = str(data["orientation"])
    if orientation not in ("H", "V"):
        raise ValueError(f"Invalid orientation: {orientation}")
    raw_children = data["children"]
    if not isinstance(raw_children, list) or not raw_children:
        raise ValueError("SplitNode must have at least one child")
    children = [deserialize_tree(c) for c in raw_children]
    weights = _sanitize_weights(data.get("weights"), len(children))
    return layout_engine.SplitNode(
        orientation=orientation,
        weights=weights,
        children=children,
    )


def _atomic_write_json(path: str, payload: Dict[str, Any]) -> bool:
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    tmp_path: Optional[str] = None
    try:
        fd, tmp_path = tempfile.mkstemp(prefix=".zonelock_", suffix=".tmp", dir=directory)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp_path, path)
        tmp_path = None
        return True
    except Exception as exc:
        log_error(f"_atomic_write_json({os.path.basename(path)})", exc)
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        return False


def load_all_presets_checked() -> Tuple[List[WorkspacePreset], bool]:
    """Đọc toàn bộ Preset; trả về (danh_sách, đọc_thành_công) để tránh ghi đè mất dữ liệu khi lỗi JSON/IO."""
    path = get_presets_file_path()
    if not os.path.isfile(path):
        return [], True
    try:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception as exc:
        log_error("load_all_presets_checked read error", exc)
        return [], False

    if not isinstance(raw, dict):
        log_error("load_all_presets_checked invalid root type (expected dict)")
        return [], False

    raw_list = raw.get("presets", [])
    if not isinstance(raw_list, list):
        log_error("load_all_presets_checked invalid presets field (expected list)")
        return [], False

    results: List[WorkspacePreset] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        try:
            tree = deserialize_tree(item["tree"])
            raw_slots = item.get("slots", [])
            slots = [
                PresetSlotRule(
                    slot_index=int(s["slot_index"]),
                    process_name=str(s.get("process_name", "")),
                    exe_path=str(s.get("exe_path", "")),
                    title_hint=str(s.get("title_hint", "")),
                    read_only=bool(s.get("read_only", False)),
                    monitor_device=str(s.get("monitor_device", "")),
                )
                for s in raw_slots
                if isinstance(s, dict)
            ]
            raw_mt = item.get("monitor_trees")
            mon_trees = (
                {str(k): deserialize_tree(v) for k, v in raw_mt.items()}
                if isinstance(raw_mt, dict)
                else None
            )
            raw_fm = item.get("free_move_processes")
            free_move = sanitize_free_move_processes(raw_fm) if raw_fm is not None else None
            results.append(
                WorkspacePreset(
                    name=str(item["name"]),
                    monitor_device=str(item.get("monitor_device", "")),
                    gap=max(0, min(32, int(item.get("gap", 0)))),
                    tree=tree,
                    slots=slots,
                    monitor_trees=mon_trees,
                    free_move_processes=free_move,
                )
            )
        except Exception as exc:
            log_error("load_all_presets_checked skip invalid preset entry", exc)
            continue
    return results, True


def load_all_presets() -> List[WorkspacePreset]:
    items, _ok = load_all_presets_checked()
    return items


def save_all_presets(presets: Sequence[WorkspacePreset]) -> bool:
    path = get_presets_file_path()
    payload = {
        "version": 2,
        "presets": [
            {
                "name": p.name,
                "monitor_device": p.monitor_device,
                "gap": p.gap,
                "tree": serialize_tree(p.tree),
                "monitor_trees": (
                    {k: serialize_tree(v) for k, v in p.monitor_trees.items()}
                    if p.monitor_trees
                    else None
                ),
                "free_move_processes": (
                    sanitize_free_move_processes(p.free_move_processes)
                    if p.free_move_processes is not None
                    else None
                ),
                "slots": [
                    {
                        "slot_index": s.slot_index,
                        "process_name": s.process_name,
                        "exe_path": s.exe_path,
                        "title_hint": s.title_hint,
                        "read_only": s.read_only,
                        "monitor_device": s.monitor_device,
                    }
                    for s in p.slots
                ],
            }
            for p in presets
        ],
    }
    return _atomic_write_json(path, payload)


def upsert_preset(preset: WorkspacePreset) -> List[WorkspacePreset]:
    presets, ok = load_all_presets_checked()
    if not ok:
        log_error(f"upsert_preset('{preset.name}') aborted to avoid overwriting unreadable presets.json")
        return presets
    replaced = False
    for i, p in enumerate(presets):
        if p.name.lower() == preset.name.lower():
            presets[i] = preset
            replaced = True
            break
    if not replaced:
        presets.append(preset)
    if not save_all_presets(presets):
        log_error(f"upsert_preset('{preset.name}') failed to save presets.json")
    return presets


def delete_preset(name: str) -> List[WorkspacePreset]:
    existing, ok = load_all_presets_checked()
    if not ok:
        log_error(f"delete_preset('{name}') aborted to avoid overwriting unreadable presets.json")
        return existing
    presets = [p for p in existing if p.name.lower() != name.lower()]
    if not save_all_presets(presets):
        log_error(f"delete_preset('{name}') failed to save presets.json")
    return presets


def match_windows_to_preset(
    preset: WorkspacePreset, open_windows: List[win32_api.WindowInfo]
) -> Dict[int, Optional[win32_api.WindowInfo]]:
    """
    Khớp các cửa sổ đang mở vào từng ô của Preset (không dùng trùng 1 HWND cho 2 ô).
    Ưu tiên: (1) Khớp cả process_name + title_hint, (2) Khớp process_name.
    """
    used_hwnds: Set[int] = set()
    matched: Dict[int, Optional[win32_api.WindowInfo]] = {}

    # Lượt 1: Khớp chính xác process + một phần tiêu đề
    for rule in preset.slots:
        proc_l = rule.process_name.lower()
        hint_l = rule.title_hint.lower().strip()
        if not hint_l:
            continue
        for w in open_windows:
            if w.hwnd in used_hwnds:
                continue
            if w.process_name.lower() == proc_l and hint_l in w.title.lower():
                matched[rule.slot_index] = w
                used_hwnds.add(w.hwnd)
                break

    # Lượt 2: Khớp theo process_name cho các ô còn lại
    for rule in preset.slots:
        if rule.slot_index in matched:
            continue
        proc_l = rule.process_name.lower()
        found: Optional[win32_api.WindowInfo] = None
        for w in open_windows:
            if w.hwnd in used_hwnds:
                continue
            if w.process_name.lower() == proc_l:
                found = w
                used_hwnds.add(w.hwnd)
                break
        matched[rule.slot_index] = found

    return matched


def get_last_session_file_path() -> str:
    """Đường dẫn lưu phiên làm việc gần nhất (%APPDATA%\\ZoneLock\\last_session.json)."""
    return os.path.join(os.path.dirname(get_presets_file_path()), "last_session.json")


def get_settings_file_path() -> str:
    """Đường dẫn lưu cấu hình ứng dụng (%APPDATA%\\ZoneLock\\settings.json)."""
    return os.path.join(os.path.dirname(get_presets_file_path()), "settings.json")


def load_app_settings() -> Dict[str, Any]:
    """Đọc file cấu hình ứng dụng (an toàn với BOM)."""
    path = get_settings_file_path()
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return {}


def save_app_settings(updates: Dict[str, Any]) -> bool:
    """Cập nhật và ghi nguyên tử file cấu hình ứng dụng."""
    data = load_app_settings()
    data.update(updates)
    return _atomic_write_json(get_settings_file_path(), data)


def get_prefer_admin() -> Optional[bool]:
    """Trả về None nếu chưa từng hỏi/cấu hình nâng quyền; True/False nếu đã lưu."""
    data = load_app_settings()
    val = data.get("prefer_admin")
    if isinstance(val, bool):
        return val
    return None


def set_prefer_admin(enabled: bool) -> bool:
    """Lưu lựa chọn tự động nâng quyền Administrator."""
    return save_app_settings({"prefer_admin": enabled})


def get_ui_theme() -> str:
    """Trả về giao diện đã lưu ('light' hoặc 'dark'); mặc định 'dark'."""
    data = load_app_settings()
    val = str(data.get("theme", "")).strip().lower()
    if val in ("light", "dark"):
        return val
    return "dark"


def set_ui_theme(theme: str) -> bool:
    """Lưu lựa chọn giao diện Sáng / Tối bền vững vào settings.json."""
    norm = "light" if str(theme).strip().lower() == "light" else "dark"
    return save_app_settings({"theme": norm})


def save_last_session(payload: Dict[str, Any]) -> bool:
    """Lưu trạng thái màn hình, bố cục, khiên và danh sách app của phiên cuối."""
    return _atomic_write_json(get_last_session_file_path(), payload)


def load_last_session() -> Optional[Dict[str, Any]]:
    """Đọc dữ liệu phiên làm việc gần nhất nếu tồn tại và hợp lệ."""
    path = get_last_session_file_path()
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
        log_error("load_last_session invalid root type (expected dict)")
    except Exception as exc:
        log_error("load_last_session failed", exc)
    return None
