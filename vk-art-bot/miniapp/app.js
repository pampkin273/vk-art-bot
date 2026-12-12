/* ============================================================
   DHA'T'ELLE — PIXEL MINI APP SCRIPT (V2)
   35+ Altar Prophecies, Equipment Categories, Free Item Names,
   Dual Currency (Ядра 🔮 & РНД 🪙), Multi-lot Builder & Storefronts
   ============================================================ */

// --- 8-BIT RETRO AUDIO SYNTHESIZER ---
let soundEnabled = true;
let audioCtx = null;

function getAudioContext() {
  if (!audioCtx) {
    const AudioContext = window.AudioContext || window.webkitAudioContext;
    if (AudioContext) {
      audioCtx = new AudioContext();
    }
  }
  return audioCtx;
}

function playRetroSound(type) {
  if (!soundEnabled) return;
  try {
    const ctx = getAudioContext();
    if (!ctx) return;
    if (ctx.state === 'suspended') {
      ctx.resume();
    }

    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.connect(gain);
    gain.connect(ctx.destination);

    const now = ctx.currentTime;

    if (type === 'click') {
      osc.type = 'square';
      osc.frequency.setValueAtTime(440, now);
      osc.frequency.exponentialRampToValueAtTime(880, now + 0.05);
      gain.gain.setValueAtTime(0.08, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.05);
      osc.start(now);
      osc.stop(now + 0.05);
    } else if (type === 'tab') {
      osc.type = 'triangle';
      osc.frequency.setValueAtTime(587, now);
      osc.frequency.setValueAtTime(880, now + 0.04);
      gain.gain.setValueAtTime(0.08, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.08);
      osc.start(now);
      osc.stop(now + 0.08);
    } else if (type === 'success') {
      osc.type = 'square';
      osc.frequency.setValueAtTime(523.25, now);
      osc.frequency.setValueAtTime(659.25, now + 0.08);
      osc.frequency.setValueAtTime(783.99, now + 0.16);
      osc.frequency.setValueAtTime(1046.50, now + 0.24);
      gain.gain.setValueAtTime(0.1, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.4);
      osc.start(now);
      osc.stop(now + 0.4);
    } else if (type === 'dark') {
      osc.type = 'sawtooth';
      osc.frequency.setValueAtTime(130, now);
      osc.frequency.exponentialRampToValueAtTime(55, now + 0.45);
      gain.gain.setValueAtTime(0.16, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.5);
      osc.start(now);
      osc.stop(now + 0.5);
    }
  } catch (err) {}
}

// Sound toggle
document.getElementById('sound-toggle')?.addEventListener('click', () => {
  soundEnabled = !soundEnabled;
  const icon = document.getElementById('sound-icon');
  if (icon) {
    icon.textContent = soundEnabled ? '🔊' : '🔇';
  }
  showToast(soundEnabled ? 'Звук включён' : 'Звук выключен', '🔔');
  if (soundEnabled) playRetroSound('click');
});

// --- TAB NAVIGATION ---
function switchTab(tabId) {
  if (tabId === 'tab-admin' && !isUserAdmin(currentUserId)) {
    playRetroSound('click');
    showToast('Доступ запрещен: только для Администратора!', '⛔');
    return;
  }
  playRetroSound('tab');
  
  document.querySelectorAll('.nav-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.tab === tabId);
  });

  document.querySelectorAll('.tab-pane').forEach(pane => {
    pane.classList.toggle('active', pane.id === tabId);
  });

  if (tabId === 'tab-admin') {
    renderAdminPanel();
    void refreshAdminPanel();
  }
  if (tabId === 'tab-market') refreshMarket();
  if (tabId === 'tab-art') void refreshArtOrders();

  const content = document.querySelector('.app-content');
  if (content) content.scrollTop = 0;
}

// --- FORM: RACE, GENDER, STYLE, MOOD TOGGLES ---
function initChoiceButtons() {
  document.querySelectorAll('.pixel-choice-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      playRetroSound('click');
      const groupName = btn.dataset.name;
      document.querySelectorAll(`.pixel-choice-btn[data-name="${groupName}"]`).forEach(sibling => {
        sibling.classList.remove('active');
      });
      btn.classList.add('active');
    });
  });
}

function updateCharCount() {
  const textarea = document.getElementById('order-desc');
  const counter = document.getElementById('desc-counter');
  const hint = document.getElementById('desc-hint');
  if (!textarea || !counter) return;

  const len = textarea.value.trim().length;
  counter.textContent = `${len} / 1000`;

  if (len < 50) {
    counter.style.color = '#ff4455';
    if (hint) hint.textContent = `Осталось ещё минимум ${50 - len} симв.`;
  } else {
    counter.style.color = '#3cd070';
    if (hint) hint.textContent = 'Отличная детализация для художника!';
  }
}

let artOrders = [];
let artTariff = null;
let artOrderStatus = '';
let artOrderRequest = 0;
let artSubmitting = false;
let pendingArtSubmission = null;

async function submitArtOrder() {
  const descInput = document.getElementById('order-desc');
  const referencesInput = document.getElementById('order-references');
  const description = descInput?.value.trim() || '';
  if (description.length < 50 || description.length > 1000) {
    showToast('Опишите персонажа. Нужно от 50 до 1000 символов.', '⚠️');
    descInput?.focus();
    return;
  }
  if (artSubmitting) return;
  if (!marketClient.userId) {
    showToast('Откройте приложение через ВКонтакте.', '⚠️');
    return;
  }

  const choice = (name, fallback) => document.querySelector(`.pixel-choice-btn[data-name="${name}"].active`)?.dataset.val || fallback;
  const order = {
    race: choice('race', 'Человек'),
    gender: choice('gender', 'Мужской'),
    style: choice('style', 'Аниме'),
    mood: choice('mood', 'Мрачное/Дарк'),
    description,
    referenceLinks: (referencesInput?.value || '').split(/\r?\n/).map(link => link.trim()).filter(Boolean)
  };
  const draft = JSON.stringify(order);
  const retryKey = 'dhatelle_art_pending_' + marketClient.userId;
  if (!pendingArtSubmission) {
    try { pendingArtSubmission = JSON.parse(sessionStorage.getItem(retryKey)); } catch (error) {}
  }
  if (!pendingArtSubmission || pendingArtSubmission.draft !== draft) {
    pendingArtSubmission = { draft, requestId: crypto.randomUUID() };
  }
  try { sessionStorage.setItem(retryKey, JSON.stringify(pendingArtSubmission)); } catch (error) {}

  const form = document.getElementById('art-order-form');
  const controls = Array.from(form?.elements || []).filter(control => !control.disabled);
  artSubmitting = true;
  controls.forEach(control => { control.disabled = true; });
  try {
    const { orderId } = await marketClient.apiRequest('/api/orders', {
      method: 'POST', body: { ...order, requestId: pendingArtSubmission.requestId }
    });
    pendingArtSubmission = null;
    try { sessionStorage.removeItem(retryKey); } catch (error) {}
    if (descInput) descInput.value = '';
    if (referencesInput) referencesInput.value = '';
    updateCharCount();
    showToast(`Заявка #${orderId.slice(0, 8)} сохранена. Отправляем художникам.`, '🎨');
    await refreshArtOrders();
    setTimeout(refreshArtOrders, 3000);
  } catch (error) {
    showToast(error.message, '⚠️');
  } finally {
    controls.forEach(control => { control.disabled = false; });
    artSubmitting = false;
  }
}

