/**
 * view2d.js — Cytoscape.js による 2D 近傍エディタ
 *
 * 機能:
 *   - 3D でノード選択 → N ホップ近傍サブグラフを dagre で表示
 *   - ノード / エッジクリック → プロパティパネルに詳細表示・編集
 *   - 編集内容を PATCH API で保存 → YAML 書き戻し
 *   - 右クリックメニュー: ノード削除 / エッジ削除
 */

const View2D = (() => {
  // ---- 状態 ----------------------------------------------------------------
  let _cy          = null;
  let _elements    = null;   // 全 elements（フルトポロジ）
  let _currentFile = '';
  let _hops        = 1;      // 近傍ホップ数
  let _focusNodeId = null;   // 現在の近傍中心ノード

  // ---- ノードスタイル定数 --------------------------------------------------
  const TIER_BG = {
    1: '#c0392b', 2: '#1a5276', 3: '#1e8449', 4: '#5d6d7e', 0: '#717d7e',
  };
  const TIER_BORDER = {
    1: '#e74c3c', 2: '#2980b9', 3: '#27ae60', 4: '#95a5a6', 0: '#aab',
  };

  // ---- Cytoscape 初期化 ----------------------------------------------------
  function init(containerId) {
    _cy = cytoscape({
      container: document.getElementById(containerId),
      style: _buildStyle(),
      wheelSensitivity: 0.3,
      minZoom: 0.1,
      maxZoom: 4,
    });

    _cy.on('tap', 'node', e => _onNodeTap(e.target));
    _cy.on('tap', 'edge', e => _onEdgeTap(e.target));
    _cy.on('tap', e => { if (e.target === _cy) _clearProps(); });
    _cy.on('cxttap', 'node', e => _showNodeContextMenu(e, e.target));
    _cy.on('cxttap', 'edge', e => _showEdgeContextMenu(e, e.target));

    Sync.on('fileChanged',      filename => { _currentFile = filename; });
    Sync.on('topologyReloaded', _onTopologyReloaded);
    Sync.on('nodeSelected',     _onNodeSelected);
  }

  // ---- Cytoscape スタイル定義 -----------------------------------------------
  function _buildStyle() {
    return [
      {
        selector: 'node',
        style: {
          'label':            'data(id)',
          'font-size':        10,
          'color':            '#e0e0e0',
          'text-valign':      'bottom',
          'text-halign':      'center',
          'text-margin-y':    4,
          'background-color': ele => TIER_BG[ele.data('tier')] ?? TIER_BG[0],
          'border-width':     2,
          'border-color':     ele => TIER_BORDER[ele.data('tier')] ?? TIER_BORDER[0],
          'width':            36,
          'height':           36,
          'shape': ele => {
            const t = ele.data('device_type');
            if (t === 'router') return 'diamond';
            if (t === 'server') return 'ellipse';
            return 'roundrectangle';
          },
        },
      },
      {
        selector: 'node.highlighted',
        style: { 'border-color': '#f1c40f', 'border-width': 4 },
      },
      {
        selector: 'node.faded',
        style: { 'opacity': 0.3 },
      },
      {
        selector: 'edge',
        style: {
          'width':              2,
          'line-color':         '#34495e',
          'target-arrow-shape': 'none',
          'curve-style':        'bezier',
          'label':              '',
          'font-size':          9,
          'color':              '#7fb',
          'text-background-color':   '#12122a',
          'text-background-opacity': 0.8,
          'text-background-padding': 2,
        },
      },
      {
        selector: 'edge.selected',
        style: { 'line-color': '#e94560', 'width': 3 },
      },
      {
        selector: 'edge.show-label',
        style: {
          'label': ele => [ele.data('interface1_id'), ele.data('interface2_id')]
            .filter(Boolean).join('\n→ '),
        },
      },
    ];
  }

  // ---- データ受信 ----------------------------------------------------------
  function _onTopologyReloaded(elements) {
    _elements = elements;
    _clearProps();
    if (_focusNodeId) _loadNeighborhood(_focusNodeId);
    else              _cy.elements().remove();
  }

  function _onNodeSelected(nodeId) {
    _focusNodeId = nodeId;
    _loadNeighborhood(nodeId);
  }

  // ---- N ホップ近傍の取得（BFS） -------------------------------------------
  // headless Cytoscape の代わりに軽量な隣接リスト BFS を使用
  function _getNeighborhood(allElements, centerNodeId, hops) {
    // 隣接リスト構築
    const adj = new Map();
    allElements.nodes.forEach(n => adj.set(n.data.id, []));
    allElements.edges.forEach(e => {
      adj.get(e.data.source)?.push(e.data.target);
      adj.get(e.data.target)?.push(e.data.source);
    });

    // BFS
    const visited = new Set([centerNodeId]);
    let frontier  = [centerNodeId];
    for (let i = 0; i < hops && frontier.length; i++) {
      const next = [];
      for (const id of frontier) {
        for (const nb of (adj.get(id) ?? [])) {
          if (!visited.has(nb)) { visited.add(nb); next.push(nb); }
        }
      }
      frontier = next;
    }

    return {
      nodes: allElements.nodes.filter(n => visited.has(n.data.id)),
      edges: allElements.edges.filter(e =>
        visited.has(e.data.source) && visited.has(e.data.target)
      ),
    };
  }

  // ---- N ホップ近傍を 2D に表示 -------------------------------------------
  function _loadNeighborhood(nodeId) {
    if (!_elements) return;
    const { nodes, edges } = _getNeighborhood(_elements, nodeId, _hops);

    _cy.elements().remove();
    _cy.add(nodes.map(n => ({ group: 'nodes', data: { ...n.data } })));
    _cy.add(edges.map(e => ({ group: 'edges', data: { ...e.data } })));
    _cy.getElementById(nodeId).addClass('highlighted');
    _runLayout();
    Sync.emit('statusMessage', `2D: ${nodeId} の近傍 (${_hops} ホップ) を表示`);
  }

  function setHops(n) {
    _hops = parseInt(n, 10) || 1;
    if (_focusNodeId) _loadNeighborhood(_focusNodeId);
  }

  // ---- dagre レイアウト ---------------------------------------------------
  function _runLayout() {
    _cy.layout({
      name:              'dagre',
      rankDir:           'TB',
      nodeSep:           60,
      rankSep:           80,
      padding:           30,
      animate:           true,
      animationDuration: 300,
    }).run();
  }

  // ---- タップイベント ------------------------------------------------------
  function _onNodeTap(node) {
    _cy.elements().removeClass('selected');
    _renderNodeProps(node.data());
    Sync.emit('nodeSelected', node.id());
  }

  function _onEdgeTap(edge) {
    _cy.elements().removeClass('selected highlighted');
    edge.addClass('selected show-label');
    _renderEdgeProps(edge.data());
  }

  function _clearProps() {
    const panel = document.getElementById('prop-content');
    if (panel) panel.innerHTML =
      '<p class="prop-empty">ノードまたはエッジを選択してください</p>';
  }

  // ---- プロパティパネル: ノード --------------------------------------------
  function _renderNodeProps(data) {
    const panel = document.getElementById('prop-content');
    const fields = [
      ['id',          'ID'           ],
      ['tier',        'Tier'         ],
      ['loopback',    'Loopback'     ],
      ['asn',         'BGP ASN'      ],
      ['vendor',      'ベンダー'       ],
      ['model',       'モデル'         ],
      ['os_version',  'OS Ver'       ],
      ['device_type', '種別'         ],
    ];

    const rows = fields.map(([key, label]) => {
      const val = data[key] ?? '';
      return `<tr><td>${label}</td><td><span>${htmlEscape(String(val))}</span></td></tr>`;
    }).join('');

    panel.innerHTML = `
      <h3>ノード: ${htmlEscape(data.id)}</h3>
      <table>${rows}</table>
    `;
  }

  // ---- プロパティパネル: エッジ --------------------------------------------
  function _renderEdgeProps(data) {
    const panel = document.getElementById('prop-content');
    const fields = [
      ['source',        'デバイス1'             ],
      ['interface1_id', 'インターフェース1'      ],
      ['p2p_src',       'P2P アドレス (src)'     ],
      ['target',        'デバイス2'             ],
      ['interface2_id', 'インターフェース2'      ],
      ['p2p_dst',       'P2P アドレス (dst)'     ],
      ['cable_type',    'ケーブル種別'           ],
    ];

    const rows = fields.map(([key, label]) => {
      const val = data[key] ?? '';
      return `<tr><td>${label}</td><td><span>${htmlEscape(String(val))}</span></td></tr>`;
    }).join('');

    panel.innerHTML = `
      <h3>リンク: ${htmlEscape(data.connection_id)}</h3>
      <table>${rows}</table>
    `;
  }

  // ---- 保存: ノード --------------------------------------------------------
  async function saveNodeProps(nodeId) {
    const editable = ['label', 'vendor', 'model', 'os_version', 'location'];
    const fields   = Object.fromEntries(
      editable.map(k => [k, document.getElementById(`prop_${k}`)?.value ?? ''])
    );
    await _patchTopology({ type: 'update_device', id: nodeId, fields });
  }

  // ---- 保存: エッジ --------------------------------------------------------
  async function saveEdgeProps(connId) {
    const editable = ['cable_type', 'length_meters'];
    const fields   = Object.fromEntries(
      editable.map(k => [k, document.getElementById(`prop_${k}`)?.value ?? ''])
    );
    await _patchTopology({ type: 'update_connection', id: connId, fields });
  }

  // ---- 削除 ----------------------------------------------------------------
  async function deleteNode(nodeId) {
    if (!confirm(`ノード "${nodeId}" を削除しますか？\n関連する接続も削除されます。`)) return;
    await _patchTopology({ type: 'delete_node', id: nodeId });
  }

  async function deleteEdge(connId) {
    if (!confirm(`接続 "${connId}" を削除しますか？`)) return;
    await _patchTopology({ type: 'delete_connection', id: connId });
  }

  // ---- コンテキストメニュー ------------------------------------------------
  function _showNodeContextMenu(evt, node) {
    evt.originalEvent.preventDefault();
    showContextMenu(
      [{ label: '🗑 ノードを削除', action: () => deleteNode(node.id()) }],
      evt.originalEvent,
      'cy-context-menu'
    );
  }

  function _showEdgeContextMenu(evt, edge) {
    evt.originalEvent.preventDefault();
    showContextMenu(
      [{ label: '🗑 接続を削除', action: () => deleteEdge(edge.data('connection_id')) }],
      evt.originalEvent,
      'cy-context-menu'
    );
  }

  // ---- API 呼び出し --------------------------------------------------------
  async function _patchTopology(patch) {
    if (!_currentFile) return;
    try {
      Sync.emit('statusMessage', '保存中...');
      const res = await fetch(
        `/api/topology?file=${encodeURIComponent(_currentFile)}`,
        {
          method:  'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body:    JSON.stringify(patch),
        }
      );
      if (!res.ok) throw new Error((await res.json()).error || res.statusText);
      const newElements = await res.json();
      _elements = newElements;
      Sync.emit('topologyReloaded', newElements);
      Sync.emit('statusMessage', '保存しました');
      _showToast('保存しました ✓');
    } catch (e) {
      Sync.emit('statusMessage', `エラー: ${e.message}`);
      _showToast(`エラー: ${e.message}`, true);
      console.error(e);
    }
  }

  // ---- ユーティリティ ------------------------------------------------------
  function _showToast(msg, isError = false) {
    const toast = document.getElementById('toast');
    if (!toast) return;
    toast.textContent      = msg;
    toast.style.background = isError ? '#c0392b' : '#27ae60';
    toast.classList.add('show');
    setTimeout(() => toast.classList.remove('show'), 2800);
  }

  function showAll() {
    if (!_elements) return;
    _focusNodeId = null;
    _cy.elements().remove();
    _cy.add(_elements.nodes.map(n => ({ group: 'nodes', data: { ...n.data } })));
    _cy.add(_elements.edges.map(e => ({ group: 'edges', data: { ...e.data } })));
    _runLayout();
    Sync.emit('statusMessage', '2D: 全ノードを表示');
  }

  // ---- 公開 API ------------------------------------------------------------
  return { init, setHops, showAll, saveNodeProps, saveEdgeProps, deleteNode, deleteEdge };
})();
