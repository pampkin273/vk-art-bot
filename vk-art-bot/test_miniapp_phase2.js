/**
 * DHA'T'ELLE MINI APP — PHASE 2 VERIFICATION TEST SUITE
 * Tests:
 * 1. Multi-lot builder fixes (BUG-05, BUG-06, BUG-07)
 * 2. Storefront subscription access & market prioritization
 * 3. Server-backed storefront access and administration
 * 4. Admin panel access control, tariff configuration & manual grant/revoke
 */

const fs = require('fs');
const path = require('path');
const vm = require('vm');

console.log('====================================================');
console.log('🚀 RUNNING MINI APP PHASE 2 VERIFICATION SUITE');
console.log('====================================================\n');

// 1. Mock Browser Environment
const localStorageData = {};
const mockLocalStorage = {
  getItem: (key) => localStorageData[key] || null,
  setItem: (key, val) => { localStorageData[key] = String(val); },
  removeItem: (key) => { delete localStorageData[key]; },
  clear: () => { Object.keys(localStorageData).forEach(k => delete localStorageData[k]); }
};

class MockElement {
  constructor(id = '', tag = 'div') {
    this.id = id;
    this.tagName = tag.toUpperCase();
    this.className = '';
    this.classList = {
      _classes: new Set(),
      add: (...cls) => cls.forEach(c => this.classList._classes.add(c)),
      remove: (...cls) => cls.forEach(c => this.classList._classes.delete(c)),
      toggle: (cls, force) => {
        if (force === undefined) {
          if (this.classList._classes.has(cls)) this.classList._classes.delete(cls);
          else this.classList._classes.add(cls);
        } else if (force) {
          this.classList._classes.add(cls);
        } else {
          this.classList._classes.delete(cls);
        }
      },
      contains: (cls) => this.classList._classes.has(cls)
    };
    this.style = {};
    this.dataset = {};
    this._value = '';
    this._innerHTML = '';
    this._textContent = '';
    this.children = [];
    this.parentNode = null;
  }

  get value() { return this._value; }
  set value(v) { this._value = String(v); }

  get textContent() { return this._textContent || this._innerHTML.replace(/<[^>]*>/g, '').trim(); }
  set textContent(v) { this._textContent = String(v); }

  get innerHTML() { return this._innerHTML; }
  set innerHTML(v) {
    this._innerHTML = String(v);
    this.children = [];
  }

  addEventListener(event, fn) {}
  remove() {
    if (this.parentNode) {
      this.parentNode.children = this.parentNode.children.filter(c => c !== this);
    }
    delete mockElements[this.id];
  }

