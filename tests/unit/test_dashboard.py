"""Dashboard generator: template, translations and the result for every fixture."""

import collections
import json
import logging
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from custom_components.oekofen_pellematic_compact import dashboard
from tests.conftest import load_fixture

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import generate_dashboard as tool  # noqa: E402

FIXTURES = sorted(path.name for path in (ROOT / "tests" / "fixtures").glob("api_response_*.json"))
TRANSLATED = [code for code in dashboard.languages() if code != dashboard.SOURCE_LANGUAGE]
ENTITY = re.compile(r"\b(?:sensor|binary_sensor|select|number|climate|button)\.[a-z0-9_]+\b")
MARKERS = re.compile(r"[⟦⟧⟪⟫«»]")
# the installation the documented example is generated for
REFERENCE_FIXTURE = "api_response_base_da.json"
EXAMPLES = {"de": "dashboard-view.yaml", "en": "dashboard-view.en.yaml", "fr": "dashboard-view.fr.yaml"}


def _entities(fixture: str, **kwargs) -> dict:
    logging.disable(logging.CRITICAL)
    try:
        return tool.entities_from_response(load_fixture(fixture), **kwargs)
    finally:
        logging.disable(logging.NOTSET)


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, list):
        for item in node:
            yield from _strings(item)
    elif isinstance(node, dict):
        for key, item in node.items():
            yield str(key)
            yield from _strings(item)


def _cards(view: dict) -> list:
    return [card for section in view["sections"] for card in section["cards"]]


def _headings(view: dict) -> list:
    return [card["heading"] for card in _cards(view) if card["type"] == "heading"]


# --- the template and its translations ------------------------------------------


def test_template_is_yaml_with_balanced_markers():
    text = dashboard.TEMPLATE.read_text(encoding="utf-8")
    yaml.safe_load(text)
    for line in text.split("\n"):
        inside = re.sub(r"⟦[^⟦⟧]*⟧", "", line)
        assert "⟦" not in inside and "⟧" not in inside, line
        inside = re.sub(r"⟪[^⟪⟫]*⟫", "", line)
        assert "⟪" not in inside and "⟫" not in inside, line


def test_languages():
    assert dashboard.languages()[0] == "de"
    assert {"de", "en", "fr"} <= set(dashboard.languages())
    assert set(dashboard.languages()) <= set(dashboard.LOCALES)


@pytest.mark.parametrize("language", TRANSLATED)
def test_translation_covers_exactly_the_texts_of_the_template(language):
    translation = dashboard.load_translation(language)
    texts = set(dashboard.template_texts())
    assert sorted(texts - set(translation)) == [], "texts without translation"
    assert sorted(set(translation) - texts) == [], "translations nobody uses"
    assert list(translation) == sorted(translation), "keep the file sorted"


@pytest.mark.parametrize("language", TRANSLATED)
def test_translation_keeps_code_and_fits_into_the_cards(language):
    """A translation replaces text inside JavaScript strings and YAML scalars."""
    code = re.compile(r"\$\{[^}]*\}|<[^>]+>")
    for source, target in dashboard.load_translation(language).items():
        assert target.strip(), source
        assert collections.Counter(code.findall(source)) == collections.Counter(code.findall(target)), source
        for forbidden in ("'", '"', "`", "\\", "\n", ": ", " #", "⟦", "⟧"):
            assert forbidden not in target, f"{forbidden!r} in the translation of: {source}"
        assert (source[:1] == " ") == (target[:1] == " ") and (source[-1:] == " ") == (target[-1:] == " ")


def test_every_line_directive_names_something_real():
    text = dashboard.TEMPLATE.read_text(encoding="utf-8")
    for family in re.findall(r"⟪each:([^⟫]*)⟫", text) + re.findall(r"x_each: (\S+)", text):
        assert family in dashboard.FAMILIES
    for what in re.findall(r"⟪(?:if|unless):([^⟫]*)⟫", text):
        assert what in dashboard.FAMILIES or dashboard._ID.fullmatch(what), what
    for token in re.findall(r"⟪[^⟫]*⟫", text):
        assert re.fullmatch(r"⟪(?:[a-z]+|each:[a-z]+|(?:if|unless):[a-z0-9_.]+)⟫", token), token


# --- the generator on small templates -------------------------------------------

SMALL = """
title: ⟦Heizung⟧
sections:
- type: grid
  cards:
  - type: heading
    heading: ⟦Anlage⟧
  - type: card
    x_each: hk
    name: ⟦Heizkreis⟧⟪hk⟫
    body: |-
      flow n('sensor.pellematic_hk1_l_flowtemp_act') 'de-DE'
      buffer n('sensor.pellematic_pu1_l_tpo_act')⟪if:pu⟫
      boiler n('sensor.pellematic_pe1_l_temp_act')⟪unless:pu⟫
      water n('sensor.pellematic_ww1_l_ontemp_act') ⟦Warmwasser⟧⟪ww⟫⟪each:ww⟫
      pump on('binary_sensor.pellematic_hk1_l_pump')
      price «pellet_price» ash «ash_box_kg»
  - type: tile
    entity: select.pellematic_hk1_mode_auto
    features:
    - type: select-options
  - type: chart
    series:
    - entity: sensor.pellematic_hk1_l_flowtemp_act
      x_each: hk
      name: ⟦Vorlauf⟧⟪hk⟫
      color: red
    - entity: sensor.pellematic_sk1_l_koll_temp
      name: ⟦Kollektor⟧
- type: grid
  x_if: pu
  cards:
  - type: heading
    heading: ⟦Puffer⟧
  - type: tile
    entity: sensor.pellematic_pu1_l_tpo_act
- type: grid
  cards:
  - type: heading
    heading: ⟦Solar⟧
  - type: chart
    series:
    - entity: sensor.pellematic_sk1_l_koll_temp
"""