async function refreshArtOrders() {
  if (!marketClient.userId) {
    artOrderStatus = 'Откройте приложение через VK, чтобы оформить заказ и увидеть его статус.';
    renderUserOrders();
    return;
  }
  const sequence = ++artOrderRequest;
  try {
    const { items, tariff } = await marketClient.apiRequest('/api/orders', { authenticated: true });
    if (sequence !== artOrderRequest) return;
    artOrders = items;
    artTariff = tariff;
    artOrderStatus = tariff ? '' : 'Для заказа перешлите свежий статус ToR в ЛС боту.';
  } catch (error) {
    if (sequence !== artOrderRequest) return;
    artOrderStatus = error.message;
    if (error.status === 401) {
      artOrders = [];
      artTariff = null;
    }
  }
  renderUserOrders();
}

function loadUserOrders() {
  try {
    const drafts = JSON.parse(localStorage.getItem('dhatelle_user_orders'));
    return Array.isArray(drafts) ? drafts : [];
  } catch (error) {
    return [];
  }
}

function removeUserOrder(orderId) {
  try {
    const drafts = loadUserOrders().filter(order => order?.order_id !== orderId);
    localStorage.setItem('dhatelle_user_orders', JSON.stringify(drafts));
    renderUserOrders();
  } catch (error) {
    showToast('Не удалось удалить черновик.', '⚠️');
  }
}

function clearAllUserOrders() {
  if (confirm('Очистить черновики из старой версии?')) {
    try {
      localStorage.removeItem('dhatelle_user_orders');
      renderUserOrders();
    } catch (error) {
      showToast('Не удалось очистить черновики.', '⚠️');
    }
  }
}

function renderUserOrders() {
  const container = document.getElementById('user-orders-list');
  const count = document.getElementById('user-orders-count');
  const status = document.getElementById('order-status');
  const tariff = document.getElementById('order-tariff');
  const price = document.getElementById('order-price');
  const drafts = loadUserOrders().filter(order => order && typeof order.order_id === 'string');
  if (count) count.textContent = artOrders.length;
  if (status) status.textContent = artOrderStatus;
  if (tariff) tariff.textContent = artTariff?.label || 'Уточняется по профилю ToR';
  if (price) price.textContent = artTariff && !artTariff.blocked ? `${artTariff.price} ₽` : '—';
  document.getElementById('clear-orders-btn')?.classList.toggle('hidden', drafts.length === 0);
  if (!container) return;

  const serverRows = artOrders.map(order => `
    <div class="store-row-card">
      <div class="store-row-info">
        <b class="store-row-nick">🎨 Заказ #${escapeHtml(order.orderId.slice(0, 8))}</b>
        <span class="store-row-time">${escapeHtml(order.race)} · ${escapeHtml(order.style)}</span>
        ${order.error ? `<span class="store-row-time">${escapeHtml(order.error)}</span>` : ''}
      </div>
      <span class="pixel-badge gold-badge">${escapeHtml(order.label)}</span>
    </div>`).join('');
  const draftRows = drafts.map(draft => `
    <div class="store-row-card">
      <span>Черновик ${escapeHtml(draft.order_id)}</span>
      <button type="button" class="pixel-btn sm-btn reject-btn"
        data-draft-order="${escapeHtml(draft.order_id)}" title="Удалить локальный черновик">✕</button>
    </div>`).join('');
  container.innerHTML = (serverRows || '<p class="store-row-time">У вас пока нет подтверждённых заявок.</p>') + draftRows;
}


// ============================================================
// MARKETPLACE & STOREFRONTS (РЫНОК С ПРЕДМЕТАМИ И ЛАВКАМИ)
// ============================================================

// Категории:
// weapon (Оружие), shield (Щиты), head (Голова), body (Тело),
// pants (Штанишки), legs (Ноги), mod (Моды), limit (Коллекционки), misc (Разное)

function loadMarketItems() {
  return marketItems;
}

function loadLegacyMarketItems() {
  try {
    const saved = localStorage.getItem('dhatelle_market_items');
    if (saved) {
      const parsed = JSON.parse(saved);
      if (Array.isArray(parsed)) return parsed.filter(item => item && typeof item === 'object');
    }
  } catch (e) {}
  return [];
}

let marketItems = [];
let marketRevision = -1;
let marketLoaded = false;
let marketRefreshing = false;
let marketPublishing = false;
const marketClient = new MarketClient({
  baseUrl: document.querySelector('meta[name="market-api-base"]')?.content || '',
  launchParams: window.location.search
});

function applyMarketSnapshot(snapshot) {
  if (snapshot.revision < marketRevision) return;
  marketItems = snapshot.items;
  marketRevision = snapshot.revision;
  marketLoaded = true;
  renderMarketList();
  renderStorefrontItems();
}

function legacyMarketLots() {
  if (currentUserId <= 0) return [];
  return loadLegacyMarketItems().filter(item => {
    if (item.sellerId !== undefined && item.sellerId !== null) {
      return Number(item.sellerId) === currentUserId;
    }
    const contactId = String(item.sellerContact || '').trim().match(/^@?(?:id)?(\d+)$/i);
    if (contactId) return Number(contactId[1]) === currentUserId;
    return item.seller === currentUserName;
  });
}

function updateLegacyMarketButton() {
  const button = document.getElementById('import-legacy-lots-btn');
  if (button) button.classList.toggle('hidden', legacyMarketLots().length === 0);
}

async function importLegacyMarketLots() {
  if (marketPublishing) return;
  const legacy = legacyMarketLots();
  if (!legacy.length || !confirm('Перенести ваши сохранённые лоты в общий рынок?')) return;
  marketPublishing = true;
  try {
    // Stable IDs let an interrupted import resume without publishing duplicates.
    for (let offset = 0; offset < legacy.length; offset += 20) {
      const batch = legacy.slice(offset, offset + 20);
      const lots = batch.map(item => ({
        title: String(item.title || ''), category: item.category || 'misc',
        priceCores: String(item.priceCores || ''), priceRnd: String(item.priceRnd || '')
      }));
      const digest = await crypto.subtle.digest('SHA-256',
        new TextEncoder().encode(JSON.stringify(['legacy-market', currentUserId, batch])));
      const hex = Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
      const requestId = `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20, 32)}`;
      applyMarketSnapshot(await marketClient.publish(String(batch[0].seller || currentUserName), lots, requestId));
    }
    const remaining = loadLegacyMarketItems().filter(item => !legacy.some(old => JSON.stringify(old) === JSON.stringify(item)));
    localStorage.setItem('dhatelle_market_items', JSON.stringify(remaining));
    updateLegacyMarketButton();
    showToast('Ваши сохранённые лоты перенесены в общий рынок.', '✅');
  } catch (error) {
    showToast(error.message, '⚠️');
  } finally {
    marketPublishing = false;
  }
}

