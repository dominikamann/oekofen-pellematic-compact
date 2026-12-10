"""Dashboard generator: one template, any installation, several languages.

``view.yaml`` next to this file is a Home Assistant dashboard view written for a
reference installation: device name "Pellematic", one of every component, German
texts. ``generate()`` turns it into the view for a real installation:

* Entities are written in the template with their *canonical* ID,
  ``<domain>.pellematic_<component>_<key>`` (the ID of a fresh installation named
  "Pellematic"). The caller passes a mapping canonical ID -> real entity ID, taken
  from the entity registry, so renamed devices and installations migrated from
  version 3 get their own IDs.
* Parts for components the installation does not have are left out, parts for
  components it has several times are repeated (directives, see below).
* Texts are wrapped in ``⟦…⟧`` in the template. ``translations/<language>.json``
  maps the German text to the translation; German needs no file.

Directives are keys of a mapping in the template that start with ``x_``:

``x_each: hk``
    Repeat this card (or section, or chart series) for every heating circuit.
    Inside the copy for circuit 2, ``pellematic_hk1_`` becomes ``pellematic_hk2_``
    and ``⟪hk⟫`` becomes " 2" (nothing if there is only one circuit).
``x_if: <id or family>`` (or a list)
    Keep this part only if all of them exist. A family name ("pu") stands for
    "at least one buffer".
``x_unless: <id or family>`` (or a list)
    Keep this part only if none of them exists.

The same three exist for single lines of a multi-line text (the JavaScript of a
card): a line containing ``⟪each:hk⟫``, ``⟪if:…⟫`` or ``⟪unless:…⟫`` is repeated
or left out as a whole, and the token itself disappears. Several ``⟪if:…⟫`` on one
line must all hold.

Without any directive, a mapping with an ``entity`` key (a tile, a chart series)
is dropped when that entity does not exist; a chart without series and a section
without cards are dropped too. In the JavaScript of a card, the quoted ID of an
entity the installation does not have becomes ``null``: the helpers of the cards
read that as "no such entity", exactly as they would read the unknown ID.

The module is pure Python on purpose: no Home Assistant import, so the tests can
render a dashboard for every fixture.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

import yaml

_DIR = Path(__file__).parent
TEMPLATE = _DIR / "view.yaml"
TRANSLATIONS = _DIR / "translations"

SOURCE_LANGUAGE = "de"
REFERENCE_NAME = "pellematic"
DOMAINS = ("sensor", "binary_sensor", "select", "number", "climate", "button", "switch", "lock")
VALUE_DOMAINS = ("sensor", "binary_sensor", "select", "number")
FAMILIES = ("pe", "hk", "ww", "pu", "sk", "se", "wp", "circ")

# The same value under another key. Some firmware (4.04b among them) reports the
# pellet figures of the boiler as L_pellets_today, L_pellets_yesterday and
# L_storage_hopper; the template is written with the keys of the other variant.
KEY_VARIANTS = {
    "storage_fill_today": "l_pellets_today",
    "storage_fill_yesterday": "l_pellets_yesterday",
    "l_storage_popper": "l_storage_hopper",
}

LOCALES = {"de": "de-DE", "en": "en-GB", "fr": "fr-FR"}
DEFAULT_ASH_BOX_KG = 7.0

_ID = re.compile(r"\b(%s)\.%s_([a-z0-9_]+)" % ("|".join(DOMAINS), REFERENCE_NAME))
_QUOTED_ID = re.compile(r"'((?:%s)\.%s_[a-z0-9_]+)'" % ("|".join(DOMAINS), REFERENCE_NAME))
_COMPONENT = re.compile(r"^(%s)(\d+)_" % "|".join(FAMILIES))
_QUANTITY = re.compile(r"_pe\d+_l_lowpressure$|_se\d+_l_day$")
_LANGUAGE = re.compile(r"[a-z]{2,3}")
_TEXT = re.compile(r"⟦(.*?)⟧", re.S)
_NUMBER = re.compile(r"⟪([a-z]+)⟫")
_LINE_EACH = re.compile(r"⟪each:([a-z]+)⟫")
_LINE_IF = re.compile(r"⟪(if|unless):([a-z0-9_.]+)⟫")
# what a tile can offer depends on the platform of its entity
_TILE_FEATURES = {"select-options": "select", "numeric-input": "number"}


class DashboardError(ValueError):
    """The template or a translation is broken."""


def languages() -> list[str]:
    """The languages a dashboard can be generated in."""
    found = sorted(path.stem for path in TRANSLATIONS.glob("*.json"))
    return [SOURCE_LANGUAGE] + [code for code in found if code != SOURCE_LANGUAGE]


def canonical_id(domain: str, unique_id: str, hub_name: str) -> Optional[str]:
    """The template's ID for an entity of this integration, from its unique ID.

    Unique IDs are ``<hub name>_<component>_<key>`` (diagnosis entities:
    ``<hub name>_diagnosis_<key>``) and survive every renaming of the entity.
    """
    prefix = hub_name.lower() + "_"
    if domain not in DOMAINS or not unique_id.lower().startswith(prefix):
        return None
    rest = unique_id[len(prefix):].lower()
    if rest.startswith("diagnosis_"):
        rest = rest[len("diagnosis_"):]
    return f"{domain}.{REFERENCE_NAME}_{rest}" if rest else None


def needs_unit(canonical: str) -> bool:
    """Whether a card can only show this entity when it comes with a unit.

    Firmware without metadata reports the boiler's negative pressure and the
    solar yield of the day as raw numbers ("491" for 49.1) and the integration
    has no way to tell: without a unit the caller leaves the entity out, so
    that no card states 491 EH. Temperatures are scaled on such firmware too.
    """
    return bool(_QUANTITY.search(canonical.split(".", 1)[-1]))


def components(entities: Iterable[str]) -> dict[str, list[int]]:
    """Family -> numbers of the components the given canonical IDs belong to.

    Only values of the component count: the thermostat of a heating circuit and
    the maintenance button are created by the integration itself and say nothing
    about what the installation reports.
    """
    found: dict[str, set[int]] = {}
    for entity in entities:
        match = _ID.match(entity)
        part = _COMPONENT.match(match.group(2)) if match else None
        if part and match.group(1) in VALUE_DOMAINS:
            found.setdefault(part.group(1), set()).add(int(part.group(2)))
    return {family: sorted(numbers) for family, numbers in found.items()}


def with_key_variants(entities: Mapping[str, str]) -> dict[str, str]:
    """The entities, also under the key the template uses where firmware names a value of a boiler differently."""
    result = dict(entities)
    for canonical, entity_id in entities.items():
        for template_key, other_key in KEY_VARIANTS.items():
            rest = canonical.split(f".{REFERENCE_NAME}_", 1)[-1]
            if re.fullmatch(rf"pe\d+_{re.escape(other_key)}", rest):
                result.setdefault(canonical[: -len(other_key)] + template_key, entity_id)
    return result


def load_translation(language: str) -> dict[str, str]:
    if language == SOURCE_LANGUAGE:
        return {}
    path = TRANSLATIONS / f"{language}.json"
    if not _LANGUAGE.fullmatch(language) or not path.is_file():
        raise DashboardError(f"no dashboard translation for '{language}'")
    return json.loads(path.read_text(encoding="utf-8"))


def template_texts(template: Optional[str] = None) -> list[str]:
    """Every distinct text of the template, for the translation files."""
    text = TEMPLATE.read_text(encoding="utf-8") if template is None else template
    return sorted(set(_TEXT.findall(text)))


class _Generator:
    def __init__(self, entities: Mapping[str, str], language: str, options: Mapping[str, Any]):
        self.entities = with_key_variants(entities)
        self.present = components(self.entities)
        self.language = language
        self.translation = load_translation(language)
        self.options = options
        # object id -> canonical ID, to find an entity that lives on another platform
        self.by_object: dict[str, list[str]] = {}
        for entity in self.entities:
            self.by_object.setdefault(entity.split(".", 1)[1], []).append(entity)

    # --- which parts exist -------------------------------------------------

    def _exists(self, what: str) -> bool:
        if what in FAMILIES:
            return bool(self.present.get(what))
        return what in self.entities

    def _wanted(self, node: dict) -> bool:
        required = node.pop("x_if", [])
        excluded = node.pop("x_unless", [])
        required = [required] if isinstance(required, str) else required
        excluded = [excluded] if isinstance(excluded, str) else excluded
        return all(self._exists(item) for item in required) and not any(
            self._exists(item) for item in excluded
        )

    # --- repeating ---------------------------------------------------------

    def _renumber(self, node: Any, family: str, number: int, many: bool) -> Any:
        """A copy of the node for component <family><number>."""
        source = re.compile(r"(?<=%s_)%s1(?=_)" % (REFERENCE_NAME, family))
        label = f" {number}" if many else ""

        def walk(value: Any) -> Any:
            if isinstance(value, str):
                value = source.sub(f"{family}{number}", value)
                return value.replace(f"⟪{family}⟫", label)
            if isinstance(value, list):
                return [walk(item) for item in value]
            if isinstance(value, dict):
                return {key: walk(item) for key, item in value.items()}
            return value

        return walk(copy.deepcopy(node))

    def _expand(self, items: list) -> list:
        """Apply x_each / x_if / x_unless to the members of a list."""
        result = []
        for item in items:
            if isinstance(item, str) and _ID.fullmatch(item) and item not in self.entities:
                continue  # an entity in a plain list, such as the triggers of a card
            if not isinstance(item, dict):
                result.append(self._prune(item))
                continue
            family = item.pop("x_each", None)
            if family is None:
                copies = [item]
            else:
                if family not in FAMILIES:
                    raise DashboardError(f"x_each: unknown component family '{family}'")
                numbers = self.present.get(family, [])
                copies = [self._renumber(item, family, n, len(numbers) > 1) for n in numbers]
                for extra in copies[1:]:
                    if "entity" in extra and "type" not in extra:
                        # a second chart line of the same kind: let the chart pick its colour
                        extra.pop("color", None)
            for candidate in copies:
                if not self._wanted(candidate):
                    continue
                pruned = self._prune(candidate)
                if pruned is not None:
                    result.append(pruned)
        return result

    def _prune(self, node: Any) -> Any:
        """Drop what the installation has no entities for. None = drop the node."""
        if isinstance(node, list):
            return self._expand(node)
        if isinstance(node, str):
            return self._lines(node)
        if not isinstance(node, dict):
            return node
        entity = node.get("entity")
        if isinstance(entity, str) and _ID.fullmatch(entity) and entity not in self.entities:
            other = self._on_other_platform(entity) if node.get("type") == "tile" else None
            if other is None:
                return None
            node["entity"] = other
        pruned = {}
        for key, value in node.items():
            value = self._prune(value)
            if value is not None or node[key] is None:
                pruned[key] = value
        node = pruned
        if node.get("type") == "tile":
            self._fit_tile(node)
        if "series" in node and not node["series"]:
            return None
        if node.get("type") == "grid" and "cards" in node:
            if all(card.get("type") == "heading" for card in node["cards"]):
                return None
        return node

    def _lines(self, text: str) -> str:
        """Apply the line directives of a multi-line text."""
        if "⟪" not in text:
            return text
        result = []
        for line in text.split("\n"):
            each = _LINE_EACH.search(line)
            if each:
                family = each.group(1)
                if family not in FAMILIES:
                    raise DashboardError(f"⟪each:{family}⟫: unknown component family")
                line = _LINE_EACH.sub("", line)
                numbers = self.present.get(family, [])
                copies = [self._renumber(line, family, n, len(numbers) > 1) for n in numbers]
            else:
                copies = [line]
            for candidate in copies:
                keep = all(
                    self._exists(what) == (kind == "if")
                    for kind, what in _LINE_IF.findall(candidate)
                )
                if keep:
                    result.append(_LINE_IF.sub("", candidate))
        return "\n".join(result)

    def _on_other_platform(self, entity: str) -> Optional[str]:
        """Old firmware reports some settings as plain values: no select, a sensor."""
        others = self.by_object.get(entity.split(".", 1)[1], [])
        return others[0] if len(others) == 1 else None

    @staticmethod
    def _fit_tile(tile: dict) -> None:
        domain = str(tile.get("entity", "")).split(".", 1)[0]
        features = [
            feature for feature in tile.get("features", [])
            if _TILE_FEATURES.get(feature.get("type"), domain) == domain
        ]
        if features:
            tile["features"] = features
        else:
            tile.pop("features", None)

    # --- texts and entity IDs ---------------------------------------------

    def _translate(self, match: re.Match) -> str:
        text = match.group(1)
        if self.language == SOURCE_LANGUAGE:
            return text
        if text not in self.translation:
            raise DashboardError(f"'{self.language}' has no translation for: {text}")
        return self.translation[text]

    def _finish(self, node: Any) -> Any:
        if isinstance(node, list):
            return [self._finish(item) for item in node]
        if isinstance(node, dict):
            return {key: self._finish(value) for key, value in node.items()}
        if not isinstance(node, str):
            return node
        text = _TEXT.sub(self._translate, node)
        text = _NUMBER.sub("", text)
        text = text.replace("'de-DE'", "'%s'" % LOCALES.get(self.language, "en-GB"))
        for name, value in self.options.items():
            text = text.replace("«%s»" % name, value)
        # what the installation does not have reads as "no such entity" in the cards
        text = _QUOTED_ID.sub(
            lambda m: m.group(0) if m.group(1) in self.entities else "null", text
        )
        text = _ID.sub(lambda m: self.entities.get(m.group(0), m.group(0)), text)
        return "\n".join(line.rstrip() for line in text.split("\n"))

    def run(self, template: dict) -> dict:
        if not self.present:
            raise DashboardError(
                "no values of a boiler, heat pump or heating circuit found: "
                "wait until the entities of the installation have their first values"
            )
        view = self._prune(copy.deepcopy(template))
        if view is None or not view.get("sections"):
            raise DashboardError("nothing to show for this installation")
        return self._finish(view)


def _number(value: Any, default: Optional[float], zero: bool = True) -> str:
    """A JavaScript literal for an option: a number, or null."""
    try:
        number = default if value is None else float(value)
    except (TypeError, ValueError) as err:
        raise DashboardError(f"not a number: {value}") from err
    if number is None:
        return "null"
    if number != number or number in (float("inf"), float("-inf")) or number < 0 or not (zero or number):
        raise DashboardError(f"not a usable number: {value}")
    return "%g" % round(number, 4)


def generate(
    entities: Mapping[str, str],
    language: str = SOURCE_LANGUAGE,
    *,
    pellet_price: Optional[float] = None,
    ash_box_kg: Optional[float] = None,
    template: Optional[str] = None,
) -> dict:
    """The dashboard view for an installation.

    entities: canonical ID -> entity ID, for every entity the installation has.
    pellet_price: price per kg in the currency of Home Assistant; the pellet
        card then shows what was burned in money. None = no money shown.
    ash_box_kg: capacity of the ash box for the ash card.
    """
    text = TEMPLATE.read_text(encoding="utf-8") if template is None else template
    options = {
        "pellet_price": _number(pellet_price, None),
        "ash_box_kg": _number(ash_box_kg, DEFAULT_ASH_BOX_KG, zero=False),
    }
    return _Generator(entities, language, options).run(yaml.safe_load(text))


class _Dumper(yaml.SafeDumper):
    """Multi-line strings (the card templates) as readable blocks."""


def _represent_str(dumper: yaml.SafeDumper, value: str):
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _represent_str)


def to_yaml(view: dict) -> str:
    """The view as YAML, ready to paste into the dashboard editor."""
    return yaml.dump(view, Dumper=_Dumper, allow_unicode=True, sort_keys=False, width=10000)
