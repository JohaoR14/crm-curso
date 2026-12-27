"""Dynamic routing engine for WhatsApp Flows.

Evaluates routing rules configured in the editor to decide which screen
to show next based on user responses.

Rule format (JSON list):
[
  {
    "id": "rule_1",
    "conditions": [
      {"field": "tipo", "operator": "==", "value": "compra"},
      {"field": "presupuesto", "operator": ">", "value": "50000"}
    ],
    "logic": "and",        # "and" | "or"
    "target_screen": "COMPRAR",
    "data": {}             # optional extra data to pass
  },
  ...
  {
    "id": "default",
    "conditions": [],
    "logic": "and",
    "target_screen": "WELCOME",
    "data": {}
  }
]
"""
import json
import logging
from typing import Any

logger = logging.getLogger(__name__)

OPERATORS = {
    "==": lambda a, b: str(a).lower() == str(b).lower(),
    "!=": lambda a, b: str(a).lower() != str(b).lower(),
    ">": lambda a, b: _num(a) > _num(b),
    ">=": lambda a, b: _num(a) >= _num(b),
    "<": lambda a, b: _num(a) < _num(b),
    "<=": lambda a, b: _num(a) <= _num(b),
    "contains": lambda a, b: str(b).lower() in str(a).lower(),
    "not_contains": lambda a, b: str(b).lower() not in str(a).lower(),
    "starts_with": lambda a, b: str(a).lower().startswith(str(b).lower()),
    "is_empty": lambda a, b: not a or str(a).strip() == "",
    "is_not_empty": lambda a, b: bool(a) and str(a).strip() != "",
}


def _num(v: Any) -> float:
    try:
        return float(v)
    except (ValueError, TypeError):
        return 0.0


def evaluate_rules(rules_json: str | None, user_data: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    """Evaluate routing rules against user data.

    Returns (target_screen, extra_data) or (None, {}) if no rule matches.
    """
    if not rules_json:
        logger.warning("evaluate_rules: rules_json is empty/None")
        return None, {}

    try:
        rules = json.loads(rules_json) if isinstance(rules_json, str) else rules_json
    except (json.JSONDecodeError, TypeError):
        logger.warning("Invalid routing rules JSON: %s", type(rules_json))
        return None, {}

    if not isinstance(rules, list):
        logger.warning("evaluate_rules: rules is not a list, type=%s", type(rules))
        return None, {}

    logger.warning("evaluate_rules: %d rules, user_data=%s", len(rules), user_data)

    for rule in rules:
        conditions = rule.get("conditions", [])
        logic = rule.get("logic", "and")
        target = rule.get("target_screen")

        if not conditions:
            return target, rule.get("data", {})

        results = []
        for cond in conditions:
            field = cond.get("field", "")
            operator = cond.get("operator", "==")
            expected = cond.get("value", "")
            actual = user_data.get(field, "")
            op_fn = OPERATORS.get(operator)
            if op_fn:
                results.append(op_fn(actual, expected))
            else:
                results.append(False)

        if logic == "or":
            matched = any(results)
        else:
            matched = all(results)

        if matched:
            return target, rule.get("data", {})

    return None, {}