async function refreshMarket() {
  if (marketRefreshing) return;
  marketRefreshing = true;
  const status = document.getElementById('market-status');
  try {
    applyMarketSnapshot(await marketClient.list());
    if (status) status.textContent = '';
  } catch (error) {
    if (status) status.textContent = error.message + (marketLoaded ? ' Показаны последние загруженные лоты.' : '');
  } finally {
    marketRefreshing = false;
  }
}

function handleMarketAction(event) {
  const button = event.target.closest('button[data-market-action]');
  if (!button) return;
  const item = marketItems.find(lot => lot.id === Number(button.dataset.lotId));
  if (!item) return;
  if (button.dataset.marketAction === 'remove') removeMarketItem(item.id);
  if (button.dataset.marketAction === 'store') openStorefront(item.seller, item.sellerContact, item.guild, item.sellerId);
  if (button.dataset.marketAction === 'contact') contactSeller(item.title, item.seller, item.sellerContact);
}

let activeCategoryFilter = 'all';
let currentStoreSeller = null; // VK ID продавца открытой лавки

const categoryLabels = {
  'weapon': '⚔️ Оружие',
  'shield': '🛡️ Щиты',
  'head': '🧢 Голова',
  'body': '🥋 Тело',
  'pants': '👖 Штанишки',
  'legs': '🦿 Ноги',
  'mod': '⚙️ Моды',
  'limit': '🏆 Коллекционка',
  'misc': '📦 Разное'
};

function renderMarketList() {
  const container = document.getElementById('market-list');
  const searchInput = document.getElementById('market-search');
  const query = searchInput ? searchInput.value.toLowerCase().trim() : '';

  if (!container) return;

  const filtered = marketItems.filter(item => {
    const matchesCategory = (activeCategoryFilter === 'all') || (item.category === activeCategoryFilter);
    const matchesQuery = (item.title || '').toLowerCase().includes(query) || 
                         (item.seller || '').toLowerCase().includes(query) || 
                         (item.priceCores && item.priceCores.toLowerCase().includes(query)) ||
                         (item.priceRnd && item.priceRnd.toLowerCase().includes(query));
    return matchesCategory && matchesQuery;
  });

  // Приоритетная сортировка:
  // 1. Лоты продавцов с оплаченной активной лавкой (VIP) идут на самом верху!
  // 2. Лоты обычных продавцов без лавки идут внизу.
  // 3. Внутри категории более новые лоты сверху.
  filtered.sort((a, b) => {
    const aSub = hasStorefrontSubscription(a.sellerId);
    const bSub = hasStorefrontSubscription(b.sellerId);
    if (aSub && !bSub) return -1;
    if (!aSub && bSub) return 1;
    return (b.id || 0) - (a.id || 0);
  });

  updateMyLotsCount();

  if (filtered.length === 0) {
    container.innerHTML = `
      <div style="text-align: center; padding: 36px 10px; color: var(--text-dim); font-size: 11px; line-height: 1.6;">
        ${marketLoaded ? '📦 Лоты по вашему запросу отсутствуют.' : 'Загрузка общего рынка…'}<br>
        Нажмите <b style="color: var(--crimson-primary)">«+ Выставить предметы на рынок»</b>, чтобы предложить снаряжение!
      </div>
    `;
    return;
  }

  container.innerHTML = filtered.map(item => renderItemCard(item, false)).join('');
}

function renderItemCard(item, isInsideStorefront = false) {
  const catName = categoryLabels[item.category] || '📦 Предмет';

  // Проверяем подписку на лавку у продавца
  const hasSub = hasStorefrontSubscription(item.sellerId);

  // Форматирование двойной цены
  let pricesHtml = '';
  if (item.priceCores) {
    pricesHtml += `<span class="lot-price price-cores">${escapeHtml(item.priceCores)}</span>`;
  }
  if (item.priceRnd) {
    pricesHtml += `<span class="lot-price price-rnd">${escapeHtml(item.priceRnd)}</span>`;
  }
  if (!pricesHtml) {
    pricesHtml = `<span class="lot-price">Договорная</span>`;
  }

  // Кнопка перехода в витрину лавки: ТОЛЬКО для продавцов с активной лавкой!
  const storeActionBtn = (isInsideStorefront || !hasSub)
    ? ''
    : `<button class="pixel-btn sm-btn store-btn" data-market-action="store" data-lot-id="${item.id}">🏪 В лавку</button>`;

  // Бейдж лавки (VIP)
  const vipBadge = hasSub
    ? `<span class="pixel-badge vip-store-badge">🔥 В ЛАВКЕ</span>`
    : '';

  const isOwner = item.sellerId === currentUserId;

  const deleteBtn = isOwner
    ? `<button class="pixel-btn sm-btn reject-btn" data-market-action="remove" data-lot-id="${item.id}">✕ Снять</button>`
    : '';

  return `
    <div class="market-card ${hasSub ? 'vip-market-card' : ''}">
      <div class="lot-header-row">
        <div class="lot-title-box">
          <span class="item-cat-badge">${catName}</span>
          ${vipBadge}
          <span class="lot-title">${escapeHtml(item.title)}</span>
        </div>
      </div>

      <div class="lot-bottom-row">
        <div class="seller-info-box">
          <span>Продавец:</span>
          <span class="lot-seller">${escapeHtml(item.seller)}</span>
          <span class="dot-sep">•</span>
          <span class="lot-date">${escapeHtml(item.date)}</span>
        </div>

        <div class="lot-right">
          <div class="prices-stack">
            ${pricesHtml}
          </div>
          <div class="lot-actions">
            ${storeActionBtn}
            ${deleteBtn}
            <button class="pixel-btn sm-btn primary-btn" data-market-action="contact" data-lot-id="${item.id}">
              Купить
            </button>
          </div>
        </div>
      </div>
    </div>
  `;
}

async function removeMarketItem(itemId) {
  playRetroSound('click');
  try {
    applyMarketSnapshot(await marketClient.remove(itemId));
    showToast('Предмет снят с продажи.', '🗑️');
  } catch (error) {
    showToast(error.message, '⚠️');
  }
}

function renderStorefrontItems() {
  if (currentStoreSeller !== null) {
    const sellerItems = marketItems.filter(item => item.sellerId === currentStoreSeller);
    const countElem = document.getElementById('store-items-count');
    if (countElem) countElem.textContent = sellerItems.length;
    const storeList = document.getElementById('storefront-list');
    if (storeList) {
      if (sellerItems.length === 0) {
        storeList.innerHTML = `<div style="text-align: center; padding: 30px; color: var(--text-dim); font-size: 11px;">В этой лавке пока нет активных товаров.</div>`;
      } else {
        storeList.innerHTML = sellerItems.map(item => renderItemCard(item, true)).join('');
      }
    }
  }
}

function setCategoryFilter(category) {
  playRetroSound('click');
  activeCategoryFilter = category;

  document.querySelectorAll('#category-filters .pill-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.cat === category);
  });

  renderMarketList();
}

function filterMarketItems() {
  renderMarketList();
}

