"""The 48 h temperature chart with a split °C axis (issue #244).

The JavaScript of the chart is run with Node the way apexcharts-card runs it: `transform`
as the body of a function of `x`, `hass` and `entity`; an `EVAL:` option as an expression
evaluated with `hass`, the formatters then called like ApexCharts calls them.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from custom_components.oekofen_pellematic_compact import dashboard

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import generate_dashboard as tool  # noqa: E402

RANGE = "sensor.pellematic_system_outside_range_48h"
needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js to run the chart code")

RUNNER = r"""
const [card, cases] = JSON.parse(require('fs').readFileSync(0, 'utf8'));
globalThis.document = { querySelector: () => null };  // a page without the Home Assistant frontend
const ev = (code, hass) => new Function('hass', 'return (' + code.trim().slice(5) + ');')(hass);
const temps = card.series.filter((s) => s.yaxis_id === 't');
const t = card.yaxis.find((y) => y.id === 't');
const w = { config: { yaxis: card.yaxis }, globals: { seriesYAxisReverseMap: card.series.map((s) => card.yaxis.findIndex((y) => y.id === s.yaxis_id)) } };
const out = cases.map(({ states, values, config }) => {
  const hass = config ? { states, config } : { states };
  const label = ev(t.apex_config.labels.formatter, hass);
  const tooltip = ev(card.apex_config.tooltip.y.formatter, hass);
  const index = card.series.indexOf(temps[0]);
  const mod = card.series.findIndex((s) => s.yaxis_id === 'm');
  return {
    transforms: temps.map((s) => new Function('x', 'hass', 'entity', "'use strict'; " + s.transform)),
    hass, label, tooltip, index, mod, title: ev(t.apex_config.title.text, hass),
  };
}).map(({ transforms, hass, label, tooltip, index, mod, title }, n) => {
  const values = cases[n].values;
  const mapped = values.map((v) => transforms[0](String(v), hass, {}));
  return {
    same_everywhere: transforms.every((f) => values.every((v, i) => f(String(v), hass, {}) === mapped[i])),
    mapped,
    labels: mapped.map((u) => label(Number(u))),
    tooltips: mapped.map((u) => tooltip(Number(u), { seriesIndex: index, w })),
    modulation: mod >= 0 ? tooltip(42, { seriesIndex: mod, w }) : null,
    unavailable: transforms[0]('unavailable', hass, {}),
    step: t.apex_config.stepSize,
    title,
    min: ev(t.min, hass)(0.875),
    max: ev(t.max, hass)(9.155),
  };
});
console.log(JSON.stringify(out));
"""


def _chart(fixture: str = "api_response_base_da.json") -> dict:
    view = dashboard.generate(tool.entities_from_response(tool.load_response(ROOT / "tests" / "fixtures" / fixture)))
    cards = [
        card
        for section in view["sections"]
        for card in section.get("cards", [])
        if card.get("type") == "custom:apexcharts-card" and "Temperaturen 48 h" in str(card.get("header"))
    ]
    assert len(cards) == 1
    return cards[0]


def _run(card: dict, cases: list[dict]) -> list[dict]:
    result = subprocess.run(
        ["node", "-e", RUNNER], input=json.dumps([card, cases]), capture_output=True, text=True, timeout=60
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _range(lowest, highest) -> dict:
    return {RANGE: {"state": str(highest - lowest), "attributes": {"lowest": lowest, "highest": highest}}}


VALUES = [-2, 1.5, 4, 7, 10, 20, 45.5, 61.4, 80]


@needs_node
def test_winter_gives_the_outside_temperature_three_fine_steps():
    """1.5 to 7 °C: fine part -2 to 10 °C in 4 K steps, above it 10 K per step."""
    [winter] = _run(_chart(), [{"states": _range(1.5, 7), "values": VALUES}])

    assert winter["same_everywhere"]
    assert winter["mapped"] == [0, 0.875, 1.5, 2.25, 3, 4, 6.55, 8.14, 10]
    assert winter["labels"] == [-2, 2, 4, 7, 10, 20, 46, 61, 80]  # rounded like the axis
    assert winter["tooltips"][6] == "<strong>45.5 °C</strong>" and winter["tooltips"][1] == "<strong>1.5 °C</strong>"
    assert winter["modulation"] == "<strong>42 %</strong>"
    assert (winter["step"], winter["min"], winter["max"]) == (1, 0, 10)


@needs_node
@pytest.mark.parametrize(
    "case",
    [
        {"states": {}, "values": VALUES},  # no sensor yet
        {"states": _range(17, 43.1), "values": VALUES},  # summer: the fine steps would be 12 K
        {"states": {RANGE: {"state": "unknown", "attributes": {"lowest": None, "highest": None}}}, "values": VALUES},
    ],
    ids=["no sensor", "summer", "no values yet"],
)
def test_otherwise_every_step_is_10_k(case):
    """Steps as well: the card evaluates stepSize once, a switch between both must not change it."""
    [plain] = _run(_chart(), [case])

    assert plain["same_everywhere"]
    assert plain["mapped"] == [v / 10 for v in VALUES]
    assert plain["labels"] == [round(v) if v != 45.5 else 46 for v in VALUES]
    assert plain["tooltips"][6] == "<strong>45.5 °C</strong>"
    assert plain["step"] == 1


@needs_node
def test_a_state_that_is_no_number_is_handed_on():
    [winter] = _run(_chart(), [{"states": _range(1.5, 7), "values": VALUES}])
    assert winter["unavailable"] == "unavailable"


@needs_node
def test_label_and_tooltip_give_back_every_value_the_transform_mapped():
    lows = [-15, -5, 0, 3, 8, 12]
    cases = [{"states": _range(low, low + span), "values": VALUES} for low in lows for span in (0.5, 4, 9)]
    for case, result in zip(cases, _run(_chart(), cases)):
        for value, tip in zip(VALUES, result["tooltips"]):
            assert tip == f"<strong>{value:.1f} °C</strong>", case["states"]


def test_an_installation_without_the_outside_sensor_names_no_missing_entity():
    """The quoted ID of a missing entity becomes null: hass.states[null] is no state, a plain axis."""
    data = tool.load_response(ROOT / "tests" / "fixtures" / "api_response_base_da.json")
    entities = {k: v for k, v in tool.entities_from_response(data).items() if "outside_range" not in k}
    text = dashboard.to_yaml(dashboard.generate(entities))
    assert "outside_range_48h" not in text and "h.states[null]" in text and "hass.states[null]" in text


def test_the_chart_does_not_cache_transformed_points():
    assert _chart()["cache"] is False


FAHRENHEIT = {"unit_system": {"temperature": "°F"}}


@needs_node
def test_with_fahrenheit_the_outside_temperature_gets_the_fine_part_too():
    """The range sensor's attributes stay °C; Home Assistant hands the chart °F states (memory: pending °F)."""
    outside_f = [34.7, 39.2, 44.6]  # 1.5, 4 and 7 °C
    values = outside_f + [113.9, 142.5, 176]
    [fahrenheit] = _run(_chart(), [{"states": _range(1.5, 7), "values": values, "config": FAHRENHEIT}])

    assert fahrenheit["same_everywhere"]
    assert all(0 <= u <= 3 for u in fahrenheit["mapped"][:3]), fahrenheit["mapped"]  # the fine part
    assert all(u > 3 for u in fahrenheit["mapped"][3:])
    assert fahrenheit["tooltips"] == [f"<strong>{v:.1f} °F</strong>" for v in values]
    assert fahrenheit["title"] == "°F"


@needs_node
def test_celsius_keeps_its_unit_with_or_without_a_unit_system():
    [plain, metric] = _run(_chart(), [
        {"states": _range(1.5, 7), "values": VALUES},
        {"states": _range(1.5, 7), "values": VALUES, "config": {"unit_system": {"temperature": "°C"}}},
    ])
    assert plain["mapped"] == metric["mapped"]
    assert plain["title"] == metric["title"] == "°C"
    assert metric["tooltips"][6] == "<strong>45.5 °C</strong>"
