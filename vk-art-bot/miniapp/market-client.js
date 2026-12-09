/* Shared marketplace transport. Local storage keeps only retry keys and legacy lots. */
class MarketClient {
  constructor({ baseUrl = '', launchParams = '', fetcher = fetch, storage = localStorage } = {}) {
    this.endpoint = baseUrl.replace(/\/$/, '') + '/api/market';
    this.launchParams = launchParams.replace(/^\?/, '');
    this.userId = Number(new URLSearchParams(this.launchParams).get('vk_user_id')) || 0;
    this.fetcher = fetcher.bind(globalThis);
    this.storage = storage;
    this.pending = null;
  }

  async request(method, suffix = '', body) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const headers = {};
      if (method !== 'GET') {
        headers.Authorization = 'VK ' + this.launchParams;
        headers['Content-Type'] = 'application/json';
      }
      const response = await this.fetcher(this.endpoint + suffix, {
        method, headers, cache: 'no-store', signal: controller.signal,
        body: body === undefined ? undefined : JSON.stringify(body)
      });
      let data;
      try {
        data = await response.json();
      } catch (error) {
        throw new Error('Сервис рынка недоступен. Попробуйте ещё раз.');
      }
      if (!response.ok) throw new Error(data.error || 'Не удалось обновить рынок.');
      if (!Array.isArray(data.items) || !Number.isSafeInteger(data.revision)) {
        throw new Error('Сервер вернул некорректные данные рынка.');
      }
      return data;
    } catch (error) {
      if (error.name === 'AbortError') throw new Error('Сервер не ответил. Повторите запрос.');
      if (error.name === 'TypeError') throw new Error('Нет связи с рынком. Попробуйте ещё раз.');
      throw error;
    } finally {
      clearTimeout(timeout);
    }
  }

  list() {
    return this.request('GET');
  }

  async publish(seller, lots, requestId) {
    const payload = JSON.stringify({ seller, lots });
    const key = 'dhatelle_market_pending_' + this.userId;
    if (!this.pending) {
      try { this.pending = JSON.parse(this.storage.getItem(key)); } catch (error) {}
    }
    if (!this.pending || this.pending.payload !== payload || requestId) {
      this.pending = { payload, requestId: requestId || crypto.randomUUID() };
    }
    try { this.storage.setItem(key, JSON.stringify(this.pending)); } catch (error) {}
    const result = await this.request('POST', '', { seller, lots, requestId: this.pending.requestId });
    this.pending = null;
    try { this.storage.removeItem(key); } catch (error) {}
    return result;
  }

  remove(id) {
    return this.request('DELETE', '/' + Number(id));
  }

  clear() {
    return this.request('DELETE');
  }
}