function contactSeller(itemTitle, seller, contact) {
  playRetroSound('click');
  const target = contact || seller;
  
  let clean = target.replace('@', '').trim();
  let dmUrl = `https://vk.com/im?sel=${clean}`;
  if (/^\d+$/.test(clean)) {
    dmUrl = `https://vk.com/im?sel=${clean}`;
  } else if (clean.startsWith('id') && /^\d+$/.test(clean.slice(2))) {
    dmUrl = `https://vk.com/im?sel=${clean.slice(2)}`;
  } else {
    dmUrl = `https://vk.com/${clean}`;
  }

  showToast(`Открываем диалог с продавцом ${seller}...`, '💬');
  window.open(dmUrl, '_blank');
}

// ============================================================
// STOREFRONTS (ПЕРСОНАЛЬНЫЕ ТОРГОВЫЕ ЛАВКИ)
// ============================================================

function openStorefront(sellerName, sellerContact, sellerGuild, sellerId) {
  if (!hasStorefrontSubscription(sellerId)) return;
  playRetroSound('tab');
  currentStoreSeller = Number(sellerId);

  const mainView = document.getElementById('market-main-view');
  const storeView = document.getElementById('market-storefront-view');

  const nameElem = document.getElementById('store-seller-name');
  const contactElem = document.getElementById('store-seller-contact');
  const guildElem = document.getElementById('store-seller-guild');

  if (nameElem) nameElem.textContent = `Лавка игрока ${sellerName}`;
  if (contactElem) contactElem.textContent = sellerContact || sellerName;
  if (guildElem) guildElem.textContent = sellerGuild ? `Гильдия: ${sellerGuild}` : 'Гильдия не указана';
  renderStorefrontItems();

  mainView?.classList.add('hidden');
  storeView?.classList.remove('hidden');

  const content = document.querySelector('.app-content');
  if (content) content.scrollTop = 0;
}

function closeStorefront() {
  playRetroSound('click');
  currentStoreSeller = null;

  document.getElementById('market-storefront-view')?.classList.add('hidden');
  document.getElementById('market-main-view')?.classList.remove('hidden');
}

function openMyStorefront() {
  const currentNick = document.getElementById('player-nick')?.textContent || currentUserName;
  if (!isCurrentUserSubscribed()) {
    playRetroSound('click');
    openRentStoreModal();
    return;
  }
  openStorefront(currentNick, `@id${currentUserId}`, '', currentUserId);
}

function updateMyLotsCount() {
  const count = marketItems.filter(i => i.sellerId === currentUserId).length;
  const countElem = document.getElementById('my-lots-count');
  if (countElem) countElem.textContent = count;
  updateMarketStoreActionButton();
}

function updateMarketStoreActionButton() {
  const container = document.getElementById('market-store-action-box');
  if (!container) return;

  const isSubscribed = isCurrentUserSubscribed();
  const count = marketItems.filter(i => i.sellerId === currentUserId).length;

  if (isSubscribed) {
    container.innerHTML = `
      <button type="button" class="pixel-btn my-store-btn" onclick="openMyStorefront()" title="Открыть мою персональную лавку">
        🏪 МОЯ ЛАВКА (<span id="my-lots-count">${count}</span>)
      </button>
    `;
  } else {
    container.innerHTML = `
      <button type="button" class="pixel-btn sm-btn tariff-btn" onclick="openRentStoreModal()" title="Аренда торговой лавки">
        🔥 Аренда лавки
      </button>
    `;
  }
}

// ============================================================
// MULTI-LOT CREATION MODAL (ДОБАВЛЕНИЕ СРАЗУ НЕСКОЛЬКИХ ЛОТОВ)
// ============================================================

let lotBuilderRows = [];

function openCreateLotModal() {
  if (marketPublishing) return;
  playRetroSound('click');
  const container = document.getElementById('lots-builder-list');
  if (container) {
    container.innerHTML = ''; // Обязательно очищаем старые карточки!
  }
  lotBuilderRows = [];
  addLotRow(); // Добавляем первую чистую строку по умолчанию
  document.getElementById('lot-modal')?.classList.remove('hidden');
}

function closeCreateLotModal() {
  if (marketPublishing) return;
  playRetroSound('click');
  document.getElementById('lot-modal')?.classList.add('hidden');
}

function addLotRow() {
  if (marketPublishing) return;
  playRetroSound('click');
  const container = document.getElementById('lots-builder-list');
  if (!container) return;

  const rowId = Date.now() + Math.floor(Math.random() * 1000);
  lotBuilderRows.push(rowId);

  const cardHtml = `
    <div class="lot-builder-card" id="row-${rowId}">
      <div class="builder-header">
        <span class="card-num-badge">ПРЕДМЕТ #${lotBuilderRows.length}</span>
        <button type="button" class="remove-row-btn" onclick="removeLotRow(${rowId})">✕</button>
      </div>

      <div class="form-group" style="margin-bottom: 6px;">
        <label class="pixel-label">КАТЕГОРИЯ</label>
        <select class="pixel-select row-cat" style="padding: 6px 8px; font-size: 11px;">
          <option value="weapon">⚔️ Оружие</option>
          <option value="shield">🛡️ Щит</option>
          <option value="head">🧢 Голова</option>
          <option value="body">🥋 Тело / Доспех</option>
          <option value="pants">👖 Штанишки</option>
          <option value="legs">🦿 Ноги / Ботинки</option>
          <option value="mod">⚙️ Модификация / Имплант</option>
          <option value="limit">🏆 Коллекционка (Лимитка)</option>
          <option value="misc">📦 Разное</option>
        </select>
      </div>

      <div class="form-group" style="margin-bottom: 6px;">
        <label class="pixel-label">НАЗВАНИЕ И ХАРАКТЕРИСТИКИ (СВОБОДНЫЙ ВВОД / СКОПИРУЙТЕ ИЗ ИГРЫ)</label>
        <input type="text" class="pixel-input row-title" placeholder="Напр: Катана разящая солнце +15 [🗡 240-452 🌀 80]...">
      </div>

      <div class="pixel-grid grid-2" style="margin-bottom: 4px;">
        <div class="form-group" style="margin-bottom: 0;">
          <label class="pixel-label">ЦЕНА В ЯДРАХ 🔮</label>
          <input type="text" class="pixel-input row-cores" placeholder="Напр: 45,000">
        </div>
        <div class="form-group" style="margin-bottom: 0;">
          <label class="pixel-label">ЦЕНА В РНД 🪙 (ОПЦИОНАЛЬНО)</label>
          <input type="text" class="pixel-input row-rnd" placeholder="Напр: 200 RND">
        </div>
      </div>
    </div>
  `;

  container.insertAdjacentHTML('beforeend', cardHtml);
  refreshLotRowsControls();
}

function removeLotRow(rowId) {
  if (marketPublishing) return;
  playRetroSound('click');
  lotBuilderRows = lotBuilderRows.filter(id => id !== rowId);
  const elem = document.getElementById(`row-${rowId}`);
  if (elem) elem.remove();

  if (lotBuilderRows.length === 0) {
    addLotRow();
    return;
  }

  refreshLotRowsControls();
}

function refreshLotRowsControls() {
  const cards = document.querySelectorAll('#lots-builder-list .lot-builder-card');
  const total = cards.length;

  cards.forEach((card, idx) => {
    const badge = card.querySelector('.card-num-badge');
    if (badge) badge.textContent = `ПРЕДМЕТ #${idx + 1}`;

    let header = card.querySelector('.builder-header');
    let btn = card.querySelector('.remove-row-btn');
    const rowId = card.id ? card.id.replace('row-', '') : '';

    if (total > 1) {
      if (!btn && header) {
        header.insertAdjacentHTML('beforeend', `<button type="button" class="remove-row-btn" onclick="removeLotRow(${rowId})">✕</button>`);
      } else if (btn) {
        btn.style.display = '';
      }
    } else {
      if (btn) btn.style.display = 'none';
    }
  });
}

