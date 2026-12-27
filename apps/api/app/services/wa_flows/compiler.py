"""Compile a list of screen definitions into a valid WhatsApp Flow JSON document.

Input: list of screen dicts, each with "id", "title", "layout" (components list), and
optional "data" (dynamic data bindings), "terminal" (bool).

Output: dict ready for json.dumps() — the full Flow JSON payload.
"""
from typing import Any


FLOW_JSON_VERSION = "5.1"


def compile_flow(screens: list[dict[str, Any]], *, version: str = FLOW_JSON_VERSION) -> dict[str, Any]:
    compiled_screens: list[dict[str, Any]] = []

    for screen in screens:
        screen_id = screen["id"]
        title = screen.get("title", screen_id)
        components = screen.get("layout", [])
        terminal = screen.get("terminal", False)
        data = screen.get("data")

        layout: dict[str, Any] = {
            "type": "SingleColumnLayout",
            "children": _compile_components(components),
        }

        screen_obj: dict[str, Any] = {
            "id": screen_id,
            "title": title,
            "layout": layout,
        }

        if terminal:
            screen_obj["terminal"] = True

        if data:
            screen_obj["data"] = data

        success = screen.get("success")
        if success:
            screen_obj["success"] = True

        compiled_screens.append(screen_obj)

    result: dict[str, Any] = {
        "version": version,
        "screens": compiled_screens,
    }
    has_data_exchange = any(
        _has_action(comp, "data_exchange")
        for screen in screens
        for comp in screen.get("layout", [])
    )
    if has_data_exchange:
        result["data_api_version"] = "3.0"
        screen_ids = [s["id"] for s in screens]
        routing: list[list[str]] = []
        for s in screens:
            if s.get("terminal"):
                continue
            others = [sid for sid in screen_ids if sid != s["id"]]
            routing.append([s["id"], *others])
        result["routing_model"] = {"WELCOME": screen_ids[1:]} if len(routing) == 0 else {r[0]: r[1:] for r in routing}
    return result


def _compile_components(components: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for comp in components:
        compiled = {"type": comp["type"]}

        for key, value in comp.items():
            if key == "type":
                continue
            if key == "children" and isinstance(value, list):
                compiled["children"] = _compile_components(value)
            else:
                compiled[key] = value

        result.append(compiled)
    return result


def _has_action(comp: dict[str, Any], action_name: str) -> bool:
    action = comp.get("on-click-action", {})
    if action.get("name") == action_name:
        return True
    for child in comp.get("children", []):
        if _has_action(child, action_name):
            return True
    return False


def add_example_data(flow_json: dict[str, Any]) -> dict[str, Any]:
    """Add __example__ entries for any screen that has a 'data' block but no examples."""
    for screen in flow_json.get("screens", []):
        data = screen.get("data")
        if not data or "__example__" in data:
            continue
        example: dict[str, Any] = {}
        for key, spec in data.items():
            if key.startswith("__"):
                continue
            dtype = spec.get("type", "string") if isinstance(spec, dict) else "string"
            if dtype == "string":
                example[key] = f"Example {key}"
            elif dtype == "number":
                example[key] = 0
            elif dtype == "boolean":
                example[key] = True
            elif dtype == "array":
                example[key] = [{"id": "1", "title": "Option 1"}]
            elif dtype == "object":
                example[key] = {}
            else:
                example[key] = f"Example {key}"
        data["__example__"] = example
    return flow_json
