"""Declarative registry of WhatsApp Flow JSON components.

Each component is described once; the compiler and validator read from here.
To add a new component, add an entry to COMPONENT_REGISTRY — no compiler changes needed.
"""
from dataclasses import dataclass, field
from typing import Any


@dataclass
class PropertyDef:
    name: str
    type: str  # "string" | "number" | "boolean" | "array" | "object"
    required: bool = False
    max_length: int | None = None
    enum: list[str] | None = None
    default: Any = None


@dataclass
class ComponentDef:
    type: str
    category: str  # "input" | "display" | "navigation" | "media"
    label: str
    properties: list[PropertyDef] = field(default_factory=list)
    children_allowed: bool = False
    max_per_screen: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type,
            "category": self.category,
            "label": self.label,
            "properties": [
                {"name": p.name, "type": p.type, "required": p.required, "max_length": p.max_length, "enum": p.enum}
                for p in self.properties
            ],
            "children_allowed": self.children_allowed,
            "max_per_screen": self.max_per_screen,
        }


COMPONENT_REGISTRY: dict[str, ComponentDef] = {}


def _reg(comp: ComponentDef) -> None:
    COMPONENT_REGISTRY[comp.type] = comp


# --- Display components ---

_reg(ComponentDef(
    type="TextHeading",
    category="display",
    label="Título",
    properties=[
        PropertyDef("text", "string", required=True, max_length=80),
    ],
))

_reg(ComponentDef(
    type="TextSubheading",
    category="display",
    label="Subtítulo",
    properties=[
        PropertyDef("text", "string", required=True, max_length=80),
    ],
))

_reg(ComponentDef(
    type="TextBody",
    category="display",
    label="Texto",
    properties=[
        PropertyDef("text", "string", required=True, max_length=400),
    ],
))

_reg(ComponentDef(
    type="TextCaption",
    category="display",
    label="Caption",
    properties=[
        PropertyDef("text", "string", required=True, max_length=200),
    ],
))

# --- Input components ---

_reg(ComponentDef(
    type="TextInput",
    category="input",
    label="Campo de texto",
    properties=[
        PropertyDef("name", "string", required=True),
        PropertyDef("label", "string", required=True, max_length=40),
        PropertyDef("input-type", "string", enum=["text", "number", "email", "password", "passcode", "phone"]),
        PropertyDef("required", "boolean", default=False),
        PropertyDef("min-chars", "number"),
        PropertyDef("max-chars", "number"),
        PropertyDef("helper-text", "string", max_length=80),
    ],
))

_reg(ComponentDef(
    type="TextArea",
    category="input",
    label="Área de texto",
    properties=[
        PropertyDef("name", "string", required=True),
        PropertyDef("label", "string", required=True, max_length=40),
        PropertyDef("required", "boolean", default=False),
        PropertyDef("max-length", "number"),
        PropertyDef("helper-text", "string", max_length=80),
    ],
))

_reg(ComponentDef(
    type="Dropdown",
    category="input",
    label="Selector",
    properties=[
        PropertyDef("name", "string", required=True),
        PropertyDef("label", "string", required=True, max_length=40),
        PropertyDef("data-source", "array", required=True),
        PropertyDef("required", "boolean", default=False),
    ],
))

_reg(ComponentDef(
    type="RadioButtonsGroup",
    category="input",
    label="Botones de opción",
    properties=[
        PropertyDef("name", "string", required=True),
        PropertyDef("label", "string", required=True, max_length=40),
        PropertyDef("data-source", "array", required=True),
        PropertyDef("required", "boolean", default=False),
    ],
))

_reg(ComponentDef(
    type="CheckboxGroup",
    category="input",
    label="Casillas",
    properties=[
        PropertyDef("name", "string", required=True),
        PropertyDef("label", "string", required=True, max_length=40),
        PropertyDef("data-source", "array", required=True),
        PropertyDef("required", "boolean", default=False),
        PropertyDef("min-selected-items", "number"),
        PropertyDef("max-selected-items", "number"),
    ],
))

_reg(ComponentDef(
    type="DatePicker",
    category="input",
    label="Selector de fecha",
    properties=[
        PropertyDef("name", "string", required=True),
        PropertyDef("label", "string", required=True, max_length=40),
        PropertyDef("required", "boolean", default=False),
        PropertyDef("min-date", "string"),
        PropertyDef("max-date", "string"),
        PropertyDef("unavailable-dates", "array"),
    ],
))

_reg(ComponentDef(
    type="OptIn",
    category="input",
    label="Aceptación",
    properties=[
        PropertyDef("name", "string", required=True),
        PropertyDef("label", "string", required=True, max_length=400),
        PropertyDef("required", "boolean", default=False),
        PropertyDef("on-click-action", "object"),
    ],
))

# --- Media ---

_reg(ComponentDef(
    type="Image",
    category="media",
    label="Imagen",
    properties=[
        PropertyDef("src", "string", required=True),
        PropertyDef("width", "number"),
        PropertyDef("height", "number"),
        PropertyDef("scale-type", "string", enum=["cover", "contain"]),
        PropertyDef("alt-text", "string", max_length=100),
    ],
))

_reg(ComponentDef(
    type="EmbeddedLink",
    category="display",
    label="Enlace",
    properties=[
        PropertyDef("text", "string", required=True, max_length=80),
        PropertyDef("on-click-action", "object", required=True),
    ],
))

# --- Navigation ---

_reg(ComponentDef(
    type="Footer",
    category="navigation",
    label="Botón de acción",
    properties=[
        PropertyDef("label", "string", required=True, max_length=35),
        PropertyDef("on-click-action", "object", required=True),
    ],
    max_per_screen=1,
))
