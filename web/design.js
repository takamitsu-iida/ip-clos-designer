/**
 * design.js — IP CLOS デザインパネル制御
 *
 * 責務:
 *   - フォーム入力値の収集・バリデーション
 *   - POST /api/generate-clos → topologyReloaded イベント発火
 *   - POST /api/load-yaml    → YAML 読込でトポロジを再表示
 *   - 生成済み YAML のダウンロード
 *   - パラメータの localStorage 保存・復元
 */
const Design = (() => {
  let _lastYaml = '';

  // パラメータ入力欄の ID 一覧（localStorage 保存・復元に使用）
  const _PARAM_IDS = [
    'p-n-super-spine', 'p-n-pods', 'p-n-spine', 'p-n-leaf', 'p-n-server',
    'p-loopback-prefix', 'p-p2p-prefix',
    'p-ss-asn', 'p-spine-asn-base', 'p-leaf-asn-base',
  ];

  // ---- 初期化 --------------------------------------------------------------
  function init() {
    document.querySelectorAll('input[name="tiers"]').forEach(r =>
      r.addEventListener('change', _onTierChange)
    );
    _onTierChange();

    document.getElementById('btn-generate')
      .addEventListener('click', generate);
    document.getElementById('btn-download-yaml')
      .addEventListener('click', _downloadYaml);
    document.getElementById('btn-show-yaml')
      .addEventListener('click', _showYaml);
    document.getElementById('btn-load-yaml')
      .addEventListener('click', () => document.getElementById('file-load-yaml').click());
    document.getElementById('file-load-yaml')
      .addEventListener('change', _onFileSelected);
    document.getElementById('btn-download-config')
      .addEventListener('click', _downloadConfig);
    document.getElementById('btn-download-cabling')
      .addEventListener('click', _downloadCabling);
    document.getElementById('btn-download-cml')
      .addEventListener('click', _downloadCml);
    document.getElementById('btn-push-cml')
      .addEventListener('click', _openCmlModal);

    // BGP Unnumbered トグルで P2P 行を表示/非表示
    document.getElementById('p-bgp-unnumbered')
      .addEventListener('change', () => { _onUnnumberedChange(); _saveParams(); });

    // パラメータ自動保存（全入力フィールドの変更を監視）
    _PARAM_IDS.forEach(id => {
      document.getElementById(id)
        ?.addEventListener('input', _saveParams);
    });
    document.querySelectorAll('input[name="tiers"]').forEach(r =>
      r.addEventListener('change', _saveParams)
    );

    // 前回の値を復元
    _restoreParams();
  }

  // ---- ティア切替（3-tier 専用フィールドを表示/非表示） ----------------------
  function _onTierChange() {
    const is3 = document.querySelector('input[name="tiers"]:checked')?.value === '3';
    document.querySelectorAll('.dp-3tier').forEach(el => {
      el.style.display = is3 ? '' : 'none';
    });
  }
  // ---- BGP Unnumbered 切替（P2P 行を表示/非表示） --------------------------------
  function _onUnnumberedChange() {
    const unnum = document.getElementById('p-bgp-unnumbered')?.checked ?? false;
    const row   = document.getElementById('dp-row-p2p');
    if (row) row.style.display = unnum ? 'none' : '';
  }
  // ---- Generate ------------------------------------------------------------
  async function generate() {
    const params = _collect();
    if (!params) return;

    const btn = document.getElementById('btn-generate');
    btn.disabled    = true;
    btn.textContent = '生成中...';
    Sync.emit('statusMessage', 'CLOS トポロジを生成中...');

    try {
      const res = await fetch('/api/generate-clos', {
        method:  'POST',
        headers: { 'Content-Type': 'application/json' },
        body:    JSON.stringify(params),
      });
      if (!res.ok) throw new Error((await res.json()).error || res.statusText);

      const { elements, yaml } = await res.json();
      _lastYaml = yaml;
      document.getElementById('btn-download-yaml').disabled = false;
      document.getElementById('btn-show-yaml').disabled = false;
      document.getElementById('btn-download-config').disabled = false;
      document.getElementById('btn-download-cabling').disabled = false;
      document.getElementById('btn-download-cml').disabled = false;
      document.getElementById('btn-push-cml').disabled = false;
      document.getElementById('btn-push-cml').disabled = false;

      Sync.emit('topologyReloaded', elements);

      const nn = elements.nodes.length;
      const ne = elements.edges.length;
      Sync.emit('statusMessage',
        `生成完了 — ノード ${nn} 台 / リンク ${ne} 本`);
    } catch (e) {
      Sync.emit('statusMessage', `生成エラー: ${e.message}`);
      console.error(e);
    } finally {
      btn.disabled    = false;
      btn.textContent = '⚡ Generate';
    }
  }

  // ---- パラメータ収集 -------------------------------------------------------
  function _isValidCidr(str) {
    const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\/(\d{1,2})$/.exec(str.trim());
    if (!m) return false;
    if ([1, 2, 3, 4].some(i => parseInt(m[i]) > 255)) return false;
    const prefix = parseInt(m[5]);
    return prefix >= 0 && prefix <= 32;
  }

  function _collect() {
    const iv = id => document.getElementById(id)?.value ?? '';
    const ni = id => parseInt(iv(id), 10) || 0;

    const tiers = parseInt(
      document.querySelector('input[name="tiers"]:checked')?.value || '2', 10
    );

    // 簡易バリデーション
    const n_spine  = ni('p-n-spine');
    const n_leaf   = ni('p-n-leaf');
    const n_server = ni('p-n-server');
    if (n_spine < 1 || n_leaf < 1) {
      Sync.emit('statusMessage', 'Spine / Leaf は 1 以上を入力してください');
      return null;
    }

    // IP プレフィックスのバリデーション
    const loopback_prefix = iv('p-loopback-prefix');
    const p2p_prefix      = iv('p-p2p-prefix');
    const bgp_unnumbered  = document.getElementById('p-bgp-unnumbered')?.checked ?? false;
    if (!_isValidCidr(loopback_prefix)) {
      Sync.emit('statusMessage', `Loopback プレフィックスの形式が不正です: "${loopback_prefix}" (例: 10.0.0.0/24)`);
      return null;
    }
    if (!bgp_unnumbered && !_isValidCidr(p2p_prefix)) {
      Sync.emit('statusMessage', `P2P プレフィックスの形式が不正です: "${p2p_prefix}" (例: 10.1.0.0/16)`);
      return null;
    }

    // スケール上限チェック（サーバー側の MAX_NODES=500 / MAX_EDGES=2000 と合わせる）
    const n_pods_actual = tiers === 3 ? ni('p-n-pods') : 1;
    const ss_count      = tiers === 3 ? ni('p-n-super-spine') : 0;
    const estNodes = ss_count
                   + n_pods_actual * n_spine
                   + n_pods_actual * n_leaf
                   + n_pods_actual * n_leaf * n_server;
    const estEdges = ss_count * n_pods_actual * n_spine
                   + n_pods_actual * n_spine * n_leaf
                   + n_pods_actual * n_leaf * n_server;
    if (estNodes > 500) {
      Sync.emit('statusMessage',
        `ノード数が上限を超えています: 推定 ${estNodes} 台 (上限 500 台)。パラメータを小さくしてください`);
      return null;
    }
    if (estEdges > 2000) {
      Sync.emit('statusMessage',
        `リンク数が上限を超えています: 推定 ${estEdges} 本 (上限 2000 本)。パラメータを小さくしてください`);
      return null;
    }

    return {
      tiers,
      n_super_spine:   ni('p-n-super-spine'),
      n_pods:          ni('p-n-pods'),
      n_spine,
      n_leaf,
      n_server,
      loopback_prefix,
      p2p_prefix,
      bgp_unnumbered,
      ss_asn:          ni('p-ss-asn'),
      spine_asn_base:  ni('p-spine-asn-base'),
      leaf_asn_base:   ni('p-leaf-asn-base'),
    };
  }

  // ---- YAML 表示モーダル ----------------------------------------------------------
  function _showYaml() {
    if (!_lastYaml) return;
    const modal   = document.getElementById('yaml-modal');
    const content = document.getElementById('yaml-modal-content');
    content.textContent = _lastYaml;
    modal.classList.add('open');

    const close = () => modal.classList.remove('open');

    document.getElementById('btn-yaml-close').onclick = close;

    // バックドロップクリックで閉じる
    modal.onclick = e => { if (e.target === modal) close(); };

    // Escape キーで閉じる
    const onKey = e => {
      if (e.key === 'Escape') { close(); document.removeEventListener('keydown', onKey); }
    };
    document.addEventListener('keydown', onKey);

    // コピーボタン
    document.getElementById('btn-yaml-copy').onclick = () => {
      navigator.clipboard.writeText(_lastYaml).then(() => {
        const btn = document.getElementById('btn-yaml-copy');
        const orig = btn.textContent;
        btn.textContent = '✓ コピー済';
        setTimeout(() => { btn.textContent = orig; }, 1500);
      }).catch(() => {
        Sync.emit('statusMessage', 'クリップボードへのコピーに失敗しました');
      });
    };
  }

  // ---- YAML ダウンロード ----------------------------------------------------
  function _downloadYaml() {
    if (!_lastYaml) return;
    const blob = new Blob([_lastYaml], { type: 'text/plain' });
    const a    = document.createElement('a');
    a.href     = URL.createObjectURL(blob);
    a.download = 'clos-topology.yaml';
    a.click();
    URL.revokeObjectURL(a.href);
  }

  // ---- ケーブリングリスト (CSV) ダウンロード ----------------------------------------
  async function _downloadCabling() {
    if (!_lastYaml) return;
    Sync.emit('statusMessage', '配線リストを生成中...');
    try {
      const res = await fetch('/api/generate-cabling', {
        method:  'POST',
        headers: { 'Content-Type': 'text/plain; charset=utf-8' },
        body:    _lastYaml,
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({ error: res.statusText }));
        throw new Error(body.error || res.statusText);
      }
      const blob = await res.blob();
      const a    = document.createElement('a');
      a.href     = URL.createObjectURL(blob);
      a.download = 'cabling-list.csv';
      a.click();
      URL.revokeObjectURL(a.href);
      Sync.emit('statusMessage', '配線リストを生成しました (cabling-list.csv)');
    } catch (err) {
      Sync.emit('statusMessage', `配線リスト生成エラー: ${err.message}`);
      console.error(err);
    }
  }

  // ---- Config (FRR) ダウンロード -------------------------------------------
  async function _downloadConfig() {
    if (!_lastYaml) return;
    Sync.emit('statusMessage', 'FRR 設定を生成中...');
    try {
      const res = await fetch('/api/generate-config', {
        method:  'POST',
        headers: { 'Content-Type': 'text/plain; charset=utf-8' },
        body:    _lastYaml,
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({ error: res.statusText }));
        throw new Error(body.error || res.statusText);
      }
      const blob = await res.blob();
      const a    = document.createElement('a');
      a.href     = URL.createObjectURL(blob);
      a.download = 'frr-configs.zip';
      a.click();
      URL.revokeObjectURL(a.href);
      Sync.emit('statusMessage', 'FRR 設定を生成しました (frr-configs.zip)');
    } catch (err) {
      Sync.emit('statusMessage', `Config 生成エラー: ${err.message}`);
      console.error(err);
    }
  }

  // ---- CML Push モーダル -------------------------------------------------------
  function _openCmlModal() {
    if (!_lastYaml) return;
    const modal = document.getElementById('cml-modal');
    // 前回の結果・エラーをリセット
    document.getElementById('cml-status').textContent = '';
    document.getElementById('cml-status').className   = 'cml-status';
    document.getElementById('cml-result').style.display = 'none';
    modal.classList.add('open');

    const close = () => modal.classList.remove('open');
    document.getElementById('btn-cml-modal-close').onclick  = close;
    document.getElementById('btn-cml-modal-cancel').onclick = close;
    modal.onclick = e => { if (e.target === modal) close(); };
    const onKey = e => {
      if (e.key === 'Escape') { close(); document.removeEventListener('keydown', onKey); }
    };
    document.addEventListener('keydown', onKey);
    document.getElementById('btn-cml-push-exec').onclick = _execCmlPush;

    // サーバー設定情報を取得して表示
    _loadCmlStatus();
  }

  async function _loadCmlStatus() {
    const infoEl  = document.getElementById('cml-server-info');
    const execBtn = document.getElementById('btn-cml-push-exec');
    infoEl.innerHTML = '<span style="color:var(--clr-text-dim)">設定を確認中...</span>';
    try {
      const res  = await fetch('/api/cml-status');
      const body = await res.json();
      if (body.configured) {
        infoEl.innerHTML =
          `<div><span class="cml-info-label">Server</span><span class="cml-info-value">${_escHtml(body.cml_url)}</span></div>` +
          `<div><span class="cml-info-label">User</span><span class="cml-info-value">${_escHtml(body.cml_username)}</span></div>`;
        execBtn.disabled = false;
      } else {
        infoEl.innerHTML =
          '<span class="cml-not-configured">⚠ CML 接続情報が未設定です。' +
          'サーバーの .env に CML_URL / CML_USERNAME / CML_PASSWORD を設定してください。</span>';
        execBtn.disabled = true;
      }
    } catch (_) {
      infoEl.innerHTML = '<span class="cml-not-configured">設定の取得に失敗しました。</span>';
      execBtn.disabled = true;
    }
  }

  function _escHtml(str) {
    return String(str)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }

  async function _execCmlPush() {
    const lab_title  = document.getElementById('cml-lab-title').value.trim() || 'IP-CLOS-Lab';
    const auto_start = document.getElementById('cml-auto-start').checked;

    const statusEl = document.getElementById('cml-status');
    const resultEl = document.getElementById('cml-result');
    const execBtn  = document.getElementById('btn-cml-push-exec');

    execBtn.disabled    = true;
    execBtn.textContent = 'Push 中...';
    statusEl.textContent = 'CML に接続中...';
    statusEl.className   = 'cml-status';
    resultEl.style.display = 'none';

    try {
      const res = await fetch('/api/sync-cml', {
        method:  'POST',
        headers: { 'Content-Type': 'application/json' },
        body:    JSON.stringify({ lab_title, auto_start, yaml_text: _lastYaml }),
      });
      const body = await res.json();
      if (!res.ok) throw new Error(body.error || res.statusText);

      statusEl.textContent = '';
      resultEl.style.display = 'flex';
      const link = document.getElementById('cml-result-link');
      link.href        = body.lab_url;
      link.textContent = body.lab_url;
      const stateLabel = body.lab_state ? ` — State: ${body.lab_state}` : '';
      Sync.emit('statusMessage', `CML Push 完了 — Lab ID: ${body.lab_id}${stateLabel}`);
    } catch (err) {
      statusEl.textContent = `エラー: ${err.message}`;
      statusEl.className   = 'cml-status error';
      Sync.emit('statusMessage', `CML Push エラー: ${err.message}`);
    } finally {
      execBtn.disabled    = false;
      execBtn.textContent = '▶ Push する';
    }
  }

  // ---- CML ラボ定義 YAML ダウンロード -----------------------------------------
  async function _downloadCml() {
    if (!_lastYaml) return;
    Sync.emit('statusMessage', 'CML ラボ定義を生成中...');
    try {
      const res = await fetch('/api/generate-cml', {
        method:  'POST',
        headers: { 'Content-Type': 'text/plain; charset=utf-8' },
        body:    _lastYaml,
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({ error: res.statusText }));
        throw new Error(body.error || res.statusText);
      }
      const blob = await res.blob();
      const a    = document.createElement('a');
      a.href     = URL.createObjectURL(blob);
      a.download = 'cml-lab.yaml';
      a.click();
      URL.revokeObjectURL(a.href);
      Sync.emit('statusMessage', 'CML ラボ定義を生成しました (cml-lab.yaml)');
    } catch (err) {
      Sync.emit('statusMessage', `CML ラボ定義生成エラー: ${err.message}`);
      console.error(err);
    }
  }

  // ---- YAML 読込 ------------------------------------------------------------
  function _onFileSelected(e) {
    const file = e.target.files?.[0];
    if (!file) return;
    e.target.value = '';  // 同じファイルを再選択できるようリセット
    const reader = new FileReader();
    reader.onload = ev => _uploadYaml(ev.target.result, file.name);
    reader.readAsText(file);
  }

  async function _uploadYaml(yamlText, filename) {
    Sync.emit('statusMessage', `"${filename}" を読込中...`);
    try {
      const res = await fetch('/api/load-yaml', {
        method:  'POST',
        headers: { 'Content-Type': 'text/plain; charset=utf-8' },
        body:    yamlText,
      });
      if (!res.ok) throw new Error((await res.json()).error || res.statusText);
      const { elements } = await res.json();
      _lastYaml = yamlText;
      document.getElementById('btn-download-yaml').disabled = false;
      document.getElementById('btn-show-yaml').disabled = false;
      document.getElementById('btn-download-config').disabled = false;
      document.getElementById('btn-download-cabling').disabled = false;
      document.getElementById('btn-download-cml').disabled = false;
      Sync.emit('topologyReloaded', elements);
      const nn = elements.nodes.length;
      const ne = elements.edges.length;
      Sync.emit('statusMessage',
        `読込完了 "${filename}" — ノード ${nn} 台 / リンク ${ne} 本`);
    } catch (err) {
      Sync.emit('statusMessage', `YAML 読込エラー: ${err.message}`);
      console.error(err);
    }
  }

  // ---- localStorage 保存 / 復元 --------------------------------------------
  const _LS_KEY = 'ip-clos-params';

  function _saveParams() {
    const tiers      = document.querySelector('input[name="tiers"]:checked')?.value || '2';
    const unnumbered = document.getElementById('p-bgp-unnumbered')?.checked ?? false;
    const saved = { tiers, 'p-bgp-unnumbered': unnumbered };
    _PARAM_IDS.forEach(id => {
      const el = document.getElementById(id);
      if (el) saved[id] = el.value;
    });
    try { localStorage.setItem(_LS_KEY, JSON.stringify(saved)); } catch (_) {}
  }

  function _restoreParams() {
    let saved;
    try { saved = JSON.parse(localStorage.getItem(_LS_KEY) || 'null'); } catch (_) { return; }
    if (!saved) return;
    if (saved.tiers) {
      const radio = document.querySelector(`input[name="tiers"][value="${saved.tiers}"]`);
      if (radio) radio.checked = true;
    }
    if (saved['p-bgp-unnumbered'] !== undefined) {
      const el = document.getElementById('p-bgp-unnumbered');
      if (el) el.checked = saved['p-bgp-unnumbered'];
    }
    _PARAM_IDS.forEach(id => {
      if (saved[id] !== undefined) {
        const el = document.getElementById(id);
        if (el) el.value = saved[id];
      }
    });
    _onTierChange();
    _onUnnumberedChange();
  }

  return { init, generate };
})();