TWO_CIRCUITS = {
    "sensor.pellematic_hk1_l_flowtemp_act": "sensor.keller_flow_1",
    "sensor.pellematic_hk2_l_flowtemp_act": "sensor.keller_flow_2",
    "sensor.pellematic_pe1_l_temp_act": "sensor.keller_boiler",
    "sensor.pellematic_ww1_l_ontemp_act": "sensor.keller_water",
    "sensor.pellematic_hk1_mode_auto": "sensor.keller_mode",
}


def test_cards_repeat_per_component_and_get_their_own_entities():
    view = dashboard.generate(TWO_CIRCUITS, template=SMALL)
    cards = view["sections"][0]["cards"]
    assert [card.get("name") for card in cards if card["type"] == "card"] == ["Heizkreis 1", "Heizkreis 2"]
    assert "sensor.keller_flow_1" in cards[1]["body"] and "sensor.keller_flow_2" in cards[2]["body"]
    assert "sensor.keller_flow_2" not in cards[1]["body"]


def test_one_component_needs_no_number():
    single = {k: v for k, v in TWO_CIRCUITS.items() if "hk2" not in k}
    view = dashboard.generate(single, template=SMALL)
    assert view["sections"][0]["cards"][1]["name"] == "Heizkreis"


def test_lines_follow_the_installation():
    body = dashboard.generate(TWO_CIRCUITS, template=SMALL)["sections"][0]["cards"][1]["body"]
    assert "boiler n('sensor.keller_boiler')" in body
    assert "buffer" not in body
    assert "water n('sensor.keller_water') Warmwasser" in body
    with_buffer = dict(TWO_CIRCUITS, **{"sensor.pellematic_pu1_l_tpo_act": "sensor.keller_buffer"})
    body = dashboard.generate(with_buffer, template=SMALL)["sections"][0]["cards"][1]["body"]
    assert "buffer n('sensor.keller_buffer')" in body and "boiler" not in body


def test_a_missing_entity_reads_as_null_in_card_code():
    body = dashboard.generate(TWO_CIRCUITS, template=SMALL)["sections"][0]["cards"][1]["body"]
    assert "pump on(null)" in body


def test_sections_tiles_and_chart_lines_without_entities_are_left_out():
    view = dashboard.generate(TWO_CIRCUITS, template=SMALL)
    assert len(view["sections"]) == 1  # no buffer, and the solar chart has no line left
    chart = [card for card in view["sections"][0]["cards"] if card["type"] == "chart"][0]
    assert [line["name"] for line in chart["series"]] == ["Vorlauf 1", "Vorlauf 2"]
    assert "color" in chart["series"][0] and "color" not in chart["series"][1]


def test_a_tile_follows_its_entity_to_another_platform():
    tile = [c for c in dashboard.generate(TWO_CIRCUITS, template=SMALL)["sections"][0]["cards"] if c["type"] == "tile"][0]
    assert tile["entity"] == "sensor.keller_mode"
    assert "features" not in tile  # a sensor offers no options to choose from


def test_texts_numbers_and_options_follow_the_language():
    view = dashboard.generate(TWO_CIRCUITS, "en", template=SMALL, pellet_price=0.27, ash_box_kg=6)
    assert view["title"] == "Heating"
    body = view["sections"][0]["cards"][1]["body"]
    assert "'en-GB'" in body and "price 0.27 ash 6" in body
    body = dashboard.generate(TWO_CIRCUITS, template=SMALL)["sections"][0]["cards"][1]["body"]
    assert "'de-DE'" in body and "price null ash 7" in body


def test_errors_are_told():
    with pytest.raises(dashboard.DashboardError):
        dashboard.generate(TWO_CIRCUITS, "xx", template=SMALL)
    with pytest.raises(dashboard.DashboardError):
        dashboard.generate(TWO_CIRCUITS, "en", template="title: ⟦gibt es nicht⟧\nsections: [{type: grid, cards: [{type: x}]}]")
    with pytest.raises(dashboard.DashboardError):
        dashboard.generate({}, template=SMALL)  # nothing to show


def test_canonical_id():
    assert dashboard.canonical_id("sensor", "keller_hk1_L_flowtemp_act", "Keller") == "sensor.pellematic_hk1_l_flowtemp_act"
    assert dashboard.canonical_id("sensor", "keller_diagnosis_pe1_ash_fill", "Keller") == "sensor.pellematic_pe1_ash_fill"
    assert dashboard.canonical_id("sensor", "keller_diagnosis_diagnosis", "Keller") == "sensor.pellematic_diagnosis"
    assert dashboard.canonical_id("button", "keller_diagnosis_pe1_maintenance_done", "Keller") == "button.pellematic_pe1_maintenance_done"
    assert dashboard.canonical_id("sensor", "other_hk1_L_flowtemp_act", "Keller") is None
    assert dashboard.canonical_id("light", "keller_hk1_x", "Keller") is None
    assert dashboard.canonical_id("switch", "keller_dashboard_controls", "Keller") == "switch.pellematic_dashboard_controls"
    assert dashboard.components(["sensor.pellematic_hk2_l_x", "sensor.pellematic_hk1_l_x", "sensor.pellematic_pe1_l_x", "sensor.pellematic_diagnosis"]) == {"hk": [1, 2], "pe": [1]}


