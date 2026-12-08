#!/usr/bin/env python3
"""Generate the dashboard view from a saved response of the boiler.

Users do not need this: in Home Assistant the action
``oekofen_pellematic_compact.generate_dashboard`` returns the view for the
running installation, with its real entity IDs. This script is for working on
the template: it renders the view for any saved ``/all?`` response (the test
fixtures, a response someone posted) without a running Home Assistant.

    .venv/bin/python tools/generate_dashboard.py tests/fixtures/api_response_basic.json --language en

Needs the development environment of the repository (Home Assistant installed),
because the entities are derived by the integration's own discovery.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from custom_components.oekofen_pellematic_compact import dashboard  # noqa: E402
from custom_components.oekofen_pellematic_compact.diagnosis import Diagnosis  # noqa: E402
from custom_components.oekofen_pellematic_compact.diagnosis_entities import (  # noqa: E402
    create_diagnosis_buttons,
    create_diagnosis_sensors,
)
from custom_components.oekofen_pellematic_compact.dynamic_discovery import (  # noqa: E402
    discover_all_entities,
)

REFERENCE = "Pellematic"
_PLATFORMS = {
    "sensors": "sensor",
    "binary_sensors": "binary_sensor",
    "selects": "select",
    "numbers": "number",
}


def load_response(path: Path) -> dict:
    """A saved response, with the repairs the integration applies to live ones."""
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        text = raw.decode("iso-8859-1")
    text = text.replace("L_statetext:", 'L_statetext":')
    text = re.sub(
        r'"(?:[^"\\]|\\.)*"',
        lambda m: m.group(0).replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t"),
        text,
    )
    return json.loads(text, strict=False)


def entities_from_response(data: dict, name: str = REFERENCE, with_log: bool = True) -> dict[str, str]:
    """Template ID -> entity ID of a fresh installation with this device name.

    with_log: assume the boiler offers its daily log (ash, suctions, igniter).
    """
    hub = name.lower()
    unique_ids: list[tuple[str, str]] = []
    without_unit: set[tuple[str, str]] = set()
    discovered = discover_all_entities(data)
    for kind, domain in _PLATFORMS.items():
        for entity in discovered[kind]:
            unique_ids.append((domain, f"{hub}_{entity['component']}_{entity['key']}"))
            if domain == "sensor" and not entity.get("unit"):
                without_unit.add(unique_ids[-1])
    for component in data:
        if re.fullmatch(r"hk\d+", component) and isinstance(data[component], dict):
            unique_ids.append(("climate", f"{hub}_{component}_climate"))

    unique_ids.append(("switch", f"{hub}_dashboard_controls"))

    monitor = MagicMock()
    monitor.diagnosis = Diagnosis({}, "en")
    if with_log:
        monitor.diagnosis.daily_logs = {
            component: MagicMock() for component in data if re.fullmatch(r"pe\d+", component)
        }
    args = (name, MagicMock(), {}, monitor, data)
    for domain, created in (("sensor", create_diagnosis_sensors(*args)), ("button", create_diagnosis_buttons(*args))):
        for entity in created:
            unique_ids.append((domain, entity.unique_id))

    slug = re.sub(r"[^a-z0-9]+", "_", hub).strip("_")
    entities = {}
    for domain, unique_id in unique_ids:
        canonical = dashboard.canonical_id(domain, unique_id, name)
        if canonical and (domain, unique_id) in without_unit and dashboard.needs_unit(canonical):
            continue  # raw tenths on firmware without metadata, as the action leaves them out
        if canonical:
            entities[canonical] = canonical.replace(
                f".{dashboard.REFERENCE_NAME}_", f".{slug}_", 1
            )
    return entities


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("response", type=Path, help="saved /all? response (JSON)")
    parser.add_argument("--language", default="de", choices=dashboard.languages())
    parser.add_argument("--name", default=REFERENCE, help="device name given during setup")
    parser.add_argument("--pellet-price", type=float, help="price per kg, shows cost in the pellet card")
    parser.add_argument("--ash-box", type=float, help="capacity of the ash box in kg")
    parser.add_argument("-o", "--output", type=Path, help="write to this file instead of the terminal")
    args = parser.parse_args()

    view = dashboard.generate(
        entities_from_response(load_response(args.response), args.name),
        args.language,
        pellet_price=args.pellet_price,
        ash_box_kg=args.ash_box,
    )
    text = dashboard.to_yaml(view)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
