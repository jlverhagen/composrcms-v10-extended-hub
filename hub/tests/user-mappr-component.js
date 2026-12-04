'use strict';
const fs = require('fs'), vm = require('vm'), assert = require('assert');
const folder = process.argv[2]; let checks = 0, scripts = 0;
const ck = (v, s) => { ++checks; assert.ok(v, s); };
for (const row of JSON.parse(fs.readFileSync(folder+'/markers.json','utf8'))) {
  const context = {}; vm.runInNewContext(row.data, context);
  ck(context.data.length === row.count, 'marker count after filtering/reindexing');
  for (const marker of context.data) ck(marker.length === 4 && marker[0] === 'Fixture' && Number.isFinite(marker[1]) && Number.isFinite(marker[2]), 'native numeric marker data');
}
for (const row of JSON.parse(fs.readFileSync(folder+'/rendered-scripts.json','utf8'))) {
  ck(row.scripts.length === 2, 'two inline template scripts');
  for (const script of row.scripts) { new vm.Script(script); ++scripts; }
}
console.log(JSON.stringify({assertions:checks, parsed_inline_scripts:scripts, marker_cases:13, rendered_templates:18, limits:'Native PHP-generated marker data evaluated; actual rendered inline scripts parsed only. No Google objects/provider/network/DOM/geolocation/AJAX/auth/browser/permissions/security acceptance.'}));