async function publishAllLots() {
  if (marketPublishing) return;
  const rows = document.querySelectorAll('#lots-builder-list .lot-builder-card');

  if (rows.length === 0) {
    showToast('Добавьте хотя бы один предмет!', '⚠️');
    return;
  }

  const lots = [];

  rows.forEach(row => {
    const titleInput = row.querySelector('.row-title');
    const catSelect = row.querySelector('.row-cat');
    const coresInput = row.querySelector('.row-cores');
    const rndInput = row.querySelector('.row-rnd');

    const title = titleInput ? titleInput.value.trim() : '';
    const category = catSelect ? catSelect.value : 'misc';
    let cores = coresInput ? coresInput.value.trim() : '';
    let rnd = rndInput ? rndInput.value.trim() : '';

    if (!title) return; // Пропускаем пустые

    if (cores && !cores.includes('🔮')) cores = cores + ' 🔮';
    if (rnd && !rnd.includes('🪙')) rnd = rnd + ' 🪙';

    if (!cores && !rnd) {
      cores = 'Договорная 🔮';
    }

    const newLot = {
      category: category,
      title: title,
      priceCores: cores,
      priceRnd: rnd
    };

    lots.push(newLot);
  });

  if (lots.length === 0) {
    showToast('Заполните название предметов!', '⚠️');
    return;
  }

  marketPublishing = true;
  const button = document.getElementById('publish-lots-btn');
  if (button) button.disabled = true;
  document.querySelectorAll('#lot-modal input, #lot-modal select, #lot-modal button').forEach(control => {
    control.disabled = true;
  });
  try {
    applyMarketSnapshot(await marketClient.publish(currentUserName, lots));
    const container = document.getElementById('lots-builder-list');
    if (container) container.innerHTML = '';
    lotBuilderRows = [];
    marketPublishing = false;
    closeCreateLotModal();
    playRetroSound('success');
    showToast(`Опубликовано предметов: ${lots.length}!`, '✨');
  } catch (error) {
    showToast(error.message, '⚠️');
  } finally {
    marketPublishing = false;
    if (button) button.disabled = false;
    document.querySelectorAll('#lot-modal input, #lot-modal select, #lot-modal button').forEach(control => {
      control.disabled = false;
    });
  }
}

// ============================================================
// РУЧНАЯ АРЕНДА ЛАВОК И ПРАВА MINI APP
// ============================================================

let viewer = { userId: 0, role: 'player' };
let storefrontState = { tariff: null, subscriptions: [], contactIds: [] };
let storefrontRequest = 0;
let adminState = null;
let adminRequest = 0;
let viewerRequest = 0;
let adminWriting = false;
const pendingStorefrontActions = new Map();

function hasStorefrontSubscription(sellerId) {
  return storefrontState.subscriptions.some(sub =>
    sub.userId === Number(sellerId) && (sub.expiresAt === null || sub.expiresAt > Date.now()));
}

function isCurrentUserSubscribed() {
  return viewer.userId > 0 && hasStorefrontSubscription(viewer.userId);
}

function showRentDetails() {
  const { tariff, contactIds } = storefrontState;
  const tariffs = document.getElementById('rent-tariffs');
  tariffs?.classList.toggle('hidden', !tariff);
  if (tariff) {
    document.getElementById('rent-days-label').textContent = tariff.rentDays;
    document.getElementById('rent-cores-val').textContent = tariff.coresPrice.toLocaleString();
    document.getElementById('rent-rnd-val').textContent = tariff.rndPrice.toLocaleString();
  }
  const contacts = document.getElementById('rent-admin-contacts');
  if (contacts) {
    contacts.innerHTML = contactIds.map(id => `<a class="pixel-btn sm-btn" href="https://vk.me/id${id}" target="_blank" rel="noopener noreferrer">Написать id${id}</a>`).join('') ||
      'Список администраторов пока недоступен. Попробуйте открыть окно позже.';
  }
}

function openRentStoreModal() {
  playRetroSound('click');
  showRentDetails();
  document.getElementById('rent-store-modal')?.classList.remove('hidden');
  void syncRemoteSubscriptions();
}

function closeRentStoreModal() {
  playRetroSound('click');
  document.getElementById('rent-store-modal')?.classList.add('hidden');
}

async function syncRemoteSubscriptions() {
  const sequence = ++storefrontRequest;
  try {
    const state = await marketClient.apiRequest('/api/storefronts');
    if (sequence !== storefrontRequest) return false;
    storefrontState = state;
    renderMarketList();
    updateMarketStoreActionButton();
    showRentDetails();
    if (currentStoreSeller !== null && !hasStorefrontSubscription(currentStoreSeller)) closeStorefront();
    return true;
  } catch (error) {
    return false;
  }
}

function isUserAdmin(userId) {
  return viewer.userId > 0 && viewer.userId === Number(userId) && ['owner', 'admin'].includes(viewer.role);
}

async function refreshViewer() {
  if (!marketClient.userId) return;
  const sequence = ++viewerRequest;
  try {
    const identity = await marketClient.apiRequest('/api/viewer', { authenticated: true });
    if (sequence !== viewerRequest) return;
    if (viewer.role !== identity.role || viewer.userId !== identity.userId) {
      adminState = null;
      adminRequest++;
      oracleProposals = [];
    }
    viewer = identity;
    if (currentUserId !== identity.userId) {
      applyUserIdentity(identity.userId, `Игрок #${identity.userId}`);
    }
    checkAdminAccess();
    updateMarketStoreActionButton();
    if (isUserAdmin(currentUserId)) await refreshAdminPanel();
  } catch (error) {
    if (sequence !== viewerRequest) return;
    viewer = { userId: 0, role: 'player' };
    adminState = null;
    adminRequest++;
    oracleProposals = [];
    checkAdminAccess();
    updateMarketStoreActionButton();
  }
}

function checkAdminAccess() {
  const navBtn = document.getElementById('nav-admin');
  const adminSection = document.getElementById('tab-admin');
  const isAdmin = isUserAdmin(currentUserId);
  navBtn?.classList.toggle('hidden', !isAdmin);
  if (adminSection) adminSection.style.display = isAdmin ? '' : 'none';
  if (!isAdmin && document.querySelector('.nav-btn.active')?.id === 'nav-admin') switchTab('tab-market');
  updateProposalsBadge();
}

async function refreshAdminPanel() {
  const sequence = ++adminRequest;
  try {
    const state = await marketClient.apiRequest('/api/admin', { authenticated: true });
    if (sequence === adminRequest && isUserAdmin(currentUserId)) {
      adminState = state;
      oracleProposals = state.proposals;
      renderAdminPanel();
    }
  } catch (error) {
    if (sequence === adminRequest && [401, 403].includes(error.status)) {
      viewer = { userId: error.status === 403 ? viewer.userId : 0, role: 'player' };
      adminState = null;
      oracleProposals = [];
      checkAdminAccess();
    }
  }
}