# --- the result for every fixture ------------------------------------------------


@pytest.mark.parametrize("fixture", FIXTURES)
@pytest.mark.parametrize("language", dashboard.languages())
def test_every_installation_gets_a_dashboard_of_its_own_entities(fixture, language):
    entities = _entities(fixture, name="Heizung Keller")
    view = dashboard.generate(entities, language, pellet_price=0.3)
    text = dashboard.to_yaml(view)

    assert yaml.safe_load(text) == view
    assert not MARKERS.search(text)
    assert ".pellematic_" not in text, "an entity kept the ID of the template"
    known = set(entities.values())
    unknown = {e for e in ENTITY.findall(text) if e.split(".", 1)[1].startswith("heizung_keller_")} - known
    assert not unknown
    assert view["sections"] and all(section["cards"] for section in view["sections"])
    for card in _cards(view):
        assert not any(key.startswith("x_") for key in card), card.get("type")
    _assert_series_name_their_axes(view)


def _assert_series_name_their_axes(view: dict) -> None:
    """apexcharts-card throws on a series whose `yaxis_id` names no axis of its card."""
    for card in _cards(view):
        axes = card.get("yaxis") or []
        if len(axes) < 2:
            continue
        ids = {axis.get("id") for axis in axes}
        for series in card.get("series", []):
            assert series.get("yaxis_id") in ids, (card.get("header", {}).get("title"), series.get("entity"))


@pytest.mark.parametrize("fixture", FIXTURES)
def test_without_an_outside_sensor_the_chart_keeps_its_axes_consistent(fixture):
    """Issue #244: the outside temperature has an axis of its own; without the sensor both go."""
    entities = {k: v for k, v in _entities(fixture, name="Heizung Keller").items() if "l_ambient" not in k}
    view = dashboard.generate(entities, "en")
    _assert_series_name_their_axes(view)
    assert "Outside °C" not in dashboard.to_yaml(view)


MAIN_VALUE = {
    "pe": ("Kessel", "l_temp_act"),
    "wp": ("Wärmepumpe", "l_temp_flow_is"),
    "pu": ("Puffer", "l_tpo_act"),
    "hk": ("Heizkreis", "l_flowtemp_act"),
    "ww": ("Warmwasser", "l_ontemp_act"),
    "sk": ("Solar", "l_koll_temp"),
}


def _section(view: dict, heading: str) -> list:
    for section in view["sections"]:
        if any(card.get("heading") == heading for card in section["cards"]):
            return section["cards"]
    return []


@pytest.mark.parametrize("fixture", FIXTURES)
def test_dashboard_has_one_part_per_component(fixture):
    """One system card per component that reports its main value, numbered when there are several."""
    entities = _entities(fixture)
    present = dashboard.components(entities)
    view = dashboard.generate(entities)
    names = [
        re.search(r"head\('mdi:[a-z-]+', '([^']*)'", card["custom_fields"]["body"]).group(1)
        for card in _section(view, "Anlage")
        if card["type"] == "custom:button-card"
    ]
    expected = []
    for family, (label, key) in MAIN_VALUE.items():
        numbers = present.get(family, [])
        for number in numbers:
            if f"sensor.pellematic_{family}{number}_{key}" in entities:
                expected.append(label if len(numbers) == 1 else f"{label} {number}")
    assert sorted(names) == sorted(expected)

    circuits = [n for n in present.get("hk", []) if f"sensor.pellematic_hk{n}_l_flowtemp_act" in entities and f"sensor.pellematic_hk{n}_l_flowtemp_set" in entities]
    analysed = [h for h in _headings(view) if h.startswith("Heizkreis-Analyse")]
    assert analysed == (["Heizkreis-Analyse"] if len(circuits) == 1 and len(present.get("hk", [])) == 1 else [f"Heizkreis-Analyse {n}" for n in circuits])
    text = dashboard.to_yaml(view)
    assert ("Pelletlager" in text) == ("sensor.pellematic_pe1_l_storage_fill" in entities)
    assert ("Aschebox" in text) == ("sensor.pellematic_pe1_ash_fill" in entities)


def test_an_installation_without_buffer_and_hot_water():
    """Discussion #223: no buffer, no hot water; the boiler is the source of the circuit."""
    entities = {k: v for k, v in _entities(REFERENCE_FIXTURE).items() if "_pu1_" not in k and "_ww1_" not in k}
    view = dashboard.generate(entities)
    text = dashboard.to_yaml(view)
    assert "Puffer" not in text and "Warmwasser" not in text
    assert "srcName = 'Kessel'" in text
    assert "Kessel (Quelle)" in text
    assert "_pu1_" not in text and "_ww1_" not in text


def test_without_boiler_the_heat_pump_leads():
    entities = _entities("api_response_green_kn.json")
    assert "pe" not in dashboard.components(entities)
    text = dashboard.to_yaml(dashboard.generate(entities))
    assert "Wärmepumpe läuft" in text and "Brenner" not in text and "Pelletlager" not in text


