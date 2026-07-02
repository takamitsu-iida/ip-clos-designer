/**
 * sync.js — 3D ↔ 2D 同期イベントバス
 *
 * 使い方:
 *   Sync.on('nodeSelected', handler)    // リスナー登録（複数可）
 *   Sync.once('nodeSelected', handler)  // 一度だけ実行するリスナー
 *   Sync.off('nodeSelected', handler)   // リスナー解除
 *   Sync.emit('nodeSelected', nodeId)   // イベント発火
 *
 * 定義済みイベント:
 *   nodeSelected(nodeId)        ノード選択
 *   topologyReloaded(elements)  トポロジ再読み込み完了
 *   fileChanged(filename)       ファイル切替
 *   statusMessage(msg)          ステータスバー更新
 */

const Sync = (() => {
  const _listeners = {};

  function on(event, handler) {
    (_listeners[event] ??= []).push(handler);
  }

  function once(event, handler) {
    const wrapper = (...args) => { off(event, wrapper); handler(...args); };
    on(event, wrapper);
  }

  function off(event, handler) {
    if (!_listeners[event]) return;
    _listeners[event] = _listeners[event].filter(h => h !== handler);
  }

  function emit(event, ...args) {
    for (const h of (_listeners[event] ?? [])) {
      try { h(...args); } catch (e) { console.error(`Sync[${event}]:`, e); }
    }
  }

  return { on, once, off, emit };
})();