function renderAdminPanel() {
  if (!isUserAdmin(currentUserId) || !adminState) return;
  const { tariff, ownerId, contactIds, subscriptions } = adminState;
  const owner = viewer.role === 'owner';
  document.getElementById('admin-role-controls')?.classList.toggle('hidden', !owner);
  const adminLabel = document.getElementById('current-admin-status');
  if (adminLabel) adminLabel.textContent = owner ? 'Владелец' : 'Администратор';
  for (const [id, value] of [['cfg-cores-price', tariff.coresPrice], ['cfg-rnd-price', tariff.rndPrice], ['cfg-rent-days', tariff.rentDays]]) {
    const input = document.getElementById(id);
    if (input) {
      if (input.value === '' || !owner || !tariffEditing) input.value = value;
      input.disabled = !owner;
    }
  }
  document.getElementById('save-admin-tariff')?.classList.toggle('hidden', !owner);

  const admins = document.getElementById('admins-list-container');
  if (admins) {
    admins.innerHTML = contactIds.map(id => `
      <div class="admin-user-pill">
        <span class="admin-user-name">id${id}${id === ownerId ? ' · владелец' : ''}</span>
        ${owner && id !== ownerId ? `<button type="button" class="remove-admin-btn" onclick="removeAdminUser(${id})">✕</button>` : ''}
      </div>`).join('');
  }

  const count = document.getElementById('active-stores-count');
  if (count) count.textContent = subscriptions.length;
  const stores = document.getElementById('active-stores-list');
  if (stores) {
    stores.innerHTML = subscriptions.map(({userId, expiresAt}) => `
      <div class="store-row-card">
        <div class="store-row-info">
          <b class="store-row-nick">🏪 id${userId}</b>
          <span class="store-row-time">${expiresAt === null ? 'Бессрочно' : 'До ' + new Date(expiresAt).toLocaleDateString()}</span>
        </div>
        ${expiresAt === null ? '' : `<button type="button" class="pixel-btn sm-btn reject-btn" onclick="revokeStorefront(${userId})">✕ Отозвать</button>`}
      </div>`).join('');
  }
  renderProposals();
  updateProposalsBadge();
}

let tariffEditing = false;

function editTariff() {
  tariffEditing = true;
}

async function updateAdmin(operation, body, successMessage) {
  if (!isUserAdmin(currentUserId) || adminWriting) return false;
  adminWriting = true;
  adminRequest++;
  const actor = viewer.userId;
  try {
    const data = await marketClient.apiRequest('/api/admin/' + operation, { method: 'POST', body });
    if (viewer.userId === actor && isUserAdmin(currentUserId)) {
      if (operation === 'expired') {
        await refreshAdminPanel();
      } else {
        adminRequest++;
        adminState = data;
        oracleProposals = data.proposals;
        renderAdminPanel();
      }
    }
    if (operation === 'oracle') await refreshOracle();
    else await syncRemoteSubscriptions();
    playRetroSound('success');
    showToast(successMessage, '✅');
    return true;
  } catch (error) {
    showToast(error.message, '⚠️');
    if ([401, 403].includes(error.status)) void refreshViewer();
    return false;
  } finally {
    adminWriting = false;
  }
}

async function saveAdminSettings() {
  const price = id => Number(document.getElementById(id)?.value);
  if (await updateAdmin('tariff', {
    coresPrice: price('cfg-cores-price'),
    rndPrice: price('cfg-rnd-price'),
    rentDays: price('cfg-rent-days')
  }, 'Тариф аренды сохранён.')) {
    tariffEditing = false;
    renderAdminPanel();
  }
}

function parseVkProfileId(raw) {
  const match = raw.trim().match(/^(?:(?:https?:\/\/)?(?:m\.)?vk\.(?:ru|com)\/id|@?id|@?)([1-9][0-9]*)\/?$/i);
  const id = match ? Number(match[1]) : 0;
  return Number.isSafeInteger(id) ? id : 0;
}

async function addAdminUser() {
  const input = document.getElementById('new-admin-input');
  const userId = parseVkProfileId(input?.value || '');
  if (!userId) return showToast('Укажите числовой VK-ID или ссылку с /id.', '⚠️');
  if (await updateAdmin('roles', { userId, enabled: true }, 'Доступ администратора выдан.') && input) input.value = '';
}

function removeAdminUser(userId) {
  return updateAdmin('roles', { userId, enabled: false }, 'Доступ администратора отозван.');
}

async function changeStorefront(action, userId) {
  if (!isUserAdmin(currentUserId) || adminWriting) return false;
  const key = `dhatelle_storefront_request_${viewer.userId}_${action}_${userId}`;
  let requestId = pendingStorefrontActions.get(key);
  try { requestId ||= sessionStorage.getItem(key); } catch (error) {}
  requestId ||= crypto.randomUUID();
  pendingStorefrontActions.set(key, requestId);
  try { sessionStorage.setItem(key, requestId); } catch (error) {}
  const success = await updateAdmin('storefronts', { userId, action, requestId },
    action === 'grant' ? 'Лавка выдана или продлена.' : 'Лавка отозвана.');
  if (success) {
    pendingStorefrontActions.delete(key);
    try { sessionStorage.removeItem(key); } catch (error) {}
  }
  return success;
}

async function grantManualStorefront() {
  const input = document.getElementById('manual-store-user');
  const userId = parseVkProfileId(input?.value || '');
  if (!userId) return showToast('Укажите числовой VK-ID или ссылку с /id.', '⚠️');
  if (await changeStorefront('grant', userId) && input) input.value = '';
}

function revokeStorefront(userId) {
  return changeStorefront('revoke', userId);
}

async function syncSubscriptionsNow() {
  const saved = await syncRemoteSubscriptions();
  await refreshAdminPanel();
  showToast(saved ? 'Лавки обновлены.' : 'Не удалось обновить лавки.', saved ? '✅' : '⚠️');
}

function cleanExpiredSubscriptions() {
  return updateAdmin('expired', {}, 'Истёкшие лавки очищены.');
}

function exportFullDataBackup() {
  if (!isUserAdmin(currentUserId) || !adminState) return;
  const backup = {
    exportDate: new Date().toISOString(),
    marketItems: loadMarketItems(),
    subscriptions: adminState.subscriptions,
    adminSettings: adminState.tariff,
    adminUsers: adminState.contactIds
  };
  const dataStr = 'data:text/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(backup, null, 2));
  const link = document.createElement('a');
  link.setAttribute('href', dataStr);
  link.setAttribute('download', `dhatelle_export_${Date.now()}.json`);
  document.body.appendChild(link);
  link.click();
  link.remove();
  showToast('Снимок данных скачан. Проверьте копию SQLite для восстановления базы.', '💾');
}

function triggerImportBackup() {
  document.getElementById('backup-file-input')?.click();
}

function handleBackupFile(event) {
  const file = event.target.files?.[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    try {
      const data = JSON.parse(reader.result);
      if (!Array.isArray(data.marketItems)) throw new Error();
      localStorage.setItem('dhatelle_market_items', JSON.stringify(data.marketItems));
      updateLegacyMarketButton();
      showToast('Сохранённые лоты доступны для переноса на рынок.', '✅');
    } catch (error) {
      showToast('Не удалось прочитать список лотов.', '⚠️');
    }
  };
  reader.readAsText(file);
  event.target.value = '';
}

