const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const catalogPath = '/api/admin/product-catalog';
const script = fs.readFileSync(path.join(__dirname, '../product-catalog.js'), 'utf8');
const edition = id => ({id, name: id, product_id:'p'});
const catalog = editionIDs => ({
  products:[{id:'p',name:'产品'}], editions:[edition('basic'),edition('pro')], edition_ids:editionIDs,
});
const json = (body, status = 200) => ({ok:status < 400, json:async () => body});

class Element {
  constructor() { this.children = []; this.listeners = {}; this.value = ''; }
  append(...children) { this.children.push(...children); }
  appendChild(child) { this.append(child); }
  replaceChildren(...children) { this.children = children; }
  addEventListener(event, listener) { this.listeners[event] = listener; }
  emit(event) { return this.listeners[event]?.({preventDefault() {}}); }
}

function page() {
  const elements = Object.fromEntries([
    'catalogStatus', 'catalogKnowledgeId', 'editionChecks', 'saveScope', 'catalogOrderId', 'orderEdition',
    'saveOrder', 'orderInfo', 'editionProduct', 'productForm', 'editionForm', 'orderForm',
    'readOrder', 'knowledgeForm', 'readScope',
  ].map(id => [id, new Element()]));
  elements.catalogStatus.textContent = '正在加载…';
  const input = elements.catalogKnowledgeId;
  const checks = elements.editionChecks;
  const legend = new Element();
  checks.querySelector = () => legend;
  checks.querySelectorAll = () => checks.children.flatMap(row => row.children).filter(item => item.checked);
  elements.knowledgeForm.querySelector = () => elements.saveScope;

  const writes = [], pending = new Map();
  vm.runInNewContext(script, {
    Option: class Option {},
    FormData: class FormData {
      *[Symbol.iterator]() { yield ['knowledge_id', input.value]; }
    },
    AbortSignal,
    localStorage:{getItem:() => 'test-token'},
    document:{getElementById:id => elements[id], createElement:() => new Element(), createTextNode:text => text},
    fetch: async (url, options) => {
      if (url === catalogPath) return json(catalog([]));
      if (url.startsWith(catalogPath + '?knowledge_id=')) {
        return new Promise(resolve => pending.set(url.split('=')[1], resolve));
      }
      if (url === catalogPath + '/knowledge' && options.method === 'PUT') {
        writes.push(JSON.parse(options.body));
        return json({ok:true});
      }
      throw new Error('Unexpected request: ' + url);
    },
  });
  return {
    elements, writes,
    read(id) {
      input.value = id;
      input.emit('input');
      return elements.readScope.emit('click');
    },
    resolve(id, data, status) { pending.get(id)(json(data,status)); },
  };
}

test('late earlier scope cannot supply editions for a different knowledge record', async () => {
  const {elements, writes, read, resolve} = page();
  const older = read('k-older');
  const current = read('k-current');
  resolve('k-current', catalog(['pro']));
  await current;
  resolve('k-older', catalog(['basic']));
  await older;

  await elements.knowledgeForm.emit('submit');
  assert.deepEqual(writes, [{knowledge_id:'k-current', edition_ids:['pro']}]);
});

test('late error for the previous scope does not replace the current scope status', async () => {
  const {elements, read, resolve} = page();
  const older = read('k-older');
  const current = read('k-current');
  resolve('k-current', catalog(['pro']));
  await current;
  resolve('k-older', {detail:'旧请求失败'}, 503);
  await older;

  assert.equal(elements.catalogStatus.textContent, '已读取资料范围');
  assert.equal(elements.saveScope.disabled, false);
});

test('editing the ID while scope is loading keeps the form disabled until a new read', async () => {
  const {elements, writes, read, resolve} = page();
  const loading = read('k-older');
  elements.catalogKnowledgeId.value = 'k-current';
  elements.catalogKnowledgeId.emit('input');
  resolve('k-older', catalog(['basic']));
  await loading;
  await elements.knowledgeForm.emit('submit');

  assert.deepEqual(writes, []);
  assert.equal(elements.saveScope.disabled, true);
  assert.notEqual(elements.catalogStatus.textContent, '已读取资料范围');
});

test('successful initial catalog load clears the loading message', async () => {
  const {elements} = page();
  await new Promise(setImmediate);
  assert.equal(elements.catalogStatus.textContent, '');
});
