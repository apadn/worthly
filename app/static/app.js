/* 物值 Worthly - 前端交互 */
"use strict";

// ---------- 状态与工具 ----------
const state = {
  items: [],
  stats: null,
  editingId: null, // 编辑的物品 id，null 表示新增
  sellItemId: null, // 卖出弹窗对应的物品 id
};

const $ = (sel) => document.querySelector(sel);

function fmtMoney(n) {
  return "¥" + Number(n).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function fmtSignedMoney(n) {
  const v = Number(n);
  const sign = v > 0 ? "+" : v < 0 ? "-" : "";
  return sign + "¥" + Math.abs(v).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function profitClass(n) {
  if (n > 0) return "profit-pos";
  if (n < 0) return "profit-neg";
  return "";
}

function fmtInt(n) {
  return Number(n).toLocaleString("zh-CN");
}

function fmtDate(d) {
  return d ? d.replace(/-/g, "/") : "";
}

function showToast(msg) {
  const toast = $("#toast");
  toast.textContent = msg;
  toast.hidden = false;
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => (toast.hidden = true), 2600);
}

async function api(method, url, body) {
  const opts = { method, headers: { "Content-Type": "application/json" } };
  if (body !== undefined) opts.body = JSON.stringify(body);
  const resp = await fetch(url, opts);
  if (resp.status === 401) {
    window.location.replace("/login.html");
    throw new Error("登录已失效，请重新登录");
  }
  let data = null;
  try {
    data = await resp.json();
  } catch (_) {
    /* 忽略解析失败 */
  }
  if (resp.status === 403 && data && data.code === "setup_required") {
    window.location.replace("/setup.html");
    throw new Error("请先注册账号");
  }
  if (!resp.ok) {
    const detail = data && data.detail ? data.detail : `请求失败（${resp.status}）`;
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return data;
}

// ---------- 数据加载 ----------
async function loadData() {
  try {
    const [items, stats] = await Promise.all([api("GET", "/api/items"), api("GET", "/api/stats")]);
    state.items = items;
    state.stats = stats;
  } catch (e) {
    showToast("数据加载失败：" + e.message);
    return;
  }
  renderAll();
}

async function loadUser() {
  try {
    const data = await api("GET", "/api/auth/me");
    const name = data.username || "";
    $("#avatar-initial").textContent = name.slice(0, 1) || "·";
    $("#user-chip").title = name ? name + " · 点击修改密码" : "修改密码";
  } catch (_) {
    /* 401 已在 api() 中跳转 */
  }
}

// ---------- 渲染 ----------
function renderAll() {
  renderOverview();
  renderList();
  renderStats();
  renderProfit();
}

function renderOverview() {
  const s = state.stats || {
    total_items: 0,
    total_price: 0,
    avg_days_used: 0,
    total_days: 0,
    avg_daily_cost: 0,
    sold_count: 0,
    total_profit: 0,
    profit_rate: 0,
  };
  $("#stat-total").textContent = fmtInt(s.total_items);
  $("#stat-total-sub").textContent = s.total_items ? `共 ${s.total_items} 件物品` : "暂无数据";
  $("#stat-price").textContent = fmtMoney(s.total_price);
  $("#stat-days").textContent = fmtInt(s.avg_days_used);
  $("#stat-days-sub").textContent = `累计使用天数 ${fmtInt(s.total_days)} 天`;
  $("#stat-cost").innerHTML = fmtMoney(s.avg_daily_cost) + '<span class="stat-unit">/天</span>';

  const profitEl = $("#stat-profit");
  profitEl.textContent = fmtSignedMoney(s.total_profit || 0);
  profitEl.classList.remove("profit-pos", "profit-neg");
  if (s.total_profit > 0) profitEl.classList.add("profit-pos");
  if (s.total_profit < 0) profitEl.classList.add("profit-neg");
  $("#stat-profit-sub").textContent = s.total_sale_proceeds
    ? `已卖出 ${s.sold_count} 件 · 盈亏率 ${s.profit_rate}%`
    : "暂无卖出记录";

  const recent = state.items.slice(0, 5);
  const box = $("#recent-list");
  if (!recent.length) {
    box.innerHTML = '<p class="empty-hint">还没有添加任何物品，点击右上角「添加物品」开始记录吧。</p>';
    return;
  }
  box.innerHTML = recent
    .map(
      (it) => `
      <div class="recent-item">
        <div>
          <div class="ri-name">${escapeHtml(it.name)}</div>
          <div class="ri-info">${fmtDate(it.purchase_date)} 购入 · 已使用 ${fmtInt(it.days_used)} 天${saleHint(it)}</div>
        </div>
        <div class="ri-cost">${fmtMoney(it.daily_cost)}/天</div>
      </div>`
    )
    .join("");
}

function saleHint(it) {
  if (it.sold_out) return ` · 已卖出 ${fmtMoney(it.sale_total)}`;
  if (it.sale_count) return ` · 已回收 ${fmtMoney(it.sale_total)}`;
  return "";
}

function renderList() {
  const box = $("#item-grid");
  $("#list-count").textContent = state.items.length ? `共 ${state.items.length} 件` : "";
  if (!state.items.length) {
    box.innerHTML = '<p class="empty-hint">还没有添加任何物品，点击右上角「添加物品」开始记录吧。</p>';
    return;
  }
  box.innerHTML = state.items
    .map((it) => {
      const badge = it.sold_out
        ? '<span class="badge-sold">已卖出</span>'
        : it.is_partial_sold
        ? '<span class="badge-partial">部分卖出</span>'
        : "";
      const saleMeta = it.sale_count
        ? `<span class="meta-chip">卖出 ${fmtDate(it.sales[it.sales.length - 1].sold_date)}</span>
           <span class="meta-chip">已回收 ${fmtMoney(it.sale_total)}</span>`
        : "";
      const profitRow = it.sale_count
        ? `<div class="item-profit-row">
             <span>${it.sold_out ? "买卖盈亏" : "账面盈亏"}</span>
             <span class="item-profit-value ${profitClass(it.profit)}">${fmtSignedMoney(it.profit)}（${it.profit_rate > 0 ? "+" : ""}${it.profit_rate}%）</span>
           </div>`
        : "";
      const sellLabel = it.sold_out ? "卖出记录" : it.sale_count ? "继续卖出" : "登记卖出";
      return `
      <div class="item-card">
        <div class="item-head">
          <div class="item-name">${escapeHtml(it.name)}${badge}</div>
          <div class="item-price">${fmtMoney(it.price)}</div>
        </div>
        <div class="item-meta">
          <span class="meta-chip">${fmtDate(it.purchase_date)} 购入</span>
          <span class="meta-chip">已使用 ${fmtInt(it.days_used)} 天</span>
          ${saleMeta}
        </div>
        <div class="item-cost-row">
          <span class="item-cost-label">日均使用成本</span>
          <span class="item-cost">${fmtMoney(it.daily_cost)}/天</span>
        </div>
        ${profitRow}
        <div class="item-actions">
          <button class="btn-mini" data-edit="${it.id}">编辑</button>
          <button class="btn-mini" data-sell="${it.id}">${sellLabel}</button>
          <button class="btn-mini danger" data-delete="${it.id}">删除</button>
        </div>
      </div>`;
    })
    .join("");
}

function renderStats() {
  const box = $("#stats-list");
  if (!state.items.length) {
    box.innerHTML = '<p class="empty-hint">还没有添加任何物品，无法生成时长统计。</p>';
    $("#stats-note").textContent = "";
    return;
  }
  const sorted = [...state.items].sort((a, b) => b.days_used - a.days_used);
  const maxDays = sorted[0].days_used;
  $("#stats-note").textContent = `共 ${state.items.length} 件，按使用时长降序`;
  box.innerHTML = sorted
    .map((it) => {
      const pct = Math.max(Math.round((it.days_used / maxDays) * 100), 4);
      return `
      <div class="stat-row">
        <div class="stat-row-top">
          <div class="stat-row-name">${escapeHtml(it.name)}</div>
          <div class="stat-row-days">${fmtInt(it.days_used)} 天</div>
        </div>
        <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
        <div class="stat-row-meta">
          <span>${fmtDate(it.purchase_date)} 购入 · 价格 ${fmtMoney(it.price)}</span>
          <span>日均 ${fmtMoney(it.daily_cost)}/天</span>
        </div>
      </div>`;
    })
    .join("");
}

function renderProfit() {
  const s = state.stats || {};
  $("#pf-invest").textContent = fmtMoney(s.total_price || 0);
  $("#pf-proceeds").textContent = fmtMoney(s.total_sale_proceeds || 0);
  $("#pf-proceeds-sub").textContent = `已卖出 ${s.sold_count || 0} 件 · 部分卖出 ${s.partial_count || 0} 件 · 在持 ${s.holding_count || 0} 件`;

  const profitEl = $("#pf-profit");
  const profit = s.total_profit || 0;
  profitEl.textContent = fmtSignedMoney(profit);
  profitEl.classList.remove("profit-pos", "profit-neg");
  if (profit > 0) profitEl.classList.add("profit-pos");
  if (profit < 0) profitEl.classList.add("profit-neg");
  $("#pf-profit-sub").textContent = profit >= 0 ? "卖出合计 − 买入价（盈利）" : "卖出合计 − 买入价（亏损）";

  const rateEl = $("#pf-rate");
  rateEl.textContent = (s.profit_rate || 0) + "%";
  rateEl.classList.remove("profit-pos", "profit-neg");
  if (s.profit_rate > 0) rateEl.classList.add("profit-pos");
  if (s.profit_rate < 0) rateEl.classList.add("profit-neg");

  const sold = state.items.filter((it) => it.sale_count);
  const box = $("#profit-list");
  $("#profit-note").textContent = sold.length ? `共 ${sold.length} 件有卖出记录` : "";
  if (!sold.length) {
    box.innerHTML = '<p class="empty-hint">还没有卖出记录。在物品卡片上点「登记卖出」即可记录二手成交。</p>';
    return;
  }
  box.innerHTML = sold
    .map(
      (it) => `
      <div class="profit-row">
        <div class="pr-name">${escapeHtml(it.name)}${it.sold_out ? "" : '<span class="badge-partial">部分卖出</span>'}</div>
        <div class="pr-cell">买入价<strong>${fmtMoney(it.price)}</strong></div>
        <div class="pr-cell">卖出合计<strong>${fmtMoney(it.sale_total)}</strong></div>
        <div class="pr-cell">使用天数<strong>${fmtInt(it.days_used)} 天</strong></div>
        <div class="pr-profit ${profitClass(it.profit)}">${fmtSignedMoney(it.profit)}
          <small>${it.profit_rate > 0 ? "+" : ""}${it.profit_rate}% · ${fmtDate(it.sales[it.sales.length - 1].sold_date)} 卖出</small>
        </div>
      </div>`
    )
    .join("");
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// ---------- 视图切换 ----------
function switchView(view) {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === view);
  });
  document.querySelectorAll(".view").forEach((v) => {
    v.classList.toggle("active", v.id === "view-" + view);
  });
}

