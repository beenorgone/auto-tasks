'use strict';
(() => {
  const $ = id => document.getElementById(id), selected = new Set();
  let rows = [], busy = false, arranging = null, trashing = [], trashRoot = '', lastMeta = {};
  const NEW = '\u0000new';
  const text = (tag, value) => { const el = document.createElement(tag); el.textContent = value; return el; };
  const size = bytes => bytes < 1024 ? bytes + ' B' : bytes < 1048576 ? (bytes / 1024).toFixed(0) + ' KB' : (bytes / 1048576).toFixed(1) + ' MB';
  const short = row => row.path.split('/').slice(-3).join('/');

  async function api(payload, renewed = false) {
    const response = await fetch('/api/erp-local', payload
      ? { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': window.docsyncLocalToken }, body: JSON.stringify(payload) }
      : { cache: 'no-store' });
    const data = await response.json();
    if (response.status === 403 && data.code === 'local_token_expired' && !renewed) {
      const session = await fetch('/api/session', { cache: 'no-store', headers: { 'X-DocSync-Session': 'renew' } });
      if (!session.ok) throw new Error('Không khôi phục được phiên. Tải lại trang để tiếp tục.');
      window.docsyncLocalToken = (await session.json()).token;
      return api(payload, true); // server từ chối trước khi làm gì
    }
    if (!response.ok) throw new Error(data.message || 'Không xử lý được yêu cầu.');
    return data;
  }
  function feedback(message, error = false) { $('feedback').textContent = message; $('feedback').classList.toggle('error', error); }
  async function operation(fn, note) {
    if (busy) return;
    busy = true;
    document.querySelectorAll('button').forEach(b => { b.disabled = true; });
    if (note) feedback(note);
    try { await fn(); } catch (error) { feedback(error.message, true); $('arrange-feedback').textContent = error.message; }
    finally { busy = false; document.querySelectorAll('button').forEach(b => { b.disabled = false; }); }
  }
  function count() { $('count').textContent = `${selected.size}/${rows.length} mục`; }

  function render(data) {
    rows = data.items; trashRoot = data.trash;
    lastMeta = { scanned_at: data.scanned_at, total: data.total, zones: data.zones };
    for (const id of [...selected]) if (!rows.some(row => row.id === id)) selected.delete(id);
    $('scope').textContent = data.scanned_at
      ? `Quét lúc ${new Date(data.scanned_at).toLocaleString('vi-VN')} · ${data.total} mục chưa có trên Drive · ${data.zones.length} vùng ERP` + (data.total > rows.length ? ` · hiện ${rows.length} mục mới nhất` : '')
      : `Chưa quét. Bấm 🔎 Quét lại (khoảng 30–60 giây, đọc danh sách ${data.zones.length} vùng trên Drive).`;
    const list = $('list');
    list.replaceChildren();
    if (data.scanned_at && !rows.length) list.append(text('p', '✅ Không có mục nào chỉ nằm trên máy.'));
    for (const row of rows) {
      const card = text('article', ''); card.className = 'card';
      const check = document.createElement('input'); check.type = 'checkbox'; check.checked = selected.has(row.id);
      check.setAttribute('aria-label', 'Chọn ' + row.path);
      check.onchange = () => { check.checked ? selected.add(row.id) : selected.delete(row.id); count(); };
      const body = text('div', '');
      const head = text('div', '');
      const badge = text('span', row.status === 'changed' ? 'Đã sửa trên máy' : row.status === 'elsewhere'
        ? 'Đã có trên Drive (chỗ khác) — nên xoá' : row.kind === 'dir' ? 'Thư mục mới' : 'File mới');
      badge.className = 'badge' + (row.status === 'changed' ? ' changed' : row.status === 'elsewhere' ? ' elsewhere' : '');
      head.append(badge, text('span', (row.kind === 'dir' ? '📁 ' : '') + short(row)));
      head.className = 'path';
      body.append(head, text('small', row.path), text('small',
        `${row.count} file · ${size(row.bytes)} · sửa ${new Date(row.mtime).toLocaleString('vi-VN')}${row.po ? ' · ' + row.po : ''}`));
      if (row.kind === 'dir') body.append(text('small', row.sample.join(', ') + (row.count > row.sample.length ? ' …' : '')));
      if (row.status === 'elsewhere') {
        const details = document.createElement('details');
        details.append(text('summary', `Vị trí đã lưu trên Drive · ${row.drive_matches?.length || 0} file trùng nội dung (MD5)`));
        for (const match of row.drive_matches || []) {
          details.append(text('small', 'Trên máy: ' + match.local_path));
          for (const copy of match.copies) {
            const line = text('small', 'Drive: ');
            if (copy.url && /^https:\/\/drive\.google\.com\/file\/d\//.test(copy.url)) {
              const link = text('a', copy.path); link.href = copy.url;
              link.target = '_blank'; link.rel = 'noopener noreferrer'; line.append(link);
            } else line.append(text('span', copy.path));
            details.append(line);
          }
        }
        if (!row.drive_matches?.length) details.append(text('small', 'Bấm Quét lại để lấy vị trí và link Drive.'));
        body.append(details);
      }
      const actions = text('div', ''); actions.className = 'actions';
      const btn = (label, cls, fn) => { const b = text('button', label); if (cls) b.className = cls; b.onclick = fn; actions.append(b); };
      btn('⬆️ Đẩy lên', '', () => doPush([row.id]));
      btn('📂 Sắp xếp rồi đẩy', 'secondary', () => openArrange(row));
      btn('🗑 Xoá', 'danger', () => openTrash([row.id]));
      card.append(check, body, actions);
      list.append(card);
    }
    $('all').checked = rows.length > 0 && selected.size === rows.length;
    count();
  }
  function done(data) { render(data); feedback((data.messages || []).join('\n') || 'Xong.', (data.messages || []).some(m => m.startsWith('⚠️'))); }
  function chosen() { if (!selected.size) throw new Error('Chọn ít nhất một mục.'); return [...selected]; }

  function doPush(ids) { operation(async () => done(await api({ action: 'push', ids })), 'Đang đẩy lên Drive…'); }
  function openTrash(ids) {
    trashing = ids;
    $('trash-summary').textContent = ids.map(id => rows.find(r => r.id === id)).map(r => `${r.path} (${r.count} file)`).join('\n');
    $('trash-root').textContent = trashRoot;
    $('trash-dialog').showModal();
  }
  function arrangePreview() {
    const row = arranging; if (!row) return;
    const folder = $('arrange-folder').value === NEW ? $('arrange-custom').value.trim() : $('arrange-folder').value;
    const name = $('arrange-name').value.trim() || row.path.split('/').pop();
    $('arrange-preview').textContent = [row.zone, row.anchor, folder, name].filter(Boolean).join('/');
  }
  function openArrange(row) {
    arranging = row;
    $('arrange-item').textContent = `${row.kind === 'dir' ? '📁 ' : ''}${row.path} (${row.count} file)`;
    $('arrange-anchor').textContent = row.anchor || 'vùng ERP';
    const select = $('arrange-folder'); select.replaceChildren();
    select.add(new Option('📁 Thư mục của bản ghi', ''));
    for (const folder of row.folders) select.add(new Option('📁 ' + folder, folder));
    select.add(new Option('✏️ Thư mục mới…', NEW));
    $('arrange-custom').value = ''; $('arrange-name').value = ''; $('arrange-custom-label').hidden = true;
    $('arrange-feedback').textContent = '';
    arrangePreview();
    $('arrange-dialog').showModal();
  }
  $('arrange-folder').onchange = () => { $('arrange-custom-label').hidden = $('arrange-folder').value !== NEW; arrangePreview(); };
  $('arrange-custom').oninput = arrangePreview;
  $('arrange-name').oninput = arrangePreview;
  $('arrange-cancel').onclick = () => $('arrange-dialog').close();
  $('arrange-confirm').onclick = () => operation(async () => {
    const folder = $('arrange-folder').value === NEW ? $('arrange-custom').value.trim() : $('arrange-folder').value;
    if ($('arrange-folder').value === NEW && !folder) throw new Error('Gõ tên thư mục mới.');
    const data = await api({ action: 'arrange', id: arranging.id, folder, name: $('arrange-name').value.trim() });
    $('arrange-dialog').close();
    done(data);
  }, 'Đang chuyển rồi đẩy lên Drive…');
  $('trash-cancel').onclick = () => $('trash-dialog').close();
  $('trash-confirm').onclick = () => operation(async () => {
    $('trash-dialog').close();
    done(await api({ action: 'trash', ids: trashing }));
  });
  $('scan').onclick = () => operation(async () => { render(await api({ action: 'scan' })); feedback(''); }, 'Đang đọc danh sách trên Drive và so với máy…');
  $('all').onchange = () => { selected.clear(); if ($('all').checked) rows.forEach(r => selected.add(r.id)); render({ ...lastMeta, items: rows, trash: trashRoot }); };
  $('push-selected').onclick = () => { try { doPush(chosen()); } catch (e) { feedback(e.message, true); } };
  $('trash-selected').onclick = () => { try { openTrash(chosen()); } catch (e) { feedback(e.message, true); } };
  operation(async () => render(await api()));
})();