def test_documented_examples_are_what_the_generator_produces():
    """docs/dashboard-view*.yaml are generated: tools/generate_dashboard.py <reference fixture>."""
    entities = _entities(REFERENCE_FIXTURE)
    for language, name in EXAMPLES.items():
        expected = dashboard.to_yaml(dashboard.generate(entities, language))
        assert (ROOT / "docs" / name).read_text(encoding="utf-8") == expected, (
            f"regenerate docs/{name}: .venv/bin/python tools/generate_dashboard.py "
            f"tests/fixtures/{REFERENCE_FIXTURE} --language {language} -o docs/{name}"
        )


def test_tool_reads_a_saved_response():
    data = tool.load_response(ROOT / "tests" / "fixtures" / REFERENCE_FIXTURE)
    assert tool.entities_from_response(data) == _entities(REFERENCE_FIXTURE)


# --- the card templates really run ----------------------------------------------


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js to run the card templates")
def test_card_templates_run_for_every_installation(tmp_path):
    """button-card runs the text between [[[ and ]]] as a function body; so does this."""
    views = {}
    for fixture in FIXTURES:
        entities = _entities(fixture)
        for language in dashboard.languages():
            views[f"{fixture}/{language}"] = dashboard.generate(entities, language, pellet_price=0.3)
    path = tmp_path / "views.json"
    path.write_text(json.dumps(views), encoding="utf-8")
    result = subprocess.run(
        ["node", str(ROOT / "tests" / "dashboard_templates.js"), str(path)],
        capture_output=True, text=True, timeout=300, check=True,
    )
    problems = json.loads(result.stdout)
    assert problems == [], "\n".join(problems[:20])


# --- what the reviewers' mutations got past ---------------------------------------


def test_every_entity_of_the_template_exists_somewhere():
    """A typo in an entity ID would silently become `null` in every dashboard."""
    known = set()
    for fixture in FIXTURES:
        known |= set(_entities(fixture))
    template = dashboard.TEMPLATE.read_text(encoding="utf-8")
    used = {m.group(0) for m in dashboard._ID.finditer(template)}
    # the PIN lock only exists once a PIN was set through the action
    assert sorted(used - known) == ["lock.pellematic_dashboard_controls"]


def test_renumbering_stops_at_the_component():
    template = """
title: x
sections:
- type: grid
  cards:
  - type: card
    x_each: hk
    body: "n('sensor.pellematic_hk1_l_a') n('sensor.pellematic_hk10_l_a') n('sensor.pellematic_hk1x_l_a')"
"""
    entities = {f"sensor.pellematic_hk{n}_l_a": f"sensor.real_{n}" for n in (1, 2, 10)}
    bodies = [card["body"] for card in dashboard.generate(entities, template=template)["sections"][0]["cards"]]
    assert bodies[1] == "n('sensor.real_2') n('sensor.real_10') n(null)"
    assert bodies[2] == "n('sensor.real_10') n('sensor.real_10') n(null)"


def test_conditions_on_cards():
    template = """
title: x
sections:
- type: grid
  cards:
  - {type: both, x_if: [sensor.pellematic_pe1_l_a, sensor.pellematic_pu1_l_a]}
  - {type: neither, x_unless: [sensor.pellematic_pu1_l_a, sensor.pellematic_ww1_l_a]}
  - {type: one, x_unless: sensor.pellematic_pu1_l_a}
  - type: listed
    triggers: [sensor.pellematic_pe1_l_a, sensor.pellematic_pu1_l_a, other.entity]
    body: "keep   \\nme  "
"""
    def kinds(entities):
        return [c["type"] for c in dashboard.generate(entities, template=template)["sections"][0]["cards"]]

    boiler = {"sensor.pellematic_pe1_l_a": "sensor.a"}
    assert kinds(boiler) == ["neither", "one", "listed"]
    assert kinds(dict(boiler, **{"sensor.pellematic_pu1_l_a": "sensor.b"})) == ["both", "listed"]
    assert kinds(dict(boiler, **{"sensor.pellematic_ww1_l_a": "sensor.c"})) == ["one", "listed"]
    listed = dashboard.generate(boiler, template=template)["sections"][0]["cards"][-1]
    assert listed["triggers"] == ["sensor.a", "other.entity"]
    assert listed["body"] == "keep\nme"  # no trailing blanks: they would spoil the YAML block style


def test_a_line_repeats_for_every_component():
    two = dict(TWO_CIRCUITS, **{"sensor.pellematic_ww2_l_ontemp_act": "sensor.keller_water_2"})
    body = dashboard.generate(two, template=SMALL)["sections"][0]["cards"][1]["body"]
    assert "water n('sensor.keller_water') Warmwasser 1" in body
    assert "water n('sensor.keller_water_2') Warmwasser 2" in body


def test_a_tile_does_not_guess_between_two_other_platforms():
    entities = {k: v for k, v in TWO_CIRCUITS.items() if "mode_auto" not in k}
    entities["sensor.pellematic_hk1_mode_auto"] = "sensor.one"
    entities["number.pellematic_hk1_mode_auto"] = "number.two"
    cards = dashboard.generate(entities, template=SMALL)["sections"][0]["cards"]
    assert not [card for card in cards if card["type"] == "tile"]


