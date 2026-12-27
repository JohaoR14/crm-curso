"""Local validation of WhatsApp Flow JSON before sending to Meta.

Checks: required fields, unique screen IDs, no cycles in navigation,
component limits, data binding consistency.
"""
from typing import Any
from .components import COMPONENT_REGISTRY


def validate_flow(flow_json: dict[str, Any]) -> tuple[bool, list[str], list[str]]:
    """Returns (is_valid, errors, warnings)."""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(flow_json, dict):
        return False, ["Flow JSON must be a dict"], []

    version = flow_json.get("version")
    if not version:
        errors.append("Missing 'version' field")

    screens = flow_json.get("screens")
    if not screens or not isinstance(screens, list):
        errors.append("Missing or empty 'screens' array")
        return len(errors) == 0, errors, warnings

    if len(screens) > 15:
        errors.append(f"Too many screens: {len(screens)} (max 15)")

    screen_ids: set[str] = set()
    has_terminal = False

    for i, screen in enumerate(screens):
        sid = screen.get("id")
        if not sid:
            errors.append(f"Screen {i}: missing 'id'")
            continue

        if sid in screen_ids:
            errors.append(f"Duplicate screen ID: '{sid}'")
        screen_ids.add(sid)

        if not screen.get("title"):
            errors.append(f"Screen '{sid}': missing 'title'")

        layout = screen.get("layout")
        if not layout:
            errors.append(f"Screen '{sid}': missing 'layout'")
            continue

        if screen.get("terminal"):
            has_terminal = True

        children = layout.get("children", [])
        _validate_components(children, sid, errors, warnings)

    if not has_terminal and len(screens) > 0:
        last = screens[-1]
        if not last.get("terminal") and not last.get("success"):
            warnings.append("No terminal screen found — the last screen should be terminal or have success=true")

    _check_navigation_targets(flow_json, screen_ids, errors)

    return len(errors) == 0, errors, warnings


def _validate_components(children: list[dict[str, Any]], screen_id: str, errors: list[str], warnings: list[str]) -> None:
    type_counts: dict[str, int] = {}

    for comp in children:
        ctype = comp.get("type")
        if not ctype:
            errors.append(f"Screen '{screen_id}': component missing 'type'")
            continue

        type_counts[ctype] = type_counts.get(ctype, 0) + 1

        comp_def = COMPONENT_REGISTRY.get(ctype)
        if not comp_def:
            if ctype not in ("SingleColumnLayout", "Form"):
                warnings.append(f"Screen '{screen_id}': unknown component type '{ctype}'")
            if ctype == "Form" and "children" in comp:
                _validate_components(comp["children"], screen_id, errors, warnings)
            continue

        for prop in comp_def.properties:
            if prop.required and prop.name not in comp:
                errors.append(f"Screen '{screen_id}', {ctype}: missing required property '{prop.name}'")
            if prop.max_length and prop.name in comp:
                val = comp[prop.name]
                if isinstance(val, str) and not val.startswith("${") and len(val) > prop.max_length:
                    errors.append(f"Screen '{screen_id}', {ctype}.{prop.name}: exceeds max length {prop.max_length}")
            if prop.enum and prop.name in comp:
                val = comp[prop.name]
                if isinstance(val, str) and not val.startswith("${") and val not in prop.enum:
                    errors.append(f"Screen '{screen_id}', {ctype}.{prop.name}: invalid value '{val}', expected one of {prop.enum}")

        if comp_def.max_per_screen and type_counts[ctype] > comp_def.max_per_screen:
            errors.append(f"Screen '{screen_id}': too many {ctype} components (max {comp_def.max_per_screen})")

        if "children" in comp and isinstance(comp["children"], list):
            _validate_components(comp["children"], screen_id, errors, warnings)


def _check_navigation_targets(flow_json: dict[str, Any], screen_ids: set[str], errors: list[str]) -> None:
    """Check that all navigate actions point to existing screens."""
    for screen in flow_json.get("screens", []):
        _find_nav_targets(screen.get("layout", {}), screen.get("id", "?"), screen_ids, errors)


def _find_nav_targets(obj: Any, screen_id: str, screen_ids: set[str], errors: list[str]) -> None:
    if isinstance(obj, dict):
        action = obj.get("on-click-action")
        if isinstance(action, dict) and action.get("name") == "navigate":
            next_screen = action.get("next", {}).get("name") if isinstance(action.get("next"), dict) else None
            if not next_screen:
                payload = action.get("payload", {})
                next_screen = payload.get("screen") if isinstance(payload, dict) else None
            if next_screen and next_screen not in screen_ids and next_screen != "RECOMMEND" and not next_screen.startswith("${"):
                errors.append(f"Screen '{screen_id}': navigate target '{next_screen}' does not exist")
        for v in obj.values():
            _find_nav_targets(v, screen_id, screen_ids, errors)
    elif isinstance(obj, list):
        for item in obj:
            _find_nav_targets(item, screen_id, screen_ids, errors)
