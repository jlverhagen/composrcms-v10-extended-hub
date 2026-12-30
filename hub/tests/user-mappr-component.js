'use strict';
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const folder = process.argv[2]; let checks = 0, scripts = 0;
const ck = (v, s) => { ++checks; assert.ok(v, s); };
const markers = JSON.parse(fs.readFileSync(folder+'/markers.json','utf8'));
const renders = JSON.parse(fs.readFileSync(folder+'/rendered-scripts.json','utf8'));
const modern = renders.length === 8;
ck(markers.length === (modern ? 0 : 13), 'marker cases');
ck(renders.filter(r => r.kind === 'form').length === 6, 'shared forms');
ck(renders.filter(r => r.kind === 'map').length === (modern ? 2 : 12), 'map cases');
for (const row of markers) {
  const context = {}; vm.runInNewContext(row.data, context);
  ck(context.data.length === row.count, 'marker count after filtering/reindexing');
  for (const marker of context.data) ck(marker.length === 4 && marker[0] === 'Fixture' && Number.isFinite(marker[1]) && Number.isFinite(marker[2]), 'native numeric marker data');
}
for (const row of renders) {
  if (modern && row.kind === 'map') { ck(row.scripts.length === 0, 'provider-free frame'); continue; }
  ck(row.scripts.length === 2, 'two inline template scripts');
  for (const script of row.scripts) { new vm.Script(script); ++scripts; }
}
console.log(JSON.stringify({assertions:checks, parsed_inline_scripts:scripts, marker_cases:markers.length, rendered_templates:renders.length, limits:'Legacy markers evaluated where present; actual rendered inline scripts parsed only. No Google objects/provider/network/DOM/geolocation/AJAX/auth/browser/permissions/security acceptance.'}));