function clearPendingProposals() {
  if (confirm('Очистить все предложенные знамения на модерации?')) {
    return updateAdmin('oracle', { action: 'clear' }, 'Очередь знамений очищена.');
  }
}

async function clearMarketData() {
  playRetroSound('click');
  if (isUserAdmin(currentUserId) && confirm('Вы уверены, что хотите удалить все лоты с рынка?')) {
    try {
      applyMarketSnapshot(await marketClient.clear());
      showToast('Все лоты с рынка удалены.', '🗑️');
    } catch (error) {
      showToast(error.message, '⚠️');
      if ([401, 403].includes(error.status)) void refreshViewer();
    }
  }
}

// ============================================================
// 35+ ALTAR ORACLE PROPHECIES (ПЕЧЕНЬКИ С ПРЕДСКАЗАНИЯМИ)
// ============================================================

const defaultOracleMessages = [
  '👁 Бездна шепчет: Сегодня заточка на +15 пройдет успешно... но только если не смотреть на экран!',
  '⚔️ Кровавое знамение: На сегодняшнем гильд-боссе твой крит пробьет отметку в 1000%!',
  '🩸 Мудрость Dha’t’elle: Лучше потерять стамину в рейде, чем честь в клан-чате.',
  '🪙 Золотой дождь: В ближайшей вылазке тебя ждет редкий мод на скорость — не отдавай за бесценок!',
  '🐟 Оракул усмехается: Где-то в темноте тихо плачет один Карп, потерявший жилу железа.',
  '🔮 Кристалл пульсирует: Сегодня шанс выбить коллекционку повышен втрое!',
  '🦴 Древний шепот: Усиленные кости торса спасут тебя от фатального удара босса на последних секундах.',
  '🛡️ Завет праотцов: Кто не отбил гильд-босса до созыва — тот чистит обсидиановые залы клана!',
  '⚡ Энергия Бездны: Загляни на Рынок — кто-то по ошибке может выставить топовое оружие за бесценок.',
  '🎯 Пророчество ловкости: Твоя катана найдет слабое место в защите любого рейдового босса.',
  '✨ Рубиновое сияние: Художники Dha’t’elle подготовят для тебя аватар непревзойденной красоты!',
  '🌋 Огненный знак: Добытчики сегодня принесут удвоенную норму чистейшей серы.',
  '💀 Голос бездны: Остерегайся тех, кто просит скидку 90% и обещает отбить босса "завтра".',
  '☕ Совет оракула: Сделай чай с печеньками — РБ уже близко, пора собирать группу!',
  '👑 Великое предзнаменование: Твой вклад в клан оценен Высшим Офицерским Составом.',
  '🗝️ Тайна сундуков: Следующий сундук содержит не ржавый хлам, а концентрат TORия!',
  '🗡️ Звон клинков: Проклекалибур в твоих руках нанесет сокрушительный удар по рейтингу врагов.',
  '🏃 Скорость ветра: Твои ботинки наслаждения болью позволят убежать от любого возмездия.',
  '🔥 Искра ярости: Сегодня в PvP-арене твои победы будут сеять панику среди соперников.',
  '📦 Секрет торговца: Выставь лот в лавку прямо сейчас — покупатель уже ищет этот предмет!',
  '🌑 Темный щит: Ни одно заклинание вражеского мага не пробьет твою защиту Проклещитиуса.',
  '🎲 Счастливый бросок: Удача на твоей стороне, шанс крита максимален!',
  '🧟 Смех предков: "Мы фармили боссов вручную в снегу, а вам теперь даже созыв в ВК присылают!"',
  '💎 Алмазный блеск: Подписка ToR окупается сторицей, когда ты в сильнейшем клане сервера.',
  '🌪️ Вихрь Бездны: Сегодня отличный день, чтобы повысить свой ранг до Лейтенанта!',
  '📜 Запись в скрижалях: Твой ник навечно вписан в летопись величия Dha’t’elle.',
  '🛡️ Благословение танка: Агро босса удержится на тебе крепче, чем обещания сокланов.',
  '🏹 Меткий глаз: Ни один промах не омрачит твой победный раунд.',
  '🍷 Тост Бездны: За верность гильдии, за вовремя отбитых боссов и за жилы железа!',
  '🧙 Архимагический знак: Твой интеллект превзойдет мудрость древних архимагов.',
  '🪐 Сила TORия: Ядра энергии переполняют твой инвентарь — распредели их с умом.',
  '⚔️ Походный гимн: Подними знамя Dha’t’elle — победа уже предопределена судьбой!',
  '🖤 Око Бездны подмигивает: "Ты красавчик, и броня твоя сияет круче солнца."'
];

let oracleMessages = [...defaultOracleMessages];
let oracleRequest = 0;

async function refreshOracle() {
  const sequence = ++oracleRequest;
  try {
    const { phrases } = await marketClient.apiRequest('/api/oracle');
    if (sequence !== oracleRequest) return;
    oracleMessages = [...new Set([...defaultOracleMessages, ...phrases])];
    renderProposals();
  } catch (error) {}
}

function triggerAltarRitual() {
  playRetroSound('dark');
  const oracleBox = document.getElementById('altar-oracle-message');
  const oracleText = document.getElementById('oracle-text');
  if (!oracleBox || !oracleText) return;

  const randomMsg = oracleMessages[Math.floor(Math.random() * oracleMessages.length)];
  oracleText.textContent = randomMsg;
  oracleBox.classList.remove('hidden');

  showToast('Благословение Бездны получено!', '🔮');
}

// ============================================================
// SUGGESTIONS & PROPOSALS (ПРЕДЛОЖИТЬ СВОЁ ЗНАМЕНИЕ)
// ============================================================

let oracleProposals = [];

function openSuggestModal() {
  playRetroSound('click');
  const modal = document.getElementById('suggest-modal');
  const authorInput = document.getElementById('suggest-author');
  const textInput = document.getElementById('suggest-text');
  
  if (authorInput) {
    const playerNick = document.getElementById('player-nick')?.textContent || 'Бездна всегда рядом';
    authorInput.value = playerNick;
  }
  if (textInput) textInput.value = '';
  modal?.classList.remove('hidden');
}

function closeSuggestModal() {
  playRetroSound('click');
  document.getElementById('suggest-modal')?.classList.add('hidden');
}

let proposing = false;

async function submitOracleProposal() {
  if (proposing) return;
  const authorInput = document.getElementById('suggest-author');
  const textInput = document.getElementById('suggest-text');
  const author = authorInput?.value.trim() || currentUserName;
  const text = textInput?.value.trim() || '';
  if (text.length < 8 || text.length > 500) {
    showToast('Напишите текст знамения от 8 до 500 символов.', '⚠️');
    textInput?.focus();
    return;
  }
  proposing = true;
  try {
    await marketClient.apiRequest('/api/oracle', { method: 'POST', body: { author, text } });
    closeSuggestModal();
    showToast('Предложение отправлено на модерацию.', '✨');
    if (isUserAdmin(currentUserId)) await refreshAdminPanel();
  } catch (error) {
    showToast(error.message, '⚠️');
  } finally {
    proposing = false;
  }
}

