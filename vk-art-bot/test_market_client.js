const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { webcrypto } = require('node:crypto');
const test = require('node:test');

const clientSource = fs.readFileSync(path.join(__dirname, 'miniapp/market-client.js'), 'utf8');
const appSource = fs.readFileSync(path.join(__dirname, 'miniapp/app.js'), 'utf8');

function storage(initial = {}) {
  const values = new Map(Object.entries(initial));
  return {
    getItem: key => values.get(key) || null,
    setItem: (key, value) => values.set(key, String(value)),
    removeItem: key => values.delete(key)
  };
}

function server() {
  let items = [];
  let revision = 0;
  const publications = new Set();
  const requests = [];
  let failNext = false;
  let loseResponse = false;
  return {
    requests,
    fail() { failNext = true; },
    loseNextResponse() { loseResponse = true; },
    async fetch(url, options) {
      requests.push({ url, ...options });
      if (failNext) {
        failNext = false;
        throw new TypeError('offline');
      }
      if (options.method === 'POST') {
        const payload = JSON.parse(options.body);
        const userId = Number(new URLSearchParams(options.headers.Authorization.slice(3)).get('vk_user_id'));
        const key = userId + ':' + payload.requestId;
        if (!publications.has(key)) {
          publications.add(key);
          items.push(...payload.lots.map(lot => ({
            ...lot, id: items.length + 1, sellerId: userId,
            seller: payload.seller, sellerContact: '@id' + userId, date: '2026-12-09'
          })));
          revision++;
        }
      }
      if (options.method === 'DELETE') {
        items = items.filter(item => item.id !== Number(url.split('/').pop()));
        revision++;
      }
      if (loseResponse) {
        loseResponse = false;
        throw new TypeError('response lost after commit');
      }
      return { ok: true, json: async () => JSON.parse(JSON.stringify({ items, revision })) };
    }
  };
}

function browser(backend, userId, local = storage(), loadApp = false) {
  const elements = new Map();
  function element(id) {
    if (!elements.has(id)) {
      const classes = new Set();
      elements.set(id, {
        id, value: '', textContent: '', innerHTML: 'draft', style: {},
        classList: {
          add: name => classes.add(name), remove: name => classes.delete(name),
          contains: name => classes.has(name),
          toggle: (name, enabled) => enabled ? classes.add(name) : classes.delete(name)
        },
        addEventListener() {}
      });
    }
    return elements.get(id);
  }
  const inputs = {
    '.row-title': { value: "Меч O'Brien <legend>" },
    '.row-cat': { value: 'weapon' },
    '.row-cores': { value: '500' },
    '.row-rnd': { value: '' }
  };
  const row = { querySelector: selector => inputs[selector] };
  const listeners = {};
  const context = vm.createContext({
    URLSearchParams, AbortController, TextEncoder, Uint8Array, crypto: webcrypto,
    console, localStorage: local, confirm: () => true,
    setTimeout: (fn, delay) => setTimeout(fn, delay).unref(), clearTimeout,
    setInterval: () => 0,
    fetch: backend.fetch.bind(backend),
    window: { location: { search: '?vk_user_id=' + userId, hostname: 'example.test' }, addEventListener() {} },
    document: {
      hidden: false,
      getElementById: element,
      querySelector: selector => selector.startsWith('meta') ? { content: '' } : null,
      querySelectorAll: selector => selector.includes('#lots-builder-list') ? [row] : [],
      addEventListener: (name, handler) => { listeners[name] = handler; }
    }
  });
  vm.runInContext(clientSource, context);
  if (loadApp) {
    vm.runInContext(appSource, context);
    vm.runInContext(`applyUserIdentity(${userId}, 'Продавец')`, context);
  } else {
    vm.runInContext('const client = new MarketClient({launchParams: window.location.search})', context);
  }
  return {
    eval: code => vm.runInContext(code, context), context, local, element, inputs, listeners
  };
}

test('independent browsers read the same published lot and observe deletion', async () => {
  const backend = server();
  const first = browser(backend, 101);
  const second = browser(backend, 102);
  await first.eval("client.publish('Первый', [{title: 'Меч', category: 'weapon'}])");
  const shared = await second.eval('client.list()');
  assert.equal(shared.items[0].sellerId, 101);
  await first.eval('client.remove(1)');
  assert.equal((await second.eval('client.list()')).items.length, 0);
});

test('native fetch receives the browser global as its receiver', async () => {
  const app = browser(server(), 101);
  app.eval(`
    globalThis.fetch = function () {
      if (this !== globalThis) throw new TypeError('Illegal invocation');
      return Promise.resolve({ok: true, json: async () => ({items: [], revision: 0})});
    };
    const nativeClient = new MarketClient({launchParams: window.location.search});
  `);
  assert.equal((await app.eval('nativeClient.list()')).revision, 0);
});