def test_options_must_be_numbers_a_card_can_use():
    for bad in (float("inf"), float("nan"), -1):
        with pytest.raises(dashboard.DashboardError):
            dashboard.generate(TWO_CIRCUITS, template=SMALL, pellet_price=bad)
    with pytest.raises(dashboard.DashboardError):
        dashboard.load_translation("../translations/en")
    for bad in (0, "viel"):
        with pytest.raises(dashboard.DashboardError):
            dashboard.generate(TWO_CIRCUITS, template=SMALL, ash_box_kg=bad)
    assert dashboard.needs_unit("sensor.pellematic_pe1_l_lowpressure") and dashboard.needs_unit("sensor.pellematic_se1_l_day")
    assert not dashboard.needs_unit("sensor.pellematic_pu1_l_tpo_act") and not dashboard.needs_unit("sensor.pellematic_wp1_l_lowpressure")


def test_nothing_to_show_is_told_on_the_real_template():
    with pytest.raises(dashboard.DashboardError):
        dashboard.generate({})
    # the thermostat and the maintenance button alone are no component
    with pytest.raises(dashboard.DashboardError):
        dashboard.generate({"climate.pellematic_hk1_climate": "climate.x", "button.pellematic_pe1_maintenance_done": "button.y"})


def test_tiles_and_chart_lines_carry_the_number_of_their_component():
    view = dashboard.generate(_entities("api_response_4hk_jba.json"))
    tiles = [card["name"] for card in _section(view, "Bedienung") if card["type"] == "tile"]
    for label in ("Heizkreis Betriebsart", "Raumtemp Heizen", "Raumtemp Absenken"):
        assert [name for name in tiles if name.startswith(label)] == [f"{label} {n}" for n in (1, 2, 3, 4)]
    assert "Warmwasser Betriebsart" in tiles and "Solar Betriebsart" not in " ".join(tiles)
    history = [card for card in _section(view, "Verlauf") if card["type"] == "custom:apexcharts-card"][0]
    lines = {line["name"]: line["entity"] for line in history["series"]}
    for n in (1, 2, 3, 4):
        assert lines[f"Vorlauf {n}"] == f"sensor.pellematic_hk{n}_l_flowtemp_act"
    for section in view["sections"]:
        for card in section["cards"]:
            if card["type"] == "tile" and card["entity"].startswith("select."):
                assert card["features"] == [{"type": "select-options"}], card["entity"]
            if card["type"] == "tile" and card["entity"].startswith("number."):
                assert card["features"][0]["type"] == "numeric-input", card["entity"]


def test_the_source_of_a_circuit():
    with_buffer = dashboard.to_yaml(dashboard.generate(_entities(REFERENCE_FIXTURE)))
    assert "srcName = 'Puffer oben'" in with_buffer and "Kessel (Quelle)" not in with_buffer
    assert with_buffer.count("const SRC = ") == 1


def _render(cards):
    """Run card templates in Node with the given states; returns the visible texts."""
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as file:
        json.dump(cards, file)
    result = subprocess.run(
        ["node", str(ROOT / "tests" / "dashboard_templates.js"), "--render", file.name],
        capture_output=True, text=True, timeout=60, check=True,
    )
    return json.loads(result.stdout)


def _card(view, marker):
    bodies = [card["custom_fields"]["body"] for card in _cards(view) if card["type"] == "custom:button-card"]
    found = [body for body in bodies if marker in body]
    assert len(found) == 1, marker
    return found[0]


def _states(**values):
    return {entity: {"state": str(value), "attributes": {}} for entity, value in values.items()}


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js to run the card templates")


@needs_node
def test_a_circuit_that_asks_for_no_heat_is_no_finding():
    """Summer, or switched off: the set point is the frost value, the flow is whatever the pipe has."""
    card = _card(dashboard.generate(_entities(REFERENCE_FIXTURE)), "Vorlauf-Check")
    flow, target, buffer = "sensor.pellematic_hk1_l_flowtemp_act", "sensor.pellematic_hk1_l_flowtemp_set", "sensor.pellematic_pu1_l_tpo_act"
    idle, heating, short = _render([
        {"body": card, "states": _states(**{flow: 34, target: 8, buffer: 60})},
        {"body": card, "states": _states(**{flow: 44.5, target: 45, buffer: 60})},
        {"body": card, "states": _states(**{flow: 38, target: 45, buffer: 60})},
    ])
    assert "Heizkreis fordert keine Wärme an" in idle and "über Soll (" not in idle and "+26" not in idle
    assert "Vorlauf trifft Soll" in heating and "(-0,5 K)" in heating
    assert "Vorlauf deutlich unter Soll" in short
    assert "47,5°" in _render([{"body": card, "states": _states(**{flow: 44, target: 45, buffer: 51})}])[0]