  insertAdjacentHTML(position, html) {
    this._innerHTML += html;
    
    // Specifically handle lot-builder cards
    const rowMatch = html.match(/id=["']row-(\d+)["']/);
    if (rowMatch) {
      const rowId = rowMatch[1];
      const card = new MockElement(`row-${rowId}`);
      card.classList.add('lot-builder-card');
      card.parentNode = this;

      const header = new MockElement('', 'div');
      header.classList.add('builder-header');
      header.parentNode = card;

      const badge = new MockElement('', 'span');
      badge.classList.add('card-num-badge');
      badge.textContent = `ПРЕДМЕТ #${this.children.length + 1}`;
      badge.parentNode = header;
      header.children.push(badge);

      const removeBtn = new MockElement('', 'button');
      removeBtn.classList.add('remove-row-btn');
      removeBtn.parentNode = header;
      header.children.push(removeBtn);

      const titleInput = new MockElement('', 'input');
      titleInput.classList.add('row-title');
      titleInput.value = 'Катана Солнца +15';
      titleInput.parentNode = card;

      const catSelect = new MockElement('', 'select');
      catSelect.classList.add('row-cat');
      catSelect.value = 'weapon';
      catSelect.parentNode = card;

      const coresInput = new MockElement('', 'input');
      coresInput.classList.add('row-cores');
      coresInput.value = '45000';
      coresInput.parentNode = card;

      const rndInput = new MockElement('', 'input');
      rndInput.classList.add('row-rnd');
      rndInput.value = '200';
      rndInput.parentNode = card;

      card.children = [header, titleInput, catSelect, coresInput, rndInput];
      this.children.push(card);
      mockElements[`row-${rowId}`] = card;
    }
  }

  querySelector(sel) {
    if (sel.startsWith('#')) return mockElements[sel.slice(1)] || null;
    if (sel.startsWith('.')) {
      const cls = sel.slice(1);
      const search = (el) => {
        if (el.classList && el.classList.contains(cls)) return el;
        for (const ch of el.children) {
          const res = search(ch);
          if (res) return res;
        }
        return null;
      };
      return search(this);
    }
    return null;
  }

  querySelectorAll(sel) {
    const res = [];
    const search = (el) => {
      if (sel.startsWith('.')) {
        if (el.classList && el.classList.contains(sel.slice(1))) res.push(el);
      }
      el.children.forEach(search);
    };
    search(this);
    return res;
  }
}

const mockElements = {
  'lots-builder-list': new MockElement('lots-builder-list'),
  'lot-modal': new MockElement('lot-modal'),
  'market-list': new MockElement('market-list'),
  'market-search': new MockElement('market-search'),
  'seller-global-contact': new MockElement('seller-global-contact'),
  'player-nick': new MockElement('player-nick'),
  'my-lots-count': new MockElement('my-lots-count'),
  'rent-store-modal': new MockElement('rent-store-modal'),
  'rent-log-input': new MockElement('rent-log-input'),
  'rent-days-label': new MockElement('rent-days-label'),
  'rent-cores-val': new MockElement('rent-cores-val'),
  'rent-rnd-val': new MockElement('rent-rnd-val'),
  'rent-recipient-label': new MockElement('rent-recipient-label'),
  'tab-admin': new MockElement('tab-admin'),
  'nav-admin': new MockElement('nav-admin'),
  'cfg-cores-price': new MockElement('cfg-cores-price'),
  'cfg-rnd-price': new MockElement('cfg-rnd-price'),
  'cfg-rent-days': new MockElement('cfg-rent-days'),
  'cfg-recipient-name': new MockElement('cfg-recipient-name'),
  'new-admin-input': new MockElement('new-admin-input'),
  'admins-list-container': new MockElement('admins-list-container'),
  'manual-store-user': new MockElement('manual-store-user'),
  'active-stores-list': new MockElement('active-stores-list'),
  'active-stores-count': new MockElement('active-stores-count'),
  'market-store-action-box': new MockElement('market-store-action-box'),
  'user-orders-list': new MockElement('user-orders-list'),
  'user-orders-count': new MockElement('user-orders-count'),
  'order-desc': new MockElement('order-desc'),
  'order-references': new MockElement('order-references'),
  'clear-orders-btn': new MockElement('clear-orders-btn'),
  'pixel-toast': new MockElement('pixel-toast'),
  'toast-message': new MockElement('toast-message'),
  'toast-icon': new MockElement('toast-icon'),
  'admin-proposals-badge': new MockElement('admin-proposals-badge'),
  'proposals-container': new MockElement('proposals-container'),
  'proposals-count': new MockElement('proposals-count'),
  'proposals-count-badge': new MockElement('proposals-count-badge'),
  'total-oracle-count': new MockElement('total-oracle-count'),
  'suggest-modal': new MockElement('suggest-modal'),
  'suggest-author': new MockElement('suggest-author'),
  'suggest-text': new MockElement('suggest-text'),
  'oracle-text': new MockElement('oracle-text'),
  'altar-btn': new MockElement('altar-btn'),
  'altar-rank-badge': new MockElement('altar-rank-badge'),
  'altar-clicks-count': new MockElement('altar-clicks-count')
};

const ownerId = 208825850;
const tariff = { coresPrice: 27000, rndPrice: 1000, rentDays: 30 };
const contacts = [ownerId];
const subscriptions = [{ userId: ownerId, expiresAt: null }];
const proposals = [];
const phrases = [];
const adminCalls = [];
const processedStorefrontRequests = new Set();
const artRequests = [];
const savedArtOrders = new Map();
let signedUser = ownerId;
let loseStorefrontReply = false;
let loseArtReply = false;

function mockApi(path, { method = 'GET', body } = {}) {
  const role = signedUser === ownerId ? 'owner' : contacts.includes(signedUser) ? 'admin' : 'player';
  if (path === '/api/viewer') return { userId: signedUser, role };
  if (path === '/api/orders') {
    if (method === 'POST') {
      artRequests.push(body);
      if (!savedArtOrders.has(body.requestId)) {
        savedArtOrders.set(body.requestId, {
          orderId: '0123abcd0123456789abcdef01234567', race: body.race, style: body.style,
          status: 'queued', label: 'Отправляем художникам'
        });
      }
      if (loseArtReply) {
        loseArtReply = false;
        throw new Error('Ответ потерян');
      }
      return { orderId: savedArtOrders.get(body.requestId).orderId };
    }
    return { items: [...savedArtOrders.values()], tariff: { price: 500, label: 'Стандартный тариф' } };
  }
  if (path === '/api/oracle') {
    if (method === 'POST') {
      proposals.push({ id: proposals.length + 1, date: 'Сегодня', ...body });
      return { ok: true };
    }
    return { phrases: [...phrases] };
  }
  if (path.startsWith('/api/admin/')) {
    if (role === 'player') throw Object.assign(new Error('Forbidden'), { status: 403 });
    adminCalls.push({ path, body });
    if (path.endsWith('/roles') && body.userId !== ownerId) {
      if (body.enabled) contacts.push(body.userId);
      else contacts.splice(contacts.indexOf(body.userId), 1);
    }
    if (path.endsWith('/storefronts') && !processedStorefrontRequests.has(body.requestId)) {
      processedStorefrontRequests.add(body.requestId);
      const index = subscriptions.findIndex(sub => sub.userId === body.userId);
      if (body.action === 'grant') subscriptions.push({ userId: body.userId, expiresAt: Date.now() + 86400000 });
      else if (index >= 0) subscriptions.splice(index, 1);
      if (loseStorefrontReply) {
        loseStorefrontReply = false;
        throw new Error('Ответ потерян');
      }
    }
    if (path.endsWith('/oracle')) {
      const index = proposals.findIndex(item => item.id === body.proposalId);
      if (body.action === 'accepted') phrases.push(proposals[index].text);
      proposals.splice(index, 1);
    }
    if (path.endsWith('/expired')) return { removed: 1 };
  }
  const state = { tariff, contactIds: [...contacts], subscriptions: subscriptions.map(sub => ({ ...sub })) };
  if (path === '/api/storefronts') return state;
  return { ...state, ownerId, proposals: [...proposals] };
}


const context = {
  MarketClient: class {
    get userId() { return signedUser; }
    async apiRequest(path, options) { return mockApi(path, options); }
    async publish(seller, lots) {
      return { revision: 1, items: lots.map((lot, index) => ({ ...lot, id: index + 1, seller, sellerId: 0 })) };
    }
  },
  URLSearchParams: global.URLSearchParams,
  window: {
    location: { search: '', hostname: 'localhost' },
    AudioContext: function() {
      return {
        createOscillator: () => ({ connect: () => {}, start: () => {}, stop: () => {}, frequency: { setValueAtTime: () => {}, exponentialRampToValueAtTime: () => {} } }),
        createGain: () => ({ connect: () => {}, gain: { setValueAtTime: () => {}, exponentialRampToValueAtTime: () => {} } }),
        destination: {},
        currentTime: 0
      };
    }
  },
  document: {
    getElementById: (id) => mockElements[id] || null,
    querySelector: (sel) => {
      if (sel.startsWith('#')) return mockElements[sel.slice(1)] || null;
      return new MockElement();
    },
    querySelectorAll: (sel) => {
      if (sel.includes('.lot-builder-card')) {
        return mockElements['lots-builder-list'].children;
      }
      return [];
    },
    addEventListener: () => {}
  },
  localStorage: mockLocalStorage,
  sessionStorage: mockLocalStorage,
  crypto: require('node:crypto').webcrypto,
  setTimeout: (fn) => fn(),
  clearTimeout: () => {},
  console: console
};

vm.createContext(context);
const appJsCode = fs.readFileSync(path.join(__dirname, 'miniapp', 'app.js'), 'utf-8');
vm.runInContext(appJsCode, context);

function evalIn(expr) {
  return vm.runInContext(expr, context);
}

let passCount = 0;
let failCount = 0;

function assert(desc, condition) {
  if (condition) {
    console.log(`  ✅ PASS: ${desc}`);
    passCount++;
  } else {
    console.error(`  ❌ FAIL: ${desc}`);
    failCount++;
  }
}

// ==========================================
// TEST SUITE 1: LOT BUILDER BUGS
// ==========================================
async function runTests() {
console.log('--- TEST SUITE 1: Multi-Lot Builder Fixes ---');

// Test 1.1: Container clearing on openCreateLotModal (BUG-05)
mockElements['lots-builder-list'].innerHTML = '<div class="lot-builder-card" id="row-999">STUCK ROW</div>';
evalIn('lotBuilderRows = [999];');
evalIn('openCreateLotModal();');

assert(
  'BUG-05 Fix: openCreateLotModal clears old DOM cards from #lots-builder-list',
  !mockElements['lots-builder-list'].innerHTML.includes('STUCK ROW') &&
  evalIn('lotBuilderRows.length') === 1
);

// Test 1.2: Add rows & check that multiple rows can be removed (BUG-06)
evalIn('addLotRow();');
evalIn('addLotRow();');
assert(
  'BUG-06 Fix: When multiple rows exist (3), all 3 rows are tracked in lotBuilderRows',
  evalIn('lotBuilderRows.length') === 3
);

// Test 1.3: Removing row 1
const firstRowId = evalIn('lotBuilderRows[0]');
evalIn(`removeLotRow(${firstRowId});`);
assert(
  'BUG-06 Fix: Row 1 can be successfully removed from builder',
  !evalIn('lotBuilderRows').includes(firstRowId) && evalIn('lotBuilderRows.length') === 2
);

// Test 1.4: publishAllLots clears form and resets builder (BUG-07)
const lotsBefore = evalIn('marketItems.length');
await evalIn('publishAllLots();');
assert(
  'BUG-07 Fix: publishAllLots adds items, resets builder rows, and closes modal',
  evalIn('marketItems.length') > lotsBefore &&
  evalIn('lotBuilderRows.length') === 0 &&
  mockElements['lot-modal'].classList.contains('hidden')
);

// ==========================================
// TEST SUITE 2: STOREFRONT SUBSCRIPTION
// ==========================================
console.log('\n--- TEST SUITE 2: Storefront Subscription & Access ---');

await evalIn('syncRemoteSubscriptions()');
assert('Owner subscription comes from server', evalIn('hasStorefrontSubscription(208825850)'));
assert('Nickname alone does not grant a storefront', !evalIn('hasStorefrontSubscription("geek_mann")'));

// Test 2.3: openMyStorefront behavior for unsubscribed user
evalIn('applyUserIdentity(99999999, "unsub_player");');
evalIn('openMyStorefront();');
assert(
  'Unsubscribed user calling openMyStorefront triggers #rent-store-modal',
  !mockElements['rent-store-modal'].classList.contains('hidden')
);

// Reset modal
evalIn('closeRentStoreModal();');
assert(
  'closeRentStoreModal hides the rent modal',
  mockElements['rent-store-modal'].classList.contains('hidden')
);

// ==========================================
// TEST SUITE 3: STOREFRONT SUBSCRIPTION PERSISTENCE
// ==========================================
console.log('\n--- TEST SUITE 3: Storefront Subscription Storage ---');

localStorageData.dhatelle_store_subscriptions = JSON.stringify([{ userId: 12345678, expiresAt: null }]);
assert('A local subscription is ignored', !evalIn('hasStorefrontSubscription(12345678)'));
subscriptions.push({ userId: 12345678, expiresAt: Date.now() + 86400000 });
await evalIn('syncRemoteSubscriptions()');
assert('A server subscription is applied', evalIn('hasStorefrontSubscription(12345678)'));

// ==========================================
// TEST SUITE 4: MARKET PRIORITIZATION
// ==========================================
console.log('\n--- TEST SUITE 4: Market VIP Prioritization ---');

// Populate market with 2 items: 1 unsubscribed, 1 subscribed (test_payer has active sub!)
evalIn(`
marketItems = [
  {
    id: 3,
    sellerId: 888,
    title: 'Обычный Меч Новичка',
    category: 'weapon',
    seller: 'random_player_unsub',
    sellerContact: '@random_player_unsub',
    priceCores: '500 🔮',
    date: 'Вчера'
  },
  {
    id: 2,
    sellerId: 12345678,
    title: 'Катана Тьмы +15 VIP',
    category: 'weapon',
    seller: 'test_payer',
    sellerContact: '@test_payer',
    priceCores: '90000 🔮',
    date: 'Сегодня'
  }
];
renderMarketList();
`);

const marketHtml = mockElements['market-list'].innerHTML;

// Find indexes of items in generated HTML
const vipItemPos = marketHtml.indexOf('Катана Тьмы +15 VIP');
const regularItemPos = marketHtml.indexOf('Обычный Меч Новичка');

assert(
  'VIP Priority: Subscribed storefront lot appears BEFORE unsubscribed lot on the market',
  vipItemPos >= 0 && regularItemPos >= 0 && vipItemPos < regularItemPos
);

// Card markup checks
const vipCard = evalIn('renderItemCard(marketItems.find(i => i.id === 2), false)');
const regCard = evalIn('renderItemCard(marketItems.find(i => i.id === 3), false)');

assert(
  'VIP lot card contains 🔥 В ЛАВКЕ badge and 🏪 В лавку button',
  vipCard.includes('vip-store-badge') && vipCard.includes('store-btn')
);

assert(
  'Unsubscribed lot card DOES NOT have 🏪 В лавку button (direct trade only)',
  !regCard.includes('store-btn') && !regCard.includes('vip-store-badge')
);

// ==========================================
// TEST SUITE 5: ADMIN PANEL ACCESS & MANAGEMENT
// ==========================================
console.log('\n--- TEST SUITE 5: Admin Panel & Settings ---');

signedUser = 99999999;
localStorageData.dhatelle_admin_users = JSON.stringify([signedUser]);
await evalIn('refreshViewer()');
assert('Local admin permissions cannot open the panel', !evalIn('isUserAdmin(99999999)'));
assert('Mutation is blocked in the UI for a regular player', !await evalIn('changeStorefront("grant", 555)'));

signedUser = ownerId;
await evalIn('refreshViewer()');
assert('Owner role comes from verified server response', evalIn('isUserAdmin(208825850)'));
mockElements['new-admin-input'].value = 'https://vk.ru/id777888';
await evalIn('addAdminUser();');
assert('Admin grant is sent to the server by VK ID', contacts.includes(777888));

mockElements['manual-store-user'].value = '@id555';
loseStorefrontReply = true;
await evalIn('grantManualStorefront();');
assert('Lost confirmation preserves the form', mockElements['manual-store-user'].value === '@id555');
await evalIn('grantManualStorefront();');
const grants = adminCalls.filter(call => call.path.endsWith('/storefronts'));
assert('Retry uses the same server request identifier', grants[0].body.requestId === grants[1].body.requestId);
assert('Server confirmation refreshes the storefront', evalIn('hasStorefrontSubscription(555)'));
await evalIn('revokeStorefront(555);');
assert('Revocation refreshes the shared storefront view', !evalIn('hasStorefrontSubscription(555)'));

// ==========================================
// TEST SUITE 6: USER ORDERS & DYNAMIC MARKET BUTTON & ADMIN ACTIONS
// ==========================================
console.log('\n--- TEST SUITE 6: User Orders & Dynamic Controls ---');

// Direct submission survives a lost acknowledgement and renders only server status.
localStorageData.dhatelle_user_orders = JSON.stringify([{ order_id: 'ord_123' }]);
mockElements['order-desc'].value = 'Тестовый персонаж стоит среди снежных гор в серебряных доспехах.';
mockElements['order-references'].value = 'https://vk.ru/photo123_456';
loseArtReply = true;
await evalIn('submitArtOrder()');
assert('A lost order response preserves the form', mockElements['order-desc'].value.length >= 50);
await evalIn('submitArtOrder()');
assert('The same request ID is reused on retry',
  artRequests.length === 2 && artRequests[0].requestId === artRequests[1].requestId && savedArtOrders.size === 1);
assert('The server order ID and pending status appear in the app',
  /0123abcd.*Отправляем художникам/s.test(mockElements['user-orders-list'].innerHTML));
assert('The accepted form is cleared', mockElements['order-desc'].value === '');
evalIn('removeUserOrder("ord_123")');
assert('Deleting an old draft preserves the server order',
  evalIn('loadUserOrders().length') === 0 && mockElements['user-orders-count'].textContent === '1');

// Test 6.2: Dynamic Market Button (Rent vs My Storefront)
// Unsubscribed user:
evalIn(`
  currentUserId = 1234567;
  viewer = {userId: 1234567, role: 'player'};
  currentUserName = 'UnsubscribedPlayer';
  updateMarketStoreActionButton();
`);
let btnHtml = mockElements['market-store-action-box'].innerHTML;
assert(
  'Unsubscribed user sees ONLY "🔥 Аренда лавки" button',
  btnHtml.includes('Аренда лавки') && !btnHtml.includes('МОЯ ЛАВКА')
);

// Subscribed user:
await evalIn('refreshViewer()');
evalIn(`
  currentUserId = 208825850;
  currentUserName = 'geek_mann';
  updateMarketStoreActionButton();
`);
btnHtml = mockElements['market-store-action-box'].innerHTML;
assert(
  'Subscribed user (geek_mann) sees ONLY "🏪 МОЯ ЛАВКА" button',
  btnHtml.includes('МОЯ ЛАВКА') && !btnHtml.includes('Аренда лавки')
);

await evalIn('cleanExpiredSubscriptions()');
assert('Expired cleanup is performed by the server', adminCalls.at(-1).path.endsWith('/expired'));

// ==========================================
// TEST SUITE 7: ALTAR PROPOSALS IN ADMIN TAB
// ==========================================
console.log('\n--- TEST SUITE 7: Altar Proposals in Admin Tab ---');

mockElements['suggest-author'].value = 'Тазир';
mockElements['suggest-text'].value = 'Знамение: удача ждет того, кто не боится Бездны!';
await evalIn('submitOracleProposal()');
assert('Proposal is submitted to the server', proposals.length === 1 && proposals[0].author === 'Тазир');
const badge = mockElements['admin-proposals-badge'];
assert('Confirmed queue renders in the admin panel', badge.textContent === '1' && !badge.classList.contains('hidden'));
const propId = proposals[0].id;
await evalIn('acceptProposal(' + propId + ')');
assert('Approval updates the queue and phrases from the server',
  evalIn('oracleProposals.length') === 0 && evalIn('oracleMessages').includes(phrases[0]));
mockElements['suggest-text'].value = 'Новая неподходящая фраза';
await evalIn('submitOracleProposal()');
await evalIn('rejectProposal(' + proposals[0].id + ')');
assert('Rejected phrase stays out of the public Altar', evalIn('oracleProposals.length') === 0 && phrases.length === 1);

// ==========================================
// SUMMARY
// ==========================================
console.log('\n====================================================');
console.log(`TEST RESULTS: ${passCount} PASSED, ${failCount} FAILED`);
console.log('====================================================');

if (failCount > 0) {
  process.exit(1);
} else {
  process.exit(0);
}
}

runTests().catch(error => {
  console.error(error);
  process.exit(1);
});