// ---------- 新增 / 编辑物品 ----------
function todayStr() {
  const d = new Date();
  const local = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
}

function openModal(id) {
  state.editingId = id ?? null;
  const modal = $("#modal");
  $("#modal-title").textContent = id ? "编辑物品" : "添加物品";
  $("#modal-error").hidden = true;
  const item = id ? state.items.find((it) => it.id === id) : null;
  $("#f-name").value = item ? item.name : "";
  $("#f-price").value = item ? item.price : "";
  $("#f-date").value = item ? item.purchase_date : "";
  modal.hidden = false;
  setTimeout(() => $("#f-name").focus(), 50);
}

function closeModal() {
  $("#modal").hidden = true;
  $("#item-form").reset();
  $("#modal-error").hidden = true;
}

async function saveItem(ev) {
  ev.preventDefault();
  const name = $("#f-name").value.trim();
  const price = parseFloat($("#f-price").value);
  const purchaseDate = $("#f-date").value;
  const errBox = $("#modal-error");

  if (!name || !price || price <= 0 || !purchaseDate) {
    errBox.textContent = "请填写完整且合法的信息（名称、正的价格、购买日期）。";
    errBox.hidden = false;
    return;
  }
  const body = { name, price, purchase_date: purchaseDate };
  try {
    if (state.editingId) {
      await api("PUT", "/api/items/" + state.editingId, body);
      showToast("已保存修改");
    } else {
      await api("POST", "/api/items", body);
      showToast("已添加物品");
    }
    closeModal();
    await loadData();
  } catch (e) {
    errBox.textContent = e.message;
    errBox.hidden = false;
  }
}