@needs_node
def test_pellet_store_without_a_known_capacity_invents_none():
    entities = _entities(REFERENCE_FIXTURE)
    fill, capacity = "sensor.pellematic_pe1_l_storage_fill", "sensor.pellematic_pe1_l_storage_max"
    known = _card(dashboard.generate(entities), "Pelletlager")
    unknown = _card(dashboard.generate({k: v for k, v in entities.items() if k != capacity}), "Pelletlager")
    with_max, without = _render([
        {"body": known, "states": _states(**{fill: 2852, capacity: 4000})},
        {"body": unknown, "states": _states(**{fill: 2852})},
    ])
    assert "71%" in with_max and "von 4.000 kg" in with_max
    priced = _card(dashboard.generate(entities, pellet_price=0.27), "Pelletlager")
    today = "sensor.pellematic_pe1_storage_fill_today"
    assert "26 kg · 7,02 €" in _render([{"body": priced, "states": _states(**{fill: 2852, capacity: 4000, today: 26})}])[0]
    assert "2.852" in without and "von" not in without and "%" not in without
    # the capacity entity exists but has no value (an out-of-scale reading is discarded)
    raw = subprocess.run(
        ["node", "-e", "const s=JSON.parse(process.argv[1]);const b=s.body;console.log(new Function('states','hass',b.slice(b.indexOf('[[[')+3,b.lastIndexOf(']]]')))(s.states,{config:{}}))",
         json.dumps({"body": known, "states": dict(_states(**{fill: 2852, "sensor.pellematic_pe1_l_storage_min": 650}), **{capacity: {"state": "unknown", "attributes": {}}})})],
        capture_output=True, text=True, check=True,
    ).stdout
    assert "NaN" not in raw and "2.852" in raw


@needs_node
def test_boiler_and_heat_pump_share_the_headline():
    entities = _entities("api_response_base_csta.json")
    assert {"pe", "wp"} <= set(dashboard.components(entities))
    card = _card(dashboard.generate(entities), "const title")
    modulation, compressor = "sensor.pellematic_pe1_l_modulation", "sensor.pellematic_wp1_l_compressor_act"
    pump, burner, off = _render([
        {"body": card, "states": _states(**{modulation: 0, compressor: 60})},
        {"body": card, "states": _states(**{modulation: 80, compressor: 0})},
        {"body": card, "states": _states(**{modulation: 0, compressor: 0})},
    ])
    assert "Wärmepumpe läuft" in pump and "Brenner aus" not in pump
    assert "Brenner läuft · 80 %" in burner
    assert "Wärmeerzeuger aus" in off


def test_a_component_without_its_main_value_gets_no_card():
    entities = {k: v for k, v in _entities(REFERENCE_FIXTURE).items() if k != "sensor.pellematic_hk1_l_flowtemp_act"}
    view = dashboard.generate(entities)
    assert "Heizkreis" not in " ".join(
        re.findall(r"head\('mdi:[a-z-]+', '([^']*)'", dashboard.to_yaml(view))
    )
    assert not [h for h in _headings(view) if h.startswith("Heizkreis-Analyse")]


def test_heat_pump_is_the_source_where_nothing_else_is():
    entities = {k: v for k, v in _entities("api_response_greenmode.json").items() if "_pu1_" not in k}
    text = dashboard.to_yaml(dashboard.generate(entities))
    assert "srcName = 'Wärmepumpe'" in text and "Wärmepumpe (Quelle)" in text


@needs_node
def test_buffer_without_middle_sensor_shows_no_empty_value():
    entities = _entities(REFERENCE_FIXTURE)
    card = _card(dashboard.generate(entities), "'mdi:storage-tank', 'Puffer'")
    top, middle = "sensor.pellematic_pu1_l_tpo_act", "sensor.pellematic_pu1_l_tpm_act"
    both, one = _render([
        {"body": card, "states": _states(**{top: 63.8, middle: 54})},
        {"body": card, "states": _states(**{top: 63.8})},
    ])
    assert "mitte 54,0°" in both and "mitte" not in one and "–" not in one.split("Soll")[0]


SWITCH = "switch.pellematic_dashboard_controls"


def test_controls_are_collapsed_through_the_switch():
    """Every control tile is visible only while the switch is on; the heading toggles it."""
    view = dashboard.generate(_entities(REFERENCE_FIXTURE))
    cards = _section(view, "Bedienung")
    heading, tiles = cards[0], cards[1:]
    assert tiles and all(card["type"] == "tile" for card in tiles)
    for tile in tiles:
        assert tile["visibility"] == [{"condition": "state", "entity": SWITCH, "state": "on"}], tile["entity"]
    shown = {badge["visibility"][0]["state"]: badge for badge in heading["badges"]}
    assert shown["off"]["tap_action"]["perform_action"] == "switch.turn_on" and shown["off"]["icon"] == "mdi:chevron-down"
    assert shown["on"]["tap_action"]["perform_action"] == "switch.turn_off" and shown["on"]["icon"] == "mdi:chevron-up"
    for badge in heading["badges"]:
        assert badge["entity"] == SWITCH and badge["tap_action"]["target"] == {"entity_id": SWITCH}
    # nothing outside the controls hangs on the switch
    others = [card for card in _cards(view) if card not in cards]
    assert SWITCH not in dashboard.to_yaml({"cards": others})


def test_without_the_switch_the_controls_are_simply_shown():
    """The switch is disabled, or the installation runs a version without it."""
    entities = {k: v for k, v in _entities(REFERENCE_FIXTURE).items() if k != SWITCH}
    view = dashboard.generate(entities)
    cards = _section(view, "Bedienung")
    assert "badges" not in cards[0] or cards[0]["badges"] == []
    assert len(cards) > 5 and all(not card.get("visibility") for card in cards[1:])
    assert "dashboard_controls" not in dashboard.to_yaml(view)


LOCK = "lock.pellematic_dashboard_controls"


