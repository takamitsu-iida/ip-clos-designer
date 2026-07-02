/**
 * app.js — アプリ初期化・ノード検索
 */
const App = (() => {

  let _elements = null;

  // ---- 初期化 --------------------------------------------------------------
  async function init() {
    cytoscape.use(cytoscapeDagre);

    View3D.init('pane-3d');
    View2D.init('cy-container');

    Sync.on('statusMessage', msg => {
      document.getElementById('statusbar').textContent = msg;
    });

    // topologyReloaded で検索用 elements を更新
    Sync.on('topologyReloaded', elements => { _elements = elements; });

    _initResizer();
    _initSearch();
    Design.init();
  }

  // ---- ノード検索 ---------------------------------------------------------
  function searchNode(query) {
    if (!_elements || !query.trim()) return;
    const q = query.trim().toLowerCase();
    const match = _elements.nodes.find(n =>
      n.data.id.toLowerCase().includes(q) ||
      (n.data.label || '').toLowerCase().includes(q)
    );
    if (!match) {
      Sync.emit('statusMessage', `"${query}" は見つかりませんでした`);
      return;
    }
    Sync.emit('nodeSelected', match.data.id);
    View3D.focusNode(match.data.id);
  }

  // ---- 検索補完 -----------------------------------------------------------
  function _initSearch() {
    const input = document.getElementById('search-input');
    const list  = document.getElementById('search-suggestions');
    let activeIdx = -1;

    function _suggestions(q) {
      if (!_elements || !q) return [];
      const lower = q.toLowerCase();
      return _elements.nodes
        .filter(n =>
          n.data.id.toLowerCase().includes(lower) ||
          (n.data.label || '').toLowerCase().includes(lower)
        )
        .slice(0, 15)
        .map(n => n.data.id);
    }

    function _render(ids) {
      list.innerHTML = ids
        .map(id => `<li data-id="${htmlEscape(id)}">${htmlEscape(id)}</li>`)
        .join('');
      list.classList.toggle('open', ids.length > 0);
      activeIdx = -1;
    }

    function _close() {
      list.classList.remove('open');
      list.innerHTML = '';
      activeIdx = -1;
    }

    function _setActive(items, idx) {
      items.forEach((li, i) => li.classList.toggle('active', i === idx));
      if (idx >= 0 && items[idx]) {
        input.value = items[idx].dataset.id;
        items[idx].scrollIntoView({ block: 'nearest' });
      }
    }

    input.addEventListener('input', () => {
      _render(_suggestions(input.value.trim()));
    });

    input.addEventListener('keydown', e => {
      const items = [...list.querySelectorAll('li')];
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        activeIdx = Math.min(activeIdx + 1, items.length - 1);
        _setActive(items, activeIdx);
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        activeIdx = Math.max(activeIdx - 1, -1);
        _setActive(items, activeIdx);
      } else if (e.key === 'Enter') {
        _close();
        searchNode(input.value);
      } else if (e.key === 'Escape') {
        _close();
      }
    });

    input.addEventListener('blur', () => setTimeout(_close, 150));

    list.addEventListener('mousedown', e => {
      const li = e.target.closest('li');
      if (!li) return;
      e.preventDefault();
      input.value = li.dataset.id;
      _close();
      searchNode(li.dataset.id);
    });

    document.getElementById('btn-search').addEventListener('click', () => {
      _close();
      searchNode(input.value);
    });
  }

  // ---- ペインリサイザー ---------------------------------------------------
  function _initResizer() {
    const resizer = document.getElementById('resizer');
    const left    = document.getElementById('pane-3d-wrapper');
    const right   = document.getElementById('pane-2d');
    const main    = document.getElementById('main');
    let dragging  = false;

    resizer.addEventListener('mousedown', () => {
      dragging = true;
      document.body.style.cursor     = 'col-resize';
      document.body.style.userSelect = 'none';
    });

    document.addEventListener('mousemove', e => {
      if (!dragging) return;
      const rect = main.getBoundingClientRect();
      const pct  = Math.max(20, Math.min(80,
        ((e.clientX - rect.left) / (rect.width - resizer.offsetWidth)) * 100
      ));
      left.style.flex  = `0 0 ${pct}%`;
      right.style.flex = `0 0 ${100 - pct}%`;
    });

    document.addEventListener('mouseup', () => {
      if (!dragging) return;
      dragging = false;
      document.body.style.cursor     = '';
      document.body.style.userSelect = '';
    });
  }

  return { init, searchNode };
})();

window.addEventListener('DOMContentLoaded', () => App.init());
