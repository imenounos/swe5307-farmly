// Farmly shared frontend helpers (Vanilla JS + Fetch)
const Farmly = {
  _lastFocused: null,

  csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute('content') : '';
  },

  async api(url, options = {}) {
    const headers = Object.assign({ 'Content-Type': 'application/json' }, options.headers || {});
    if (options.method && options.method !== 'GET') {
      headers['X-CSRF-Token'] = this.csrfToken();
    }
    const resp = await fetch(url, Object.assign({}, options, { headers }));
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.error || 'Request failed.');
    }
    return data;
  },

  debounce(fn, delay = 220) {
    let timer = null;
    return (...args) => {
      clearTimeout(timer);
      timer = setTimeout(() => fn(...args), delay);
    };
  },

  async withDisabledButton(btn, fn) {
    if (btn) btn.disabled = true;
    try {
      return await fn();
    } finally {
      if (btn) btn.disabled = false;
    }
  },

  toast(message) {
    const el = document.getElementById('toast');
    if (!el) return;
    el.textContent = message;
    el.classList.add('show');
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => el.classList.remove('show'), 3200);
  },

  escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str == null ? '' : String(str);
    return div.innerHTML;
  },

  badgeClass(status) {
    const s = (status || '').toLowerCase();
    if (s === 'pending') return 'badge badge-pending';
    if (s === 'ready') return 'badge badge-ready';
    if (s === 'picked up') return 'badge badge-picked';
    if (s === 'delivered' || s === 'active') return 'badge badge-delivered';
    if (s === 'blocked') return 'badge badge-blocked';
    return 'badge';
  },

  // Cart stored per browser in localStorage (single-producer cart for Pay on delivery)
  getCart() {
    try {
      return JSON.parse(localStorage.getItem('farmly_cart') || '{"producer_id":null,"producer_name":"","items":[]}');
    } catch {
      return { producer_id: null, producer_name: '', items: [] };
    }
  },

  saveCart(cart) {
    localStorage.setItem('farmly_cart', JSON.stringify(cart));
    this.updateCartCount();
  },

  clearCart() {
    this.saveCart({ producer_id: null, producer_name: '', items: [] });
  },

  addToCart(producerId, producerName, product) {
    let cart = this.getCart();
    if (cart.producer_id && cart.producer_id !== producerId && cart.items.length > 0) {
      if (!confirm(`Your cart has items from ${cart.producer_name}. Replace with items from ${producerName}?`)) {
        return;
      }
      cart = { producer_id: producerId, producer_name: producerName, items: [] };
    }
    cart.producer_id = producerId;
    cart.producer_name = producerName;
    const existing = cart.items.find(i => i.product_id === product.id);
    if (existing) {
      existing.quantity += 1;
    } else {
      cart.items.push({
        product_id: product.id,
        name: product.name,
        price: Number(product.price),
        unit: product.unit,
        quantity: 1
      });
    }
    this.saveCart(cart);
    this.toast(`Added "${product.name}" to cart`);
  },

  updateCartCount() {
    const cart = this.getCart();
    const totalQty = cart.items.reduce((sum, i) => sum + i.quantity, 0);
    document.querySelectorAll('.cart-count').forEach(el => {
      el.textContent = totalQty > 0 ? `(${totalQty})` : '';
    });
  },

  async logout() {
    try {
      const data = await this.api('/api/auth/logout', { method: 'POST' });
      this.clearCart();
      window.location.href = data.redirect || '/';
    } catch (e) {
      this.toast(e.message);
    }
  },

  openModal(id) {
    const el = document.getElementById(id);
    if (!el) return;
    this._lastFocused = document.activeElement;
    el.classList.add('open');
    el.setAttribute('aria-hidden', 'false');
    const first = el.querySelector('button, input, select, textarea');
    if (first) first.focus();
  },

  closeModal(id) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.remove('open');
    el.setAttribute('aria-hidden', 'true');
    if (this._lastFocused && typeof this._lastFocused.focus === 'function') {
      this._lastFocused.focus();
      this._lastFocused = null;
    }
  }
};

document.addEventListener('DOMContentLoaded', () => {
  Farmly.updateCartCount();
  document.addEventListener('keydown', (e) => {
    const openModal = document.querySelector('.modal-backdrop.open');
    if (!openModal) return;

    if (e.key === 'Escape') {
      Farmly.closeModal(openModal.id);
      return;
    }

    if (e.key === 'Tab') {
      const focusable = Array.from(
        openModal.querySelectorAll('a[href], button:not([disabled]), input:not([type="hidden"]):not([disabled]), select:not([disabled]), textarea:not([disabled])')
      );
      if (!focusable.length) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    }
  });
});
