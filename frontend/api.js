/* api.js — shared across all pages */

const API = {
  auth: '/auth',
  items: '/items',
  search: '/search',
  notify: '/notify'
};

function getToken() { return localStorage.getItem('cf_token'); }
function getUser()  { return JSON.parse(localStorage.getItem('cf_user') || 'null'); }
function isLoggedIn() { return !!getToken(); }

function logout() {
  localStorage.removeItem('cf_token');
  localStorage.removeItem('cf_user');
  window.location.href = '/login.html';
}

async function apiFetch(url, options = {}) {
  const token = getToken();
  const headers = { 'Content-Type': 'application/json', ...(options.headers || {}) };
  if (token) headers['Authorization'] = `Bearer ${token}`;
  const res = await fetch(url, { ...options, headers });
  if (res.status === 401) { logout(); throw new Error('Session expired'); }
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Request failed' }));
    throw new Error(err.detail || 'Request failed');
  }
  return res.json();
}

function showToast(msg, type = 'success') {
  let t = document.getElementById('toast');
  if (!t) { t = document.createElement('div'); t.id = 'toast'; document.body.appendChild(t); }
  t.textContent = msg;
  t.className = `show ${type}`;
  clearTimeout(t._timer);
  t._timer = setTimeout(() => t.className = '', 3000);
}

function formatDate(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });
}

function timeAgo(iso) {
  const diff = Date.now() - new Date(iso);
  const m = Math.floor(diff / 60000);
  if (m < 1) return 'just now';
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.floor(h / 24)}d ago`;
}

function itemCard(item, opts = {}) {
  const statusClass = `badge-${item.status}`;
  const canEdit = opts.showActions && getUser()?.id === item.user_id;
  return `
    <div class="card" style="cursor:pointer" onclick="window.location='/item.html?id=${item.id}'">
      <div style="display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:12px">
        <span class="badge ${statusClass}">${item.status}</span>
        <span style="font-size:12px;color:var(--muted)">${timeAgo(item.created_at)}</span>
      </div>
      <h3 style="font-family:'Syne',sans-serif;font-size:17px;font-weight:600;margin-bottom:6px">${escHtml(item.title)}</h3>
      <p style="color:var(--muted);font-size:13px;margin-bottom:12px;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden">${escHtml(item.description)}</p>
      <div style="display:flex;gap:12px;font-size:12px;color:var(--muted)">
        <span>📍 ${escHtml(item.location)}</span>
        <span>🏷️ ${item.category.replace('_', ' ')}</span>
        <span>📅 ${formatDate(item.date)}</span>
      </div>
      ${canEdit ? `
      <div style="display:flex;gap:8px;margin-top:16px" onclick="event.stopPropagation()">
        <a href="/post-item.html?edit=${item.id}" class="btn btn-ghost" style="font-size:12px;padding:6px 14px">Edit</a>
        <button class="btn btn-danger" style="font-size:12px;padding:6px 14px" onclick="deleteItem('${item.id}')">Delete</button>
        ${item.status !== 'claimed' ? `<button class="btn btn-success" style="font-size:12px;padding:6px 14px" onclick="claimItem('${item.id}')">Mark Claimed</button>` : ''}
      </div>` : ''}
    </div>`;
}

function escHtml(str) {
  return String(str || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

// Fixed: API returns unread_count not unread
async function loadNavNotifCount() {
  const badge = document.getElementById('notif-badge');
  if (!badge || !isLoggedIn()) return;
  try {
    const data = await apiFetch(`${API.notify}/me`);
    const count = data.unread_count || 0;
    if (count > 0) {
      badge.textContent = count > 9 ? '9+' : count;
      badge.style.display = 'flex';
    }
  } catch (_) {}
}

function buildNav(activePage) {
  const user = getUser();
  const navEl = document.getElementById('main-nav');
  if (!navEl) return;
  navEl.innerHTML = `
    <a href="/" class="nav-logo">Cloud<span>Find</span></a>
    <a href="/" class="nav-link ${activePage==='home'?'active':''}">Home</a>
    <a href="/search.html" class="nav-link ${activePage==='search'?'active':''}">Search</a>
    ${user ? `
      <a href="/post-item.html?type=lost" class="nav-link ${activePage==='post'?'active':''}">Report Lost</a>
      <a href="/post-item.html?type=found" class="nav-link">Report Found</a>
      <a href="/my-items.html" class="nav-link ${activePage==='mine'?'active':''}">My Items</a>
      <a href="/notifications.html" id="bell-btn"><span>🔔</span><span id="notif-badge"></span></a>
      <span style="font-size:13px;color:var(--muted)">${escHtml(user.name)}</span>
      <button class="nav-btn outline" onclick="logout()">Logout</button>
    ` : `
      <a href="/login.html" class="nav-btn outline ${activePage==='login'?'active':''}">Login</a>
      <a href="/login.html?tab=register" class="nav-btn">Register</a>
    `}
  `;
  loadNavNotifCount();
}
