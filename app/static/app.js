/* 物值 Worthly - 前端交互 */
"use strict";

// ---------- 状态与工具 ----------
const state = {
  items: [],
  stats: null,
  editingId: null, // 编辑的物品 id，null 表示新增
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
  return d.replace(/-/g, "/");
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
  let data = null;
  try {
    data = await resp.json();
  } catch (_) {
    /* 忽略解析失败 */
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
  $("#stat-profit-sub").textContent = s.sold_count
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
          <div class="ri-info">${fmtDate(it.purchase_date)} 购入 · 已使用 ${fmtInt(it.days_used)} 天</div>
        </div>
        <div class="ri-cost">${fmtMoney(it.daily_cost)}/天</div>
      </div>`
    )
    .join("");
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
      const soldBadge = it.is_sold ? '<span class="badge-sold">已卖出</span>' : "";
      const soldMeta = it.is_sold
        ? `<span class="meta-chip">${fmtDate(it.sold_date)} 卖出</span>`
        : "";
      const profitRow = it.is_sold
        ? `<div class="item-profit-row">
             <span>买卖盈亏</span>
             <span class="item-profit-value ${profitClass(it.profit)}">${fmtSignedMoney(it.profit)}（${it.profit_rate > 0 ? "+" : ""}${it.profit_rate}%）</span>
           </div>`
        : "";
      return `
      <div class="item-card">
        <div class="item-head">
          <div class="item-name">${escapeHtml(it.name)}${soldBadge}</div>
          <div class="item-price">${fmtMoney(it.price)}</div>
        </div>
        <div class="item-meta">
          <span class="meta-chip">${fmtDate(it.purchase_date)} 购入</span>
          <span class="meta-chip">已使用 ${fmtInt(it.days_used)} 天</span>
          ${soldMeta}
        </div>
        <div class="item-cost-row">
          <span class="item-cost-label">日均使用成本</span>
          <span class="item-cost">${fmtMoney(it.daily_cost)}/天</span>
        </div>
        ${profitRow}
        <div class="item-actions">
          <button class="btn-mini" data-edit="${it.id}">编辑</button>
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
  $("#pf-proceeds-sub").textContent = `已卖出 ${s.sold_count || 0} 件 · 在持 ${s.holding_count || 0} 件`;

  const profitEl = $("#pf-profit");
  const profit = s.total_profit || 0;
  profitEl.textContent = fmtSignedMoney(profit);
  profitEl.classList.remove("profit-pos", "profit-neg");
  if (profit > 0) profitEl.classList.add("profit-pos");
  if (profit < 0) profitEl.classList.add("profit-neg");
  $("#pf-profit-sub").textContent = profit >= 0 ? "卖出价 − 买入价（盈利）" : "卖出价 − 买入价（亏损）";

  const rateEl = $("#pf-rate");
  rateEl.textContent = (s.profit_rate || 0) + "%";
  rateEl.classList.remove("profit-pos", "profit-neg");
  if (s.profit_rate > 0) rateEl.classList.add("profit-pos");
  if (s.profit_rate < 0) rateEl.classList.add("profit-neg");

  const sold = state.items.filter((it) => it.is_sold);
  const box = $("#profit-list");
  $("#profit-note").textContent = sold.length ? `共 ${sold.length} 件已卖出` : "";
  if (!sold.length) {
    box.innerHTML = '<p class="empty-hint">还没有卖出记录。编辑物品并勾选「已卖出」即可登记成交价。</p>';
    return;
  }
  box.innerHTML = sold
    .map(
      (it) => `
      <div class="profit-row">
        <div class="pr-name">${escapeHtml(it.name)}</div>
        <div class="pr-cell">买入价<strong>${fmtMoney(it.price)}</strong></div>
        <div class="pr-cell">卖出价<strong>${fmtMoney(it.sale_price)}</strong></div>
        <div class="pr-cell">使用天数<strong>${fmtInt(it.days_used)} 天</strong></div>
        <div class="pr-profit ${profitClass(it.profit)}">${fmtSignedMoney(it.profit)}
          <small>${it.profit_rate > 0 ? "+" : ""}${it.profit_rate}% · ${fmtDate(it.sold_date)} 卖出</small>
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

// ---------- 弹窗与表单 ----------
function todayStr() {
  const d = new Date();
  const local = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
  return local.toISOString().slice(0, 10);
}

function toggleSoldFields() {
  const sold = $("#f-sold").checked;
  $("#sold-fields").hidden = !sold;
  if (sold && !$("#f-sold-date").value) {
    $("#f-sold-date").value = todayStr();
  }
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
  const isSold = item ? !!item.is_sold : false;
  $("#f-sold").checked = isSold;
  $("#f-sold-date").value = item && item.sold_date ? item.sold_date : "";
  $("#f-sale-price").value = item && item.sale_price != null ? item.sale_price : "";
  toggleSoldFields();
  modal.hidden = false;
  setTimeout(() => $("#f-name").focus(), 50);
}

function closeModal() {
  $("#modal").hidden = true;
  $("#item-form").reset();
  $("#sold-fields").hidden = true;
  $("#modal-error").hidden = true;
}

async function saveItem(ev) {
  ev.preventDefault();
  const name = $("#f-name").value.trim();
  const price = parseFloat($("#f-price").value);
  const purchaseDate = $("#f-date").value;
  const isSold = $("#f-sold").checked;
  const soldDate = $("#f-sold-date").value;
  const salePrice = parseFloat($("#f-sale-price").value);
  const errBox = $("#modal-error");

  if (!name || !price || price <= 0 || !purchaseDate) {
    errBox.textContent = "请填写完整且合法的信息（名称、正的价格、购买日期）。";
    errBox.hidden = false;
    return;
  }
  if (isSold && (!soldDate || !salePrice || salePrice <= 0)) {
    errBox.textContent = "已卖出时需填写卖出日期和正的卖出价格。";
    errBox.hidden = false;
    return;
  }
  if (isSold && soldDate < purchaseDate) {
    errBox.textContent = "卖出日期不能早于购买日期。";
    errBox.hidden = false;
    return;
  }
  const body = {
    name,
    price,
    purchase_date: purchaseDate,
    sold_date: isSold ? soldDate : null,
    sale_price: isSold ? salePrice : null,
  };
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
  if (!window.confirm(`确定要删除「${name}」吗？删除后无法恢复。`)) return;
  try {
    await api("DELETE", "/api/items/" + id);
    showToast("已删除物品");
    await loadData();
  } catch (e) {
    showToast("删除失败：" + e.message);
  }
}

// ---------- 事件绑定 ----------
document.addEventListener("DOMContentLoaded", () => {
  $("#nav").addEventListener("click", (e) => {
    const btn = e.target.closest(".nav-item");
    if (btn) switchView(btn.dataset.view);
  });

  $("#btn-add").addEventListener("click", () => openModal(null));
  $("#modal-close").addEventListener("click", closeModal);
  $("#modal-cancel").addEventListener("click", closeModal);
  $("#modal").addEventListener("click", (e) => {
    if (e.target === $("#modal")) closeModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("#modal").hidden) closeModal();
  });
  $("#item-form").addEventListener("submit", saveItem);
  $("#f-sold").addEventListener("change", toggleSoldFields);

  $("#item-grid").addEventListener("click", (e) => {
    const editBtn = e.target.closest("[data-edit]");
    if (editBtn) {
      openModal(Number(editBtn.dataset.edit));
      return;
    }
    const delBtn = e.target.closest("[data-delete]");
    if (delBtn) deleteItem(Number(delBtn.dataset.delete));
  });

  loadData();
});