// ============================================================
// OFFICER MODERATION TAB (ВКЛАДКА МОДЕРАЦИИ ДЛЯ ВОС)
// ============================================================

// Высший офицерский состав (ВОС) гильдии Dha't'elle:
// 208825850: geek_mann (Вы / Разработчик)
// 706284129: morohrono (Глава гильдии / Заказчик)
// 31959523: motheroftor (Даша / Гарант)
// 629691481: pain_lolikox (Офицер ВОС)
const VOS_USER_IDS = [208825850, 706284129, 31959523, 629691481];

let currentUserId = 0;
let currentUserName = 'Гость';
let isUserOfficer = false;

function initVkAuth() {
  // 1. Проверяем URL параметры VK (когда приложение запущено в iframe VK)
  const urlParams = new URLSearchParams(window.location.search);
  const vkUserIdFromUrl = urlParams.get('vk_user_id');

  // 2. Инициализация официального VK Bridge SDK
  if (window.vkBridge) {
    try {
      window.vkBridge.send('VKWebAppInit');
    } catch (e) {}

    window.vkBridge.send('VKWebAppGetUserInfo')
      .then(user => {
        if (user && user.id) {
          const fullName = `${user.first_name || ''} ${user.last_name || ''}`.trim() || `Игрок #${user.id}`;
          applyUserIdentity(user.id, fullName);
        }
      })
      .catch(() => {
        if (vkUserIdFromUrl) {
          applyUserIdentity(Number(vkUserIdFromUrl), `Игрок #${vkUserIdFromUrl}`);
        } else {
          fallbackDefaultAuth();
        }
      });
  } else if (vkUserIdFromUrl) {
    applyUserIdentity(Number(vkUserIdFromUrl), `Игрок #${vkUserIdFromUrl}`);
  } else {
    fallbackDefaultAuth();
  }
}

function fallbackDefaultAuth() {
  applyUserIdentity(0, 'Гость');
}

function applyUserIdentity(userId, userName) {
  if (viewer.userId && viewer.userId !== Number(userId)) return;
  currentUserId = Number(userId);
  currentUserName = userName;

  // Жесткая проверка: входит ли ID пользователя в белый список ВОС
  isUserOfficer = VOS_USER_IDS.includes(currentUserId);

  const nickElem = document.getElementById('player-nick');
  const rankBadge = document.querySelector('.clan-name-row .rank-badge');

  if (nickElem) nickElem.textContent = userName;

  if (isUserOfficer) {
    if (rankBadge) {
      rankBadge.textContent = 'ВОС';
      rankBadge.className = 'pixel-badge rank-badge';
    }
  } else {
    if (rankBadge) {
      rankBadge.textContent = 'СОКЛАН';
      rankBadge.className = 'pixel-badge';
    }
  }

  checkAdminAccess();
  renderMarketList();
  updateLegacyMarketButton();
  const contact = document.getElementById('seller-global-contact');
  if (contact) contact.value = `@id${userId}`;
  updateMarketStoreActionButton();
}

function renderProposals() {
  const container = document.getElementById('proposals-container');
  const countElem = document.getElementById('proposals-count');
  const countBadge = document.getElementById('proposals-count-badge');
  const totalOracleElem = document.getElementById('total-oracle-count');

  if (countElem) countElem.textContent = oracleProposals.length;
  if (countBadge) countBadge.textContent = oracleProposals.length;
  if (totalOracleElem) totalOracleElem.textContent = oracleMessages.length;

  if (!container) return;

  if (oracleProposals.length === 0) {
    container.innerHTML = `
      <div style="text-align: center; padding: 24px 12px; color: var(--text-dim); font-size: 11px; line-height: 1.6;">
        ✨ Все предложения рассмотрены!<br>
        Новые варианты знамений от игроков появятся здесь.
      </div>
    `;
    return;
  }

  container.innerHTML = oracleProposals.map(p => `
    <div class="proposal-card" id="proposal-${p.id}">
      <div class="proposal-header">
        <span class="proposal-author">👤 ${escapeHtml(p.author)}</span>
        <span class="proposal-date">${escapeHtml(p.date)}</span>
      </div>
      <div class="proposal-body">
        «${escapeHtml(p.text)}»
      </div>
      <div class="proposal-actions">
        <button type="button" class="pixel-btn accept-btn" onclick="acceptProposal(${p.id})">
          ✅ Принять в Алтарь
        </button>
        <button type="button" class="pixel-btn reject-btn" onclick="rejectProposal(${p.id})">
          ❌ Отклонить
        </button>
      </div>
    </div>
  `).join('');
}

function acceptProposal(proposalId) {
  return updateAdmin('oracle', { action: 'accepted', proposalId }, 'Знамение добавлено в Алтарь.');
}

function rejectProposal(proposalId) {
  return updateAdmin('oracle', { action: 'rejected', proposalId }, 'Предложение отклонено.');
}

function updateProposalsBadge() {
  const badge = document.getElementById('admin-proposals-badge') || document.getElementById('proposals-badge');
  if (!badge) return;
  const count = oracleProposals.length;
  badge.textContent = count;
  const hasAccess = isUserAdmin(currentUserId);
  if (count > 0 && hasAccess) {
    badge.classList.remove('hidden');
  } else {
    badge.classList.add('hidden');
  }
}



// ============================================================
// TOAST NOTIFICATIONS & UTILS
// ============================================================

let toastTimeout = null;

function showToast(message, icon = '⚔️') {
  const toast = document.getElementById('pixel-toast');
  const toastMsg = document.getElementById('toast-message');
  const toastIcon = document.getElementById('toast-icon');
  if (!toast) return;

  if (toastMsg) toastMsg.textContent = message;
  if (toastIcon) toastIcon.textContent = icon;

  toast.classList.remove('hidden');

  if (toastTimeout) clearTimeout(toastTimeout);
  toastTimeout = setTimeout(() => {
    toast.classList.add('hidden');
  }, 2800);
}

function escapeHtml(str) {
  if (!str) return '';
  return String(str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}

// ============================================================
// INITIALIZATION
// ============================================================

document.addEventListener('DOMContentLoaded', () => {
  initChoiceButtons();
  renderMarketList();
  updateCharCount();
  initVkAuth();
  renderProposals();
  checkAdminAccess();
  void refreshArtOrders();
  document.getElementById('user-orders-list')?.addEventListener('click', event => {
    const button = event.target.closest('button[data-draft-order]');
    if (button) removeUserOrder(button.dataset.draftOrder);
  });
  syncRemoteSubscriptions();
  refreshViewer();
  refreshOracle();
  updateMarketStoreActionButton();
  document.getElementById('market-list')?.addEventListener('click', handleMarketAction);
  document.getElementById('storefront-list')?.addEventListener('click', handleMarketAction);
  refreshMarket();
  setInterval(() => {
    if (!document.hidden) refreshAppData();
  }, 30000);
  window.addEventListener('focus', refreshAppData);
});

function refreshAppData() {
  void refreshArtOrders();
  void refreshMarket();
  void syncRemoteSubscriptions();
  void refreshViewer();
  void refreshOracle();
}