test('failed request retains its publication key across browser reload', async () => {
  const backend = server();
  const local = storage();
  const first = browser(backend, 101, local);
  backend.fail();
  await assert.rejects(first.eval("client.publish('Первый', [{title: 'Меч', category: 'weapon'}])"));
  const original = JSON.parse(backend.requests[0].body);
  const reloaded = browser(backend, 101, local);
  await reloaded.eval("client.publish('Первый', [{title: 'Меч', category: 'weapon'}])");
  assert.equal(JSON.parse(backend.requests[1].body).requestId, original.requestId);
  assert.equal((await reloaded.eval('client.list()')).items.length, 1);
});

test('lost acknowledgement after commit can be retried after reload without duplicating lots', async () => {
  const backend = server();
  const local = storage();
  const first = browser(backend, 101, local);
  backend.loseNextResponse();
  await assert.rejects(first.eval("client.publish('Первый', [{title: 'Меч', category: 'weapon'}])"));
  const reloaded = browser(backend, 101, local);
  const snapshot = await reloaded.eval("client.publish('Первый', [{title: 'Меч', category: 'weapon'}])");
  assert.equal(snapshot.items.length, 1);
  assert.equal(JSON.parse(backend.requests[0].body).requestId, JSON.parse(backend.requests[1].body).requestId);
});

test('form clears only after server confirmation and keeps input on failure', async () => {
  const backend = server();
  const app = browser(backend, 101, storage(), true);
  backend.fail();
  await app.eval('publishAllLots()');
  assert.equal(app.eval('marketItems.length'), 0);
  assert.equal(app.element('lots-builder-list').innerHTML, 'draft');
  assert.equal(app.element('publish-lots-btn').disabled, false);

  await app.eval('publishAllLots()');
  assert.equal(app.eval('marketItems.length'), 1);
  assert.equal(app.element('lots-builder-list').innerHTML, '');
  assert.equal(app.eval('marketItems[0].sellerId'), 101);
  assert.match(app.element('market-list').innerHTML, /data-market-action="contact"/);
  assert.doesNotMatch(app.element('market-list').innerHTML, /onclick=/);
  assert.match(app.element('market-list').innerHTML, /O&#039;Brien &lt;legend&gt;/);
});

test('older refresh cannot overwrite publication and failure keeps the shared snapshot', async () => {
  const backend = server();
  const app = browser(backend, 101, storage(), true);
  await app.eval('publishAllLots()');
  app.eval('applyMarketSnapshot({revision: 0, items: []})');
  assert.equal(app.eval('marketItems.length'), 1);
  backend.fail();
  await app.eval('refreshMarket()');
  assert.equal(app.eval('marketItems.length'), 1);
  assert.match(app.element('market-status').textContent, /Нет связи/);
});

test('own lots and storefront use VK ID when sellers have identical names', () => {
  const app = browser(server(), 101, storage(), true);
  app.eval(`applyMarketSnapshot({revision: 2, items: [
    {id: 1, sellerId: 101, seller: 'Продавец', category: 'weapon', title: 'Свой'},
    {id: 2, sellerId: 102, seller: 'Продавец', category: 'weapon', title: 'Чужой'}
  ]}); openStorefront('Продавец', '@id101', '', 101)`);
  assert.match(app.element('storefront-list').innerHTML, /Свой/);
  assert.doesNotMatch(app.element('storefront-list').innerHTML, /Чужой/);
  assert.match(app.eval('renderItemCard(marketItems[0])'), /data-market-action="remove"/);
  assert.doesNotMatch(app.eval('renderItemCard(marketItems[1])'), /data-market-action="remove"/);
});

test('legacy lots are drafts until explicitly imported and other users lots stay local', async () => {
  const legacy = [
    {id: 1, seller: 'Продавец', sellerContact: '@id101', title: 'Старый меч', category: 'weapon'},
    {id: 2, seller: 'Другой', sellerContact: '@id102', title: 'Чужой меч', category: 'weapon'}
  ];
  const local = storage({ dhatelle_market_items: JSON.stringify(legacy) });
  const backend = server();
  const app = browser(backend, 101, local, true);
  await app.eval('refreshMarket()');
  assert.equal(app.eval('marketItems.length'), 0);
  await app.eval('importLegacyMarketLots()');
  assert.equal(app.eval('marketItems.length'), 1);
  assert.equal(app.eval('marketItems[0].title'), 'Старый меч');
  assert.equal(JSON.parse(local.getItem('dhatelle_market_items'))[0].seller, 'Другой');
});

test('legacy migration respects explicit owner IDs when names match', async () => {
  const legacy = [
    {id: 1, seller: 'Продавец', sellerContact: '@id101', title: 'Свой', category: 'weapon'},
    {id: 2, seller: 'Продавец', sellerContact: '@id102', title: 'Чужой контакт', category: 'weapon'},
    {id: 3, seller: 'Продавец', sellerId: 103, title: 'Чужой ID', category: 'weapon'}
  ];
  const local = storage({ dhatelle_market_items: JSON.stringify(legacy) });
  const app = browser(server(), 101, local, true);
  await app.eval('importLegacyMarketLots()');
  assert.equal(app.eval('marketItems.length'), 1);
  assert.equal(app.eval('marketItems[0].title'), 'Свой');
  assert.equal(JSON.parse(local.getItem('dhatelle_market_items')).length, 2);
});