async function deleteItem(id) {
  const item = state.items.find((it) => it.id === id);
  const name = item ? item.name : "该物品";
  if (!window.confirm(`确定要删除「${name}」吗？删除后卖出记录一并消失，无法恢复。`)) return;
  try {
    await api("DELETE", "/api/items/" + id);
    showToast("已删除物品");
    await loadData();
  } catch (e) {
    showToast("删除失败：" + e.message);
  }
}

// ---------- 卖出记录 ----------
function openSellModal(id) {
  state.sellItemId = id;
  renderSellModal();
  $("#sell-modal").hidden = false;
  setTimeout(() => $("#s-date").focus(), 50);
}

function closeSellModal() {
  $("#sell-modal").hidden = true;
  state.sellItemId = null;
  $("#sale-form").reset();
  $("#sale-error").hidden = true;
}

function renderSellModal() {
  const item = state.items.find((it) => it.id === state.sellItemId);
  if (!item) {
    closeSellModal();
    return;
  }
  $("#sell-title").textContent = `${item.name} · 卖出记录`;

  const profitText = item.sale_count
    ? `<span class="${profitClass(item.profit)}">${fmtSignedMoney(item.profit)}（${item.profit_rate > 0 ? "+" : ""}${item.profit_rate}%）</span>`
    : "—";
  $("#sell-summary").innerHTML = `
    <div class="sum-cell"><span>买入价</span><strong>${fmtMoney(item.price)}</strong></div>
    <div class="sum-cell"><span>卖出合计</span><strong>${fmtMoney(item.sale_total)}</strong></div>
    <div class="sum-cell"><span>${item.sold_out ? "盈亏" : "账面盈亏"}</span><strong>${profitText}</strong></div>`;

  const list = $("#sell-list");
  if (!item.sale_count) {
    list.innerHTML = '<p class="sell-empty">还没有卖出记录，在下面登记第一笔。</p>';
  } else {
    list.innerHTML = item.sales
      .map(
        (s) => `
        <div class="sale-row">
          <div class="sale-main">
            <div class="sale-date">${fmtDate(s.sold_date)}</div>
            <div class="sale-sub">${escapeHtml(s.platform || "未填写平台")}${s.note ? " · " + escapeHtml(s.note) : ""}</div>
          </div>
          <div class="sale-price">${fmtMoney(s.price)}</div>
          <button class="btn-mini danger" data-del-sale="${s.id}" type="button">删除</button>
        </div>`
      )
      .join("");
  }

  $("#s-closed").checked = !!item.sold_out;
  if (!$("#s-date").value) $("#s-date").value = todayStr();
}