def test_with_a_pin_the_controls_also_need_the_lock_open():
    entities = dict(_entities(REFERENCE_FIXTURE), **{LOCK: LOCK})
    view = dashboard.generate(entities)
    cards = _section(view, "Bedienung")
    heading, pin, tiles = cards[0], cards[1], cards[2:]
    expanded = {"condition": "state", "entity": SWITCH, "state": "on"}
    assert pin["entity"] == LOCK and pin["features"] == [{"type": "lock-commands"}]
    assert pin["visibility"] == [expanded, {"condition": "state", "entity": LOCK, "state": "locked"}]
    assert tiles and all(tile["entity"] != LOCK for tile in tiles)
    for tile in tiles:
        assert tile["visibility"] == [expanded, {"condition": "state", "entity": LOCK, "state": "unlocked"}], tile["entity"]
    locks = [badge for badge in heading["badges"] if badge["entity"] == LOCK]
    assert [badge["visibility"][0]["state"] for badge in locks] == ["locked", "unlocked"]
    # Home Assistant wants the code for locking too, so "lock" collapses the controls and the lock follows
    assert locks[1]["tap_action"] == {"action": "perform-action", "perform_action": "switch.turn_off", "target": {"entity_id": SWITCH}}
    assert len(heading["badges"]) == 4


def test_without_a_pin_there_is_no_lock_anywhere():
    text = dashboard.to_yaml(dashboard.generate(_entities(REFERENCE_FIXTURE)))
    assert "lock." not in text and "lock-commands" not in text and "mdi:lock" not in text and "PIN" not in text


def test_maintenance_tile_shows_when_it_was_pressed():
    """Issue #230: `last_changed` is the last restart; the state of a button is its last press."""
    view = dashboard.generate(_entities(REFERENCE_FIXTURE))
    tile = [card for card in _section(view, "Bedienung") if card.get("entity", "").startswith("button.")][0]
    assert tile["state_content"] == "state"


def test_firmware_that_names_the_pellet_figures_differently():
    """Issue #232: firmware 4.04b reports L_pellets_today, L_pellets_yesterday and L_storage_hopper."""
    entities = _entities("api_response_fr_404b.json")
    assert "sensor.pellematic_pe1_l_pellets_today" in entities and "sensor.pellematic_pe1_storage_fill_today" not in entities
    view = dashboard.generate(entities)
    text = dashboard.to_yaml(view)
    charts = [card["header"]["title"] for card in _cards(view) if card["type"] == "custom:apexcharts-card"]
    assert "Pelletverbrauch pro Tag" in charts
    store = _card(view, "Pelletlager")
    for row, entity in (("Heute", "l_pellets_today"), ("Gestern", "l_pellets_yesterday"), ("Zwischenbehälter", "l_storage_hopper")):
        assert f"<div>{row}<br>" in store and f"sensor.pellematic_pe1_{entity}" in store
    assert ".pellematic_pe1_storage_fill_today" not in text and "storage_popper" not in text

    mapped = dashboard.with_key_variants({
        "sensor.pellematic_pe2_l_pellets_today": "sensor.a",
        "sensor.pellematic_pe1_storage_fill_today": "sensor.b",
        "sensor.pellematic_pe1_l_pellets_today": "sensor.c",
        "sensor.pellematic_hk1_l_storage_hopper_x": "sensor.d",
        "sensor.pellematic_system_l_pellets_today": "sensor.e",
        "sensor.pellematic_hk1_l_pellets_yesterday": "sensor.f",
        "sensor.pellematic_pe1_x_l_pellets_today": "sensor.g",
        "sensor.pellematic_pe1_xl_pellets_yesterday": "sensor.h",
    })
    assert mapped["sensor.pellematic_pe2_storage_fill_today"] == "sensor.a"
    assert mapped["sensor.pellematic_pe1_storage_fill_today"] == "sensor.b"  # the template's own key wins
    assert len(mapped) == 9  # only boilers, only the whole key


@pytest.mark.parametrize("fixture", FIXTURES)
def test_every_boiler_with_a_daily_figure_gets_the_consumption_chart(fixture):
    data = load_fixture(fixture)
    boiler = data.get("pe1") if isinstance(data.get("pe1"), dict) else {}
    reports = any(key in boiler for key in ("storage_fill_today", "L_pellets_today"))
    view = dashboard.generate(_entities(fixture))
    charts = [card["header"]["title"] for card in _cards(view) if card["type"] == "custom:apexcharts-card"]
    assert ("Pelletverbrauch pro Tag" in charts) == reports


@needs_node
def test_a_circuit_with_a_room_sensor_shows_the_measured_room_temperature():
    """Discussion #218 (LeNicoDesBois): 'Raum Ist' next to 'Raum Soll'; without a sensor the controller reports 0."""
    view = dashboard.generate(_entities(REFERENCE_FIXTURE))
    circuit, check = _card(view, "'mdi:radiator', 'Heizkreis"), _card(view, "Vorlauf-Check")
    room, room_set = "sensor.pellematic_hk1_l_roomtemp_act", "sensor.pellematic_hk1_l_roomtemp_set"
    base = {"sensor.pellematic_hk1_l_flowtemp_act": 40, "sensor.pellematic_hk1_l_flowtemp_set": 40, room_set: 21}
    with_sensor, without, missing = _render([
        {"body": circuit, "states": _states(**base, **{room: 22.3})},
        {"body": circuit, "states": _states(**base, **{room: 0})},
        {"body": circuit, "states": _states(**base)},
    ])
    assert "Raum Ist" in with_sensor and "22,3 °C" in with_sensor and "Raum Soll" in with_sensor
    for text in (without, missing):
        assert "Raum Ist" not in text and "Raum Soll" in text

    tile_with, tile_without = _render([
        {"body": check, "states": _states(**base, **{room: 22.3})},
        {"body": check, "states": _states(**base, **{room: 0})},
    ])
    assert "Raum Ist" in tile_with and "22,3°" in tile_with and "Soll 21°" in tile_with
    assert "Raum Ist" not in tile_without and "Raum Soll" in tile_without


