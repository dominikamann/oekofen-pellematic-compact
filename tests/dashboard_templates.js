// Runs the JavaScript templates of generated dashboard views the way button-card
// does (the text between [[[ and ]]] is a function body) and reports what breaks.
//
//   node tests/dashboard_templates.js views.json
//
// views.json: {"<label>": <view>, ...}. Output: JSON list of problems, [] if none.
const fs = require('fs');

const ATTRIBUTES = {
  findings: [{ code: 'ignition_slow', status: 'notice', message: 'finding', component: 'hk1' }],
  summary: 'summary', messages: ['message'], flags_text: ['flag'],
  history: [{ time: '2026-12-06T10:00:00+00:00', text: 'text', code: 5035, advice: 'advice' }],
  status: 'determined', offset: 2, flow_at_0: 40, flow_at_minus_10: 50, heating_hours: 100,
  outdoor_min: -5, outdoor_max: 10, source: 'learned', learning_progress: 50,
  average: 10, reference: 8, days: 3, per_day: 0.1, emptied: '2026-11-14', date: '2026-12-06',
  times: ['18:19'], longest_minutes: 5, ignitions: 3, average_minutes: 6, failed: 1,
};
const QUOTED = /'((?:sensor|binary_sensor|select|number|climate|button)\.[a-z0-9_]+)'/g;

function templates(node, found) {
  if (typeof node === 'string') {
    const start = node.indexOf('[[['), end = node.lastIndexOf(']]]');
    if (start >= 0 && end > start) found.push(node.slice(start + 3, end));
  } else if (Array.isArray(node)) node.forEach((item) => templates(item, found));
  else if (node && typeof node === 'object') Object.values(node).forEach((item) => templates(item, found));
  return found;
}

const SCENARIOS = {
  values: (ids) => Object.fromEntries(ids.map((id) => [id, { state: '42.5', attributes: ATTRIBUTES }])),
  texts: (ids) => Object.fromEntries(ids.map((id) => [id, { state: 'on', attributes: {} }])),
  unavailable: (ids) => Object.fromEntries(ids.map((id) => [id, { state: 'unavailable', attributes: {} }])),
  nothing: () => ({}),
};

// node tests/dashboard_templates.js --render cards.json
// cards.json: [{"body": "<template>", "states": {...}}, ...]. Output: JSON list of the rendered texts.
if (process.argv[2] === '--render') {
  const cards = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
  console.log(JSON.stringify(cards.map(({ body, states }) => {
    const start = body.indexOf('[[['), end = body.lastIndexOf(']]]');
    return new Function('states', 'hass', 'entity', 'user', 'variables', body.slice(start + 3, end))(
      states, { config: { currency: 'EUR' } }, undefined, {}, {}).replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ');
  })));
  process.exit(0);
}

const problems = [];
const views = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
for (const [label, view] of Object.entries(views)) {
  templates(view, []).forEach((body, index) => {
    const ids = [...body.matchAll(QUOTED)].map((m) => m[1]);
    for (const [scenario, states] of Object.entries(SCENARIOS)) {
      let result;
      try {
        result = new Function('states', 'hass', 'entity', 'user', 'variables', body)(
          states(ids), { config: { currency: 'EUR' } }, undefined, {}, {});
      } catch (error) {
        problems.push(`${label} card ${index} (${scenario}): ${error}`);
        continue;
      }
      if (typeof result !== 'string') problems.push(`${label} card ${index} (${scenario}): no text returned`);
      else if (scenario === 'values') {
        const visible = result.replace(/<[^>]*>/g, ' ');
        for (const word of ['undefined', 'NaN', 'null', 'Infinity', '[object']) {
          if (visible.includes(word)) problems.push(`${label} card ${index}: shows "${word}": …${visible.slice(Math.max(0, visible.indexOf(word) - 60), visible.indexOf(word) + 20).replace(/\s+/g, ' ')}`);
        }
      }
    }
  });
}
console.log(JSON.stringify(problems));