async function refreshSellModal() {
  await loadData();
  renderSellModal();
}

async function addSale(ev) {
  ev.preventDefault();
  const errBox = $("#sale-error");
  errBox.hidden = true;
  const soldDate = $("#s-date").value;
  const price = parseFloat($("#s-price").value);
  const closed = $("#s-closed").checked;

  if (!soldDate || !price || price <= 0) {
    errBox.textContent = "请填写卖出日期和正的卖出价格。";
    errBox.hidden = false;
    return;
  }
  const body = {
    sold_date: soldDate,
    price,
    platform: $("#s-platform").value.trim(),
    note: $("#s-note").value.trim(),
    sold_out: closed,
  };
  try {
    await api("POST", `/api/items/${state.sellItemId}/sales`, body);
    $("#s-price").value = "";
    $("#s-note").value = "";
    showToast(closed ? "已登记卖出，标记为全部卖出" : "已登记卖出");
    await refreshSellModal();
  } catch (e) {
    errBox.textContent = e.message;
    errBox.hidden = false;
  }
}

async function removeSale(saleId) {
  if (!window.confirm("确定删除这条卖出记录吗？")) return;
  try {
    await api("DELETE", `/api/items/${state.sellItemId}/sales/${saleId}`);
    showToast("已删除记录");
    await refreshSellModal();
  } catch (e) {
    showToast("删除失败：" + e.message);
  }
}

