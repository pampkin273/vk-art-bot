/* Shared marketplace transport. Local storage keeps only retry keys and legacy lots. */
class MarketClient {
  constructor({ baseUrl = '', launchParams = '', fetcher = fetch, storage = localStorage } = {}) {
    this.baseUrl = baseUrl.replace(/\/$/, '');
    this.launchParams = launchParams.replace(/^\?/, '');
    this.userId = Number(new URLSearchParams(this.launchParams).get('vk_user_id')) || 0;
    this.fetcher = fetcher.bind(globalThis);
    this.storage = storage;
    this.pending = null;
  }

  async apiRequest(path, { method = 'GET', body, authenticated = method !== 'GET' } = {}) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const headers = {};
      if (authenticated) headers.Authorization = 'VK ' + this.launchParams;
      if (body !== undefined) headers['Content-Type'] = 'application/json';
      const response = await this.fetcher(this.baseUrl + path, {
        method, headers, cache: 'no-store', signal: controller.signal,
        body: body === undefined ? undefined : JSON.stringify(body)
      });
      let data;
      try {
        data = await response.json();
      } catch (error) {
        throw new Error('Сервис недоступен. Попробуйте ещё раз.');
      }
      if (!response.ok) {
        const error = new Error(data.error || 'Не удалось выполнить запрос.');
        error.status = response.status;
        throw error;
      }
      return data;
    } catch (error) {
      if (error.name === 'AbortError') throw new Error('Сервер не ответил. Повторите запрос.');
      if (error.name === 'TypeError') throw new Error('Нет связи с сервером. Попробуйте ещё раз.');
      throw error;
    } finally {
      clearTimeout(timeout);
    }
  }

  async request(method, suffix = '', body) {
    const data = await this.apiRequest('/api/market' + suffix, { method, body });
    if (!Array.isArray(data.items) || !Number.isSafeInteger(data.revision)) {
      throw new Error('Сервер вернул некорректные данные рынка.');
    }
    return data;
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
