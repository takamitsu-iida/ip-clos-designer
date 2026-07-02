/**
 * view3d.js — 3d-force-graph による 3D トポロジ概観ビュー
 *
 * 機能:
 *   - Tier 固定座標レイアウト（force 無効化）
 *   - Tier 別ノード色・サイズ
 *   - ノードクリック → Sync.emit('nodeSelected')
 *   - 選択ノードのサイズ拡大ハイライト
 *   - 右クリックコンテキストメニュー
 */

const View3D = (() => {
  // ---- デザイン定数 --------------------------------------------------------
  const TIER_COLOR = {
    1: '#e74c3c',  // Super Spine
    2: '#2980b9',  // Spine
    3: '#27ae60',  // Leaf
    4: '#7f8c8d',  // Server
    0: '#95a5a6',  // 不明
  };

  const NODE_SIZE = { 1: 8, 2: 7, 3: 6, 4: 4, 0: 5 };

  // カメラ設定（調整はここで）
  const CAM = {
    panSpeed:     0.03,  // 右ボタンパン速度   （デフォルト 1.0）
    rotateSpeed:  0.4,   // 左ボタン回転速度   （デフォルト 1.0）
    damping:      false, // 慣性回転（true だとマウスを離しても回り続ける）
    focusOffset:  500,   // focusNode 時のカメラ Z オフセット
    homePadY:     0.3,   // ホームカメラ Y 係数
    homePadZ:     1.4,   // ホームカメラ Z 係数
    animDuration: 600,   // resetCamera アニメーション時間 (ms)
  };

  // ---- 状態 ----------------------------------------------------------------
  let _graph      = null;
  let _elements   = null;
  let _selectedId = null;
  let _container  = null;

  // ---- 初期化 --------------------------------------------------------------
  function init(containerId) {
    _container = document.getElementById(containerId);

    _graph = ForceGraph3D({ controlType: 'orbit' })(_container)
      .backgroundColor('#0d0d1a')
      // ノード描画
      .nodeLabel(n => `${n.id}<br>${n.vendor || ''} ${n.model || ''}`)
      .nodeColor(n => TIER_COLOR[n.tier] ?? TIER_COLOR[0])
      .nodeVal(n  => _nodeVal(n))
      // リンク描画
      // ※ linkOpacity は THREE.js 透明マテリアルのデプスソート問題を起こすため使わない
      .linkColor(() => '#88ccff')
      .linkWidth(2)
      .linkDirectionalArrowLength(6)
      .linkDirectionalArrowColor(() => '#88ccff')
      .linkDirectionalArrowRelPos(1)
      .linkDirectionalParticles(2)
      .linkDirectionalParticleWidth(2)
      .linkDirectionalParticleSpeed(0.005)
      .linkDirectionalParticleColor(() => '#ffffff')
      .linkLabel(l => `${l.connection_id}<br>${l.cable_type || ''}`)
      // インタラクション
      .onNodeClick(_onNodeClick)
      .onNodeHover(node => {
        _container.style.cursor = node ? 'pointer' : 'default';
      })
      .onNodeRightClick(_onNodeRightClick)
      .onNodeDragEnd(node => {
        // ドラッグ後も固定座標に戻す（固定レイアウト維持）
        const orig = _elements?.nodes.find(n => n.data.id === node.id)?.data;
        if (orig) { node.fx = orig.fx; node.fy = orig.fy; node.fz = orig.fz; }
      });

    // カメラコントロール
    const ctrl = _graph.controls();
    ctrl.enableDamping = CAM.damping;
    ctrl.panSpeed      = CAM.panSpeed;
    ctrl.rotateSpeed   = CAM.rotateSpeed;
    // Y 軸（水平）回転のみに制限：仰角をホームカメラ角に固定（初期値: ON）
    _applyPolarLock(true);

    // リサイズ対応
    new ResizeObserver(() => {
      _graph.width(_container.clientWidth).height(_container.clientHeight);
    }).observe(_container);

    // ESC キーで選択解除
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape') { _selectedId = null; _refreshNodeVals(); }
    });

    Sync.on('topologyReloaded', _onTopologyReloaded);
    Sync.on('nodeSelected',     _onExternalNodeSelected);
  }

  // ---- データ読み込み -------------------------------------------------------
  function _onTopologyReloaded(elements) {
    _elements   = elements;
    _selectedId = null;
    _loadGraph(elements);
  }

  function _loadGraph(elements) {
    const nodes = elements.nodes.map(n => ({
      ...n.data,
      // x/y/z 初期値を明示（シミュレーション tick 前にリンク描画される場合に必要）
      x: n.data.fx, y: n.data.fy, z: n.data.fz,
    }));

    // リンクに id は渡さない（d3-force 内部の link.index と衝突する）
    const links = elements.edges.map(e => ({
      source:        e.data.source,
      target:        e.data.target,
      connection_id: e.data.connection_id,
      cable_type:    e.data.cable_type,
      length_meters: e.data.length_meters,
      interface1_id: e.data.interface1_id,
      interface2_id: e.data.interface2_id,
    }));

    _graph.graphData({ nodes, links });
    resetCamera(false);

    // graphData 後に不要な force を無効化
    // ノード位置は fx/fy/fz で固定済みなので charge/center は不要
    // link force は ID 解決（source/target → node オブジェクト）に必要なので残す
    _graph.d3Force('charge',    null);
    _graph.d3Force('center',    null);
    _graph.d3Force('collision', null);
    const linkForce = _graph.d3Force('link');
    if (linkForce) linkForce.distance(0).strength(0);
  }

  // ---- ノードサイズ（選択状態をサイズ変化で表現） --------------------------------
  // nodeVal は球の体積に比例。選択ノードは体積 4 倍（半径 ≒ cbrt(4) ≒ 1.59 倍）
  function _nodeVal(node) {
    const base = NODE_SIZE[node.tier] ?? 5;
    return node.id === _selectedId ? base * 4 : base;
  }

  function _refreshNodeVals() {
    _graph?.nodeVal(n => _nodeVal(n));
  }

  // ---- インタラクション ----------------------------------------------------
  function _onNodeClick(node) {
    _selectedId = node.id;
    _refreshNodeVals();
    Sync.emit('nodeSelected',   node.id);
    Sync.emit('statusMessage', `3D: ${node.id} を選択`);
  }

  function _onNodeRightClick(node, event) {
    event.preventDefault();
    showContextMenu([
      { label: '🔎 2D で近傍を表示',   action: () => Sync.emit('nodeSelected', node.id) },
      { label: '📷 カメラをフォーカス', action: () => focusNode(node.id) },
    ], event, '3d-context-menu');
  }

  // ---- 外部選択同期 --------------------------------------------------------
  function _onExternalNodeSelected(nodeId) {
    if (_selectedId === nodeId) return;
    _selectedId = nodeId;
    _refreshNodeVals();
  }

  // ---- カメラ操作 ----------------------------------------------------------
  function focusNode(nodeId) {
    if (!_graph || !_elements) return;
    const d = _elements.nodes.find(n => n.data.id === nodeId)?.data;
    if (!d) return;
    _graph.cameraPosition(
      { x: d.fx, y: d.fy, z: d.fz + CAM.focusOffset },
      { x: d.fx, y: d.fy, z: d.fz },
      800
    );
  }

  function _computeHomeCamera() {
    if (!_elements?.nodes.length) return null;
    const xs = _elements.nodes.map(n => n.data.fx);
    const ys = _elements.nodes.map(n => n.data.fy);
    const zs = _elements.nodes.map(n => n.data.fz);
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
    const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    const cz = (Math.min(...zs) + Math.max(...zs)) / 2;
    const maxRange = Math.max(
      Math.max(...xs) - Math.min(...xs),
      Math.max(...ys) - Math.min(...ys),
      Math.max(...zs) - Math.min(...zs),
      200
    );
    return {
      pos:    { x: cx, y: cy + maxRange * CAM.homePadY, z: cz + maxRange * CAM.homePadZ },
      lookAt: { x: cx, y: cy, z: cz },
    };
  }

  function resetCamera(animate = true) {
    const home = _computeHomeCamera();
    if (home) _graph.cameraPosition(home.pos, home.lookAt, animate ? CAM.animDuration : 0);
  }

  // ---- 仰角ロック切り替え --------------------------------------------------
  const _fixedPolar = Math.atan2(CAM.homePadZ, CAM.homePadY);

  function _applyPolarLock(enabled) {
    const ctrl = _graph?.controls();
    if (!ctrl) return;
    ctrl.minPolarAngle = enabled ? _fixedPolar : 0;
    ctrl.maxPolarAngle = enabled ? _fixedPolar : Math.PI;
  }

  function setPolarLock(enabled) {
    _applyPolarLock(enabled);
  }

  // ---- 公開 API ------------------------------------------------------------
  return { init, focusNode, resetCamera, setPolarLock };
})();