async function onClosedToggle(ev) {
  const want = ev.target.checked;
  const item = state.items.find((it) => it.id === state.sellItemId);
  if (!item) return;
  // 勾选随「登记卖出」一起提交，这里不单独请求；取消勾选则立即恢复在持
  if (want || !item.sold_out) return;
  try {
    await api("PUT", `/api/items/${state.sellItemId}/sold-out`, { sold_out: false });
    showToast("已恢复为在持");
    await refreshSellModal();
  } catch (e) {
    ev.target.checked = true;
    showToast(e.message);
  }
}

async function logout() {
  try {
    await api("POST", "/api/auth/logout");
  } catch (_) {
    /* 忽略 */
  }
  window.location.replace("/login.html");
}

// ---------- 修改密码 ----------
function openPwdModal() {
  $("#pwd-form").reset();
  $("#pwd-error").hidden = true;
  $("#pwd-modal").hidden = false;
  $("#p-cur").focus();
}

function closePwdModal() {
  $("#pwd-modal").hidden = true;
}

async function savePassword(ev) {
  ev.preventDefault();
  const errBox = $("#pwd-error");
  errBox.hidden = true;

  const next = $("#p-new").value;
  if (next.length < 8) {
    errBox.textContent = "新密码至少 8 位";
    errBox.hidden = false;
    return;
  }
  if (next !== $("#p-new2").value) {
    errBox.textContent = "两次输入的新密码不一致";
    errBox.hidden = false;
    return;
  }

  try {
    await api("POST", "/api/auth/password", {
      current_password: $("#p-cur").value,
      new_password: next,
    });
    closePwdModal();
    showToast("密码已更新");
  } catch (e) {
    errBox.textContent = e.message;
    errBox.hidden = false;
  }
}

// ---------- 事件绑定 ----------
document.addEventListener("DOMContentLoaded", () => {
  $("#nav").addEventListener("click", (e) => {
    const btn = e.target.closest(".nav-item");
    if (btn) switchView(btn.dataset.view);
  });

  $("#btn-add").addEventListener("click", () => openModal(null));
  $("#btn-logout").addEventListener("click", logout);
  $("#user-chip").addEventListener("click", openPwdModal);
  $("#pwd-close").addEventListener("click", closePwdModal);
  $("#pwd-cancel").addEventListener("click", closePwdModal);
  $("#pwd-form").addEventListener("submit", savePassword);
  $("#pwd-modal").addEventListener("click", (e) => {
    if (e.target === $("#pwd-modal")) closePwdModal();
  });
  $("#modal-close").addEventListener("click", closeModal);
  $("#modal-cancel").addEventListener("click", closeModal);
  $("#modal").addEventListener("click", (e) => {
    if (e.target === $("#modal")) closeModal();
  });

  $("#sell-close").addEventListener("click", closeSellModal);
  $("#sell-modal").addEventListener("click", (e) => {
    if (e.target === $("#sell-modal")) closeSellModal();
  });
  $("#sale-form").addEventListener("submit", addSale);
  $("#s-closed").addEventListener("change", onClosedToggle);
  $("#sell-list").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-del-sale]");
    if (btn) removeSale(Number(btn.dataset.delSale));
  });

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!$("#pwd-modal").hidden) closePwdModal();
    else if (!$("#sell-modal").hidden) closeSellModal();
    else if (!$("#modal").hidden) closeModal();
  });

  $("#item-form").addEventListener("submit", saveItem);

  $("#item-grid").addEventListener("click", (e) => {
    const editBtn = e.target.closest("[data-edit]");
    if (editBtn) {
      openModal(Number(editBtn.dataset.edit));
      return;
    }
    const sellBtn = e.target.closest("[data-sell]");
    if (sellBtn) {
      openSellModal(Number(sellBtn.dataset.sell));
      return;
    }
    const delBtn = e.target.closest("[data-delete]");
    if (delBtn) deleteItem(Number(delBtn.dataset.delete));
  });

  loadUser();
  loadData();
});
