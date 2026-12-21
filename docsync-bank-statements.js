'use strict';
(() => {
  const el = id => document.getElementById(id), dialog = el('source-dialog'), form = el('source-form');
  const text = (tag, value) => { const node = document.createElement(tag); node.textContent = value; return node; };
  let data = { files: [], sources: [], states: {} };
  async function api(payload, renewed = false) {
    const response = await fetch('/api/bank-statements', payload ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': window.docsyncLocalToken }, body: JSON.stringify(payload) } : { cache: 'no-store' });
    const result = await response.json();
    if (response.status === 403 && result.code === 'local_token_expired' && !renewed) {
      const session = await fetch('/api/session', { headers: { 'X-DocSync-Session': 'renew' } });
      if (!session.ok) throw new Error('Cần tải lại trang để mở phiên mới.');
      window.docsyncLocalToken = (await session.json()).token;
      return api(payload, true);
    }
    if (!response.ok) throw new Error(result.message || 'Không đọc được nguồn sao kê.');
    return result;
  }
  function renderFiles() {
    el('files').replaceChildren();
    const term = el('search').value.toLocaleLowerCase('vi');
    data.files.filter(row => `${row.source_label} ${row.path} ${row.outcome}`.toLocaleLowerCase('vi').includes(term)).forEach(row => {
      const tr = document.createElement('tr');
      tr.append(text('td', row.source_label + ' / ' + row.path), text('td', data.states[row.state] || row.state), text('td', row.outcome || 'Chờ lượt xử lý'));
      if (/\.(xlsx|csv)$/i.test(row.path) && row.state !== 'sending') {
        const button = text('button', 'Force đọc lại');
        button.addEventListener('click', () => {
          el('force-file').textContent = row.source_label + ' / ' + row.path;
          el('force-confirmed').checked = false;
          el('force-form').dataset.source = row.source_id;
          el('force-form').dataset.path = row.path;
          el('force-dialog').showModal();
        });
        tr.lastChild.append(document.createElement('br'), button);
      }
      el('files').append(tr);
    });
  }
  function edit(source = {}) {
    form.reset();
    el('source-feedback').textContent = '';
    ['id', 'label', 'path'].forEach(key => { form.elements[key].value = source[key] || ''; });
    form.elements.enabled.checked = Boolean(source.enabled);
    form.elements.path.readOnly = Boolean(source.id);
    dialog.showModal();
  }
  async function load(payload) {
    document.querySelectorAll('button').forEach(button => { button.disabled = true; });
    try {
      data = await api(payload);
      el('sources').replaceChildren();
      data.sources.forEach(source => {
        const card = text('section', ''); card.className = 'card';
        card.append(text('h2', source.label), text('p', source.path), text('p', source.erp_source_id ? (source.remote_enabled ? 'Kế toán: đang bật' : 'Kế toán: đang tắt') : 'Chưa liên kết nguồn Kế toán — cần đồng bộ'), text('p', source.enabled ? 'Máy đã cấp quyền đọc' : 'Máy chưa cấp quyền đọc'), text('p', source.last_scan ? 'Quét đủ gần nhất: ' + new Date(source.last_scan * 1000).toLocaleString('vi') : 'Chưa quét'), text('p', source.error));
        if (source.request_status) card.append(text('p', 'Lượt yêu cầu: ' + ({ running: 'đang xử lý', done: 'xong vòng xử lý', error: 'cần xử lý lỗi', stopped: 'đã dừng' }[source.request_status] || source.request_status)));
        const button = text('button', 'Quyền đọc trên máy'); button.addEventListener('click', () => edit(source)); card.append(button);
        const retry = text('button', 'Chạy ngay trên desktop'); retry.addEventListener('click', () => load({ action: 'run', id: source.id })); card.append(retry);
        el('sources').append(card);
      });
      el('counts').textContent = Object.entries(data.counts).map(([key, value]) => `${data.states[key] || key}: ${value}`).join(' · ') || 'Chưa nhận file. Thêm nguồn và bật khi sẵn sàng.';
      renderFiles();
      el('feedback').textContent = 'Đã cập nhật. Lịch chạy do watcher DocSync xử lý; bảng chỉ hiển thị 100 file gần nhất.';
      return true;
    } catch (error) { el('feedback').textContent = error.message; el('source-feedback').textContent = error.message; return false; }
    finally { document.querySelectorAll('button').forEach(button => { button.disabled = false; }); }
  }
  el('sync').addEventListener('click', () => load({ action: 'sync' }));
  el('close').addEventListener('click', () => dialog.close());
  el('refresh').addEventListener('click', () => load());
  el('search').addEventListener('input', renderFiles);
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const saved = await load({ action: 'save', kind: 'local', id: form.elements.id.value, label: form.elements.label.value, path: form.elements.path.value, enabled: form.elements.enabled.checked });
    if (saved) dialog.close();
  });
  el('force-close').addEventListener('click', () => el('force-dialog').close());
  el('force-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (!el('force-confirmed').checked) return;
    const form = event.currentTarget;
    if (await load({ action: 'force_file', id: form.dataset.source, path: form.dataset.path, confirmed: true })) el('force-dialog').close();
  });
  load();
})();
