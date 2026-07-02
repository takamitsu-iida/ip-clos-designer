/**
 * utils.js — 全ビュー共通ユーティリティ
 *
 * グローバル関数:
 *   htmlEscape(s)                          — HTML 特殊文字をエスケープ
 *   showContextMenu(items, event, menuId)  — コンテキストメニュー生成・表示
 */

/**
 * HTML 特殊文字をエスケープする
 * @param {*} s
 * @returns {string}
 */
function htmlEscape(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/**
 * コンテキストメニューを生成して表示する。
 * 同じ menuId のメニューが既存なら先に除去する。
 *
 * @param {Array<{label: string, action: ()=>void}>} items  メニュー項目
 * @param {MouseEvent} event    表示位置の基準となるマウスイベント
 * @param {string} [menuId]     メニュー要素の id（重複排除に使用）
 */
function showContextMenu(items, event, menuId = 'context-menu') {
  document.getElementById(menuId)?.remove();

  const menu = document.createElement('div');
  menu.id = menuId;
  Object.assign(menu.style, {
    position: 'fixed',
    background: '#16213e',
    border: '1px solid #e94560',
    borderRadius: '6px',
    padding: '4px 0',
    zIndex: '9000',
    boxShadow: '0 4px 16px rgba(0,0,0,0.5)',
    left: event.clientX + 'px',
    top:  event.clientY + 'px',
  });

  for (const { label, action } of items) {
    const btn = document.createElement('div');
    btn.textContent = label;
    Object.assign(btn.style, {
      padding: '7px 18px',
      cursor: 'pointer',
      fontSize: '12px',
      color: '#e0e0e0',
      whiteSpace: 'nowrap',
    });
    btn.addEventListener('mouseenter', () => btn.style.background = '#e94560');
    btn.addEventListener('mouseleave', () => btn.style.background = '');
    btn.addEventListener('click', () => { menu.remove(); action(); });
    menu.appendChild(btn);
  }

  document.body.appendChild(menu);
  document.addEventListener('click', () => menu.remove(), { once: true });

  // 画面端はみ出し補正
  requestAnimationFrame(() => {
    const r = menu.getBoundingClientRect();
    if (r.right  > window.innerWidth)  menu.style.left = (event.clientX - r.width)  + 'px';
    if (r.bottom > window.innerHeight) menu.style.top  = (event.clientY - r.height) + 'px';
  });
}
