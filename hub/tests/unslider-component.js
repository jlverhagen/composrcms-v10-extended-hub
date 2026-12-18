'use strict';
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const root = process.argv[2], renderedPath = process.argv[3];
let checks = 0;
function ck(v, s) { ++checks; assert.ok(v, s); }
// Rendered native Tempcode initializer, synthetic load/jQuery adapters only.
if (renderedPath) {
  const rows = JSON.parse(fs.readFileSync(renderedPath, 'utf8'));
  for (const row of rows) {
    let options, selector;
    const handlers = [];
    const sliders = {unslider(o) { options = o; return this; }, on(name, fn) { handlers.push([name, fn]); return this; }, prev() { return this; }, next() { return this; }};
    const slider = {id: row.parameters.SLIDER_ID};
    const document = {currentScript: {previousElementSibling: row.parameters.WIDTH ? {firstElementChild: slider} : slider}, getElementById() { return slider; }};
    vm.runInNewContext(row.javascript, {window: {}, document, add_event_listener_abstract(w, name, fn) { assert.strictEqual(name, 'load'); fn(); }, $(s) { selector = s; return sliders; }});
    const p = row.parameters;
    ck(selector === slider, 'initializer selector');
    ck(options.fluid === (p.FLUID === true || p.FLUID === '1') && options.dots === (p.BUTTONS === true || p.BUTTONS === '1'), 'initializer booleans');
    ck(options.delay === (p.DELAY === '' ? false : Number(p.DELAY)), 'delay contract');
    ck(options.speed === Number(p.SPEED), 'speed contract');
    ck(options.keys === (p.KEYPRESSES === true || p.KEYPRESSES === '1'), 'keyboard option');
    ck(p.HEIGHT === '' ? !('balanceheight' in options) : options.balanceheight === false, 'explicit height option');
    ck(handlers.length === 0, 'only plugin binds swipes');
  }
  console.log(JSON.stringify({rendered_initializers: rows.length, assertions: checks, limits: 'Rendered actual Core template JavaScript with synthetic load/jQuery only; no browser, DOM, page or gesture acceptance.'}));
  process.exit(0);
}
// Load the unmodified bundled plugin IIFE; gesture modules are syntax-checked separately.
const bundled = fs.readFileSync(root + '/themes/default/javascript_custom/unslider.js', 'utf8');
const start = bundled.indexOf('(function($, f) {');
ck(start >= 0, 'bundled plugin boundary');
let timers = [], cleared = [], documentNode = {};
class Q {
  constructor(items, kind = '') { Object.assign(this, items); this.items = items; this.length = items.length; this.kind = kind; }
  each(fn) { this.items.forEach((v, i) => fn.call(v, i)); return this; }
  find(s) { if (s === '>ul') return new Q([this.items[0].ul]); if (s === '>li') return new Q(this.items[0].slides); return new Q([]); }
  outerWidth() { return this.length ? 600 : 0; } outerHeight() { return this.length ? 200 : 0; }
  css(o) { for (const x of this.items) x.css = Object.assign(x.css || {}, o); return this; }
  first() { return this.eq(0); } eq(i) { const index = i < 0 ? this.length + i : i; return new Q(index >= 0 && index < this.length ? [this.items[index]] : []); }
  on(names, fn) { for (const x of this.items) (x.events ||= []).push([names, fn]); return this; }
  add(q) { return new Q(this.items.concat(q.items)); }
  not(q) { return new Q(this.items.filter(x => !q.items.includes(x))); }
  attr(o) { this.items.forEach(x => Object.assign(x, o)); return this; }
  removeAttr(names) { this.items.forEach(x => names.split(' ').forEach(n => delete x[n])); return this; }
  queue() { return []; } addClass() { return this; } siblings() { return this; } removeClass() { return this; }
  animate(o, speed, fn) { this.css(o); if (fn) fn(); return this; }
  data(k, value) { const x = this.items[0]; x.data ||= {}; if (arguments.length === 2) { x.data[k] = value; return this; } return x.data[k]; }
}
function $(x) { return x instanceof Q ? x : new Q([x]); }
$.each = (xs, fn) => xs.forEach((x,i) => fn(i,x)); $.fn = Q.prototype; $.extend = Object.assign; $.event = {special: {swipe: {}}}; $.isFunction = x => typeof x === 'function';
const context = {jQuery: $, document: documentNode, window: {}, setTimeout(fn) { timers.push(fn); return timers.length; }, clearTimeout() {}, setInterval(fn) { timers.push(fn); return timers.length; }, clearInterval(id) { cleared.push(id); return undefined; }};
vm.runInNewContext(bundled.slice(start), context);
for (const count of [1, 3]) {
  const node = () => ({getAttribute() { return null; }, addEventListener() {}});
  const el = Object.assign(node(), {ul: Object.assign(node(), {slides: Array.from({length: count}, node)})});
  const q = $(el); q.unslider({fluid: false, dots: false, delay: false, keys: false});
  const instance = q.data(q.data('key'));
  ck(instance.i === 0 && instance.li.length === count, 'actual plugin initializes stored instance');
  instance.next(); ck(instance.i === (count === 1 ? 0 : 1), 'next and loop');
  instance.prev(); ck(instance.i === 0, 'previous');
  instance.prev(); ck(instance.i === count - 1, 'negative index loop');
  instance.to(count); ck(instance.i === 0, 'upper bound loop');
  ck(instance.li[0]['aria-hidden'] === undefined && (count === 1 || instance.li[1]['aria-hidden'] === 'true'), 'only current slide accessible');
  instance.o.delay = 3000;
  instance.play(); ck((typeof instance.t === 'number') === (count > 1), 'autoplay requires multiple slides');
  instance.stop(); ck(cleared.length > 0 && instance.t === undefined, 'timer cleanup called');
}
console.log(JSON.stringify({assertions: checks, fixtures: 2, limits: 'Unmodified bundled plugin IIFE only, synthetic jQuery/DOM/animation/timer adapters. Gesture modules syntax-checked but not executed. No browser/layout/real events/timing/media/security acceptance; #229.'}));
