'use strict';

const catalogPath = '/api/admin/product-catalog';
const token = localStorage.getItem('token');
const byId = id => document.getElementById(id);
const status = byId('catalogStatus');
const knowledgeID = byId('catalogKnowledgeId');
const checks = byId('editionChecks');
const saveScope = byId('saveScope');
let loadedKnowledgeID = '';
let catalogRequest = 0;
let loadedOrderID = '';
const orderID = byId('catalogOrderId');
const orderEdition = byId('orderEdition');
const saveOrder = byId('saveOrder');

function resetOrder() {
  loadedOrderID = '';
  orderEdition.disabled = true;
  saveOrder.disabled = true;
  byId('orderInfo').textContent = '';
}

async function requestCatalog(suffix = '', method = 'GET', payload) {
  const response = await fetch(catalogPath + suffix, {
    method, headers: {Authorization: 'Bearer ' + token, 'Content-Type': 'application/json'},
    body: payload === undefined ? undefined : JSON.stringify(payload),
    signal: AbortSignal.timeout(10000),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === 'string' ? error.detail : '操作失败，请检查输入');
  }
  return response.json();
}

function resetScope() {
  loadedKnowledgeID = '';
  checks.disabled = true;
  saveScope.disabled = true;
}

async function loadCatalog(id = '') {
  const request = ++catalogRequest;
  const current = () => request === catalogRequest && (!id || knowledgeID.value.trim() === id);
  let data;
  try {
    data = await requestCatalog(id ? '?knowledge_id=' + encodeURIComponent(id) : '');
  } catch (error) {
    if (current()) throw error;
    return false;
  }
  if (!current()) return false;

  const products = new Map(data.products.map(product => [product.id, product.name]));
  const label = edition => products.get(edition.product_id) + ' · ' + edition.name;
  byId('editionProduct').replaceChildren(...data.products.map(p => new Option(p.name, p.id)));
  resetOrder();
  orderEdition.replaceChildren(
    new Option('撤销关联', ''), ...data.editions.map(e => new Option(label(e), e.id)),
  );
  checks.replaceChildren(checks.querySelector('legend'));
  for (const edition of data.editions) {
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.value = edition.id;
    checkbox.checked = data.edition_ids.includes(edition.id);
    const row = document.createElement('label');
    row.append(checkbox, document.createTextNode(label(edition)));
    checks.appendChild(row);
  }
  if (id) {
    loadedKnowledgeID = id;
    checks.disabled = false;
    saveScope.disabled = false;
  }
  return true;
}

function bindForm(id, submit) {
  const form = byId(id);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('[type=submit]');
    if (button.disabled) return;
    button.disabled = true;
    try {
      await submit(Object.fromEntries(new FormData(form)));
      status.textContent = '已保存';
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = (id === 'knowledgeForm' && !loadedKnowledgeID) ||
        (id === 'orderForm' && !loadedOrderID);
    }
  });
}

bindForm('productForm', async data => {
  await requestCatalog('/products', 'POST', data);
  await loadCatalog(loadedKnowledgeID);
});
bindForm('editionForm', async data => {
  await requestCatalog('/editions', 'POST', data);
  await loadCatalog(loadedKnowledgeID);
});
bindForm('orderForm', async data => {
  if (data.order_id.trim() !== loadedOrderID) throw new Error('请先核对订单');
  await requestCatalog('/order', 'PUT', {...data, edition_id: data.edition_id || null});
  resetOrder();
});
orderID.addEventListener('input', resetOrder);
byId('readOrder').addEventListener('click', async () => {
  resetOrder();
  const id = orderID.value.trim();
  if (!id) return;
  const button = byId('readOrder');
  button.disabled = true;
  try {
    const order = await requestCatalog('/order/' + encodeURIComponent(id));
    if (orderID.value.trim() !== id) return;
    byId('orderInfo').textContent = (order.customer || order.user_id) + ' · ' + order.id +
      ' · 原订单档位 ' + order.product_tier + ' · ' + order.status +
      ' · 到期 ' + new Date(order.expires_at * 1000).toLocaleDateString();
    orderEdition.value = order.edition_id || '';
    loadedOrderID = id;
    orderEdition.disabled = false;
    saveOrder.disabled = false;
  } catch (error) {
    status.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});
bindForm('knowledgeForm', async data => {
  if (data.knowledge_id.trim() !== loadedKnowledgeID) throw new Error('请先读取资料的适用范围');
  const editionIDs = Array.from(checks.querySelectorAll('input:checked'), input => input.value);
  await requestCatalog('/knowledge', 'PUT', {knowledge_id: loadedKnowledgeID, edition_ids: editionIDs});
});
knowledgeID.addEventListener('input', () => {
  resetScope();
  status.textContent = '';
});
byId('readScope').addEventListener('click', async () => {
  resetScope();
  const id = knowledgeID.value.trim();
  if (!id) return;
  try {
    if (await loadCatalog(id)) status.textContent = '已读取资料范围';
  } catch (error) {
    status.textContent = error.message;
  }
});

if (token) {
  loadCatalog().then(applied => {
    if (applied) status.textContent = '';
  }).catch(error => { status.textContent = error.message; });
} else {
  location.replace('/login');
}