def test_an_installation_without_the_room_value_names_no_room_entity():
    entities = {k: v for k, v in _entities(REFERENCE_FIXTURE).items() if "roomtemp_act" not in k}
    text = dashboard.to_yaml(dashboard.generate(entities))
    assert "roomtemp_act" not in text


@needs_node
def test_the_hot_water_card_shows_whether_its_pump_runs_like_the_circuit_card():
    """Discussion #5 (sebgiraud): 'Pumpe' / 'Pumpe aus' as on the heating circuit card."""
    view = dashboard.generate(_entities(REFERENCE_FIXTURE))
    card = _card(view, "'mdi:shower-head', 'Warmwasser")
    base = {"sensor.pellematic_ww1_l_ontemp_act": 50}
    running, stopped = _render([
        {"body": card, "states": _states(**base, **{"binary_sensor.pellematic_ww1_l_pump": "on"})},
        {"body": card, "states": _states(**base, **{"binary_sensor.pellematic_ww1_l_pump": "off"})},
    ])
    assert "Pumpe" in running and "Pumpe aus" not in running
    assert "Pumpe aus" in stopped


def test_a_hot_water_circuit_without_the_pump_value_names_no_pump_entity():
    entities = {k: v for k, v in _entities(REFERENCE_FIXTURE).items() if "ww1_l_pump" not in k}
    view = dashboard.generate(entities)
    card = _card(view, "'mdi:shower-head', 'Warmwasser")
    assert "binary_sensor.pellematic_ww1_l_pump" not in card


@pytest.mark.parametrize("fixture", FIXTURES)
def test_charts_keep_the_classic_layout(fixture):
    """Issue #271: apexcharts-card 3 draws cards without `layout` in its modern layout, which fades the
    modulation area out and hides the legend. `classic` keeps the look in 2.5 and 3."""
    view = dashboard.generate(_entities(fixture))
    charts = [card for card in _cards(view) if card["type"] == "custom:apexcharts-card"]
    assert charts
    assert all(card.get("layout") == "classic" for card in charts)


@pytest.mark.parametrize("fixture", FIXTURES)
def test_the_modulation_area_is_drawn_in_steps(fixture):
    """Issue #273: the chart's smooth curve drew the modulation, which changes in steps, as waves
    that dipped below 0 %."""
    view = dashboard.generate(_entities(fixture))
    series = [s for card in _cards(view) if card["type"] == "custom:apexcharts-card"
              for s in card["series"] if s.get("type") == "area"]
    assert all(s.get("curve") == "stepline" for s in series), series


@needs_node
def test_the_curve_card_tells_learning_from_undeterminable():
    """Discussion #264: learning had ended (100 %) but the card still said "learning"."""
    view = dashboard.generate(_entities(REFERENCE_FIXTURE))
    card = _card(view, "Heizkurve aus Messwerten")
    curve = "sensor.pellematic_hk1_heating_curve_slope"

    def state(**attributes):
        return {curve: {"state": "unknown", "attributes": attributes}}

    learning, almost, undeterminable, reasonless, min_flow = _render([
        {"body": card, "states": state(status="learning", learning_progress=40)},
        {"body": card, "states": state(status="learning", learning_progress=99.9)},
        {"body": card, "states": state(status="undeterminable", learning_progress=100,
                                       undeterminable_reasons=["bent", "scatter"])},
        {"body": card, "states": state(status="undeterminable", learning_progress=100)},
        {"body": card, "states": state(status="undeterminable", undeterminable_reasons=["min_flow"])},
    ])
    assert "lernt 40 %" in learning and "nicht bestimmbar" not in learning
    assert "lernt 99 %" in almost  # still learning never reads as 100 %
    assert "nicht bestimmbar" in undeterminable and "lernt" not in undeterminable
    assert "Keine Kurve erkennbar (geknickt · streut)" in undeterminable
    assert "Keine Kurve erkennbar" in reasonless and "()" not in reasonless
    assert "(meist auf Mindestvorlauf)" in min_flow and "min_flow" not in min_flow

    english = _card(dashboard.generate(_entities(REFERENCE_FIXTURE), "en"), "Heating curve from readings")
    shown = _render([{"body": english, "states": state(status="undeterminable", undeterminable_reasons=["bent"])}])[0]
    assert "undeterminable" in shown and "No curve recognisable (bent)" in shown


def test_every_reason_a_curve_can_be_undeterminable_has_a_label():
    from custom_components.oekofen_pellematic_compact import diagnosis

    reasons = {value for name, value in vars(diagnosis).items() if name.startswith("CURVE_WHY_")}
    template = (ROOT / "custom_components" / "oekofen_pellematic_compact" / "dashboard" / "view.yaml").read_text(encoding="utf-8")
    line = next(line for line in template.splitlines() if "const why = {" in line)
    assert reasons and all(f"{reason}: '" in line for reason in reasons), reasons
