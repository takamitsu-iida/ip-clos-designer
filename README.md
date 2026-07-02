# ip-clos-designer

IP CLOS ファブリックのトポロジを設計するブラウザベースのツールです。
パラメータを入力して **Generate** ボタンを押すと 2-tier / 3-tier の CLOS トポロジを自動生成し、
3D / 2D の双方向ビューで確認できます。生成結果は YANG モデル形式の YAML としてダウンロードできます。

---

## 機能概要

- **CLOS トポロジ自動生成**: 2-tier / 3-tier を選択し、Spine・Leaf・Server 台数などを指定するだけでトポロジを生成
- **3D 全体俯瞰ビュー**: `3d-force-graph`（WebGL / three.js）による Tier 固定座標レイアウト
- **2D 近傍エディタ**: `Cytoscape.js` + `dagre` による N ホップ近傍サブグラフ表示
- **ノード検索**: ツールバーの検索ボックスで任意ノードにフォーカス
- **YAML エクスポート / インポート**: YANG モデル形式（`iida-network-model.yang`）準拠の YAML をダウンロード・読込
- **FRR 設定生成**: YANG YAML から各デバイスの `frr.conf` を一括生成（Numbered / BGP Unnumbered 両対応）
- **配線リスト CSV 生成**: 現場配線作業用の CSV をエクスポート（Web UI ボタン + CLI スクリプト）
- **CML ラボ定義生成**: YANG YAML から Cisco Modeling Labs (CML) のラボ定義 YAML を生成（Web UI ボタン + CLI）
- **CML Push**: `.env` で設定した CML サーバーにラボを直接デプロイ（Web UI ボタン + CLI）
- **Render.com デプロイ対応**: `render.yaml` + `wsgi.py` を同梱

---

## ファイル構成

```
.
├── bin/
│   ├── clos_generator.py     # CLOS トポロジ生成コア（ClosParams + generate()）
│   ├── topology_server.py    # Flask サーバー（REST API + 静的ファイル配信）
│   ├── yaml_converter.py     # YAML（YANG モデル）↔ elements JSON 変換
│   ├── config_generator.py   # FRR frr.conf 生成（CLI + Web API 共用）
│   ├── cabling.py            # 配線リスト CSV 生成（CLI + Web API 共用）
│   ├── cml_generator.py      # CML ラボ定義 YAML 生成（CLI + Web API 共用）
│   ├── cml_sync.py           # CML REST API クライアント（認証・Push・CLI）
│   └── yaml2dot.py           # YAML → Graphviz DOT 変換スクリプト
├── web/
│   ├── index.html            # メイン UI（2 ペインレイアウト）
│   ├── app.js                # アプリ初期化・イベント配線
│   ├── design.js             # デザインパネル制御・Generate ボタン
│   ├── view3d.js             # 3D ビュー（3d-force-graph）
│   ├── view2d.js             # 2D 近傍エディタ（Cytoscape.js）
│   ├── sync.js               # 3D ↔ 2D 同期イベントバス
│   ├── utils.js              # 共通ユーティリティ
│   └── style.css             # スタイルシート
├── images/                   # yaml2dot.py で生成したトポロジ図サンプル
├── iida-network-model.yang   # YANG データモデル定義
├── clos-example.yaml         # Generate 出力 YAML のサンプル
├── example.yaml              # YANG モデル インスタンスデータのサンプル
├── .env.example              # CML 接続情報テンプレート（.env にコピーして使用）
├── render.yaml               # Render.com Blueprint 定義
├── wsgi.py                   # Gunicorn エントリポイント（本番用）
├── requirements.txt          # Python 依存パッケージ
├── README-cml.md             # CML 連携の詳細解説
├── README-yang.md            # YANG モデルの詳細解説
└── README.md                 # 本ファイル
```

---

## セットアップ

### 1. システムパッケージのインストール

Graphviz は `yaml2dot.py` でトポロジ図を生成する場合のみ必要です。

```bash
sudo apt update
sudo apt install graphviz
```

### 2. Python 仮想環境の作成と有効化

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Python パッケージのインストール

```bash
pip install -r requirements.txt
```

`requirements.txt` に含まれるパッケージ:

| パッケージ | 用途 |
|---|---|
| `flask` | Web サーバー・REST API |
| `flask-cors` | CORS ヘッダー付与 |
| `pyyaml` | YAML 読み書き |
| `pyang` | YANG モデル検証（オプション） |
| `lxml` | XML 処理（pyang の依存） |
| `gunicorn` | 本番環境用 WSGI サーバー |
| `requests` | CML REST API クライアント |
| `python-dotenv` | `.env` ファイル読み込み |

---

## 起動方法

```bash
source .venv/bin/activate
python bin/topology_server.py
```

起動後、ブラウザで `http://localhost:5000` を開きます。

環境変数 `PORT` を指定することでポートを変更できます。

```bash
PORT=8080 python bin/topology_server.py
```

---

## 使い方

### 1. トポロジを生成する

左サイドバー（デザインパネル）でパラメータを設定して **⚡ Generate** ボタンを押します。

**トポロジ構成**

| パラメータ | 説明 | 備考 |
|---|---|---|
| ティア数 | 2-tier / 3-tier | |
| Super Spine 数 | T1 ノード台数 | 3-tier のみ |
| Pod 数 | Pod 数 | 3-tier のみ |
| Spine 数/Pod | T2 ノード台数 | |
| Leaf 数/Pod | T3 ノード台数 | |
| Server 数/Leaf | T4 ノード台数 | 0 = Server なし |

**IP アドレッシング**

| パラメータ | デフォルト | 説明 |
|---|---|---|
| Loopback プレフィックス | `10.0.0.0/24` | 各ノードに /32 を払い出す |
| P2P プレフィックス | `10.1.0.0/16` | 各リンクに /31 を払い出す |

**BGP AS 番号**

| パラメータ | デフォルト | 説明 |
|---|---|---|
| Super Spine AS | `65000` | Super Spine 全台共通 |
| Spine AS ベース | `65100` | Pod/Spine ごとにインクリメント |
| Leaf AS ベース | `65200` | Leaf ごとにインクリメント |

### 2. ノードを確認する

- **3D ビュー（左ペイン）**: 全ノードの俯瞰表示。ノードをクリックすると 2D ビューに近傍が表示されます
- **2D ビュー（右ペイン）**: クリックしたノードを中心とした N ホップ近傍サブグラフ
  - ツールバーの **近傍** プルダウンでホップ数を切り替えられます（1 / 2 / 3 / 全体）
- **ノード検索**: ツールバーの検索ボックスに入力し **検索** ボタンを押すと該当ノードにフォーカスします
- **Y 軸固定**: ツールバーのチェックボックスで 3D ビューの回転軸を Y 軸に固定できます

### 3. YAML をダウンロードする

Generate 後に有効になる **YAML DL** ボタンをクリックすると、YANG モデル形式の YAML ファイルをダウンロードできます。

### 4. 各種ファイルを出力する

Generate 後（または YAML 読込後）に以下のボタンが有効になります。

| ボタン | 出力内容 |
|--------|----------|
| 📥 YAML ダウンロード | YANG モデル形式 YAML |
| 📋 FRR Config 生成 | 各デバイスの `frr.conf` をまとめた ZIP |
| 🗆 配線リスト CSV | 現場配線作業用 CSV（BOM 付き UTF-8）|
| 🖧 CML ラボ定義 DL | CML ラボ定義 YAML (`cml-lab.yaml`) |
| ▶ CML へ Push | `.env` で設定した CML サーバーに直接デプロイ |

---

## ノード命名規則

| ティア | プレフィックス | 例 |
|---|---|---|
| T1: Super Spine | `SS-` | `SS-01`, `SS-02` |
| T2: Spine | `SP-POD{n}-` | `SP-POD1-01`, `SP-POD2-02` |
| T3: Leaf | `LF-POD{n}-` | `LF-POD1-01`, `LF-POD1-04` |
| T4: Server | `SRV-POD{n}-LF{m}-` | `SRV-POD1-LF01-01` |

---

## 3D レイアウト

Tier と Pod から固定座標を計算し、force シミュレーションを無効化した静的レイアウトで表示します。

| ティア | Y 座標 | 色 |
|---|---|---|
| T1: Super Spine | 600 | 赤 `#e74c3c` |
| T2: Spine | 300 | 青 `#2980b9` |
| T3: Leaf | 0 | 緑 `#27ae60` |
| T4: Server | −300 | グレー `#7f8c8d` |

Z 軸は Pod 番号に対応し、同一 Pod のノードが Z 方向に並びます。
X 軸は同一 Tier・Pod 内のノードが等間隔に並びます。

---

## REST API

`topology_server.py` が提供するエンドポイント一覧です。

| エンドポイント | メソッド | 説明 |
|---|---|---|
| `/api/generate-clos` | POST | CLOS パラメータ → elements JSON + YANG YAML |
| `/api/load-yaml` | POST | YANG YAML → elements JSON |
| `/api/generate-config` | POST | YANG YAML → FRR 設定 ZIP |
| `/api/generate-cabling` | POST | YANG YAML → 配線リスト CSV |
| `/api/generate-cml` | POST | YANG YAML → CML ラボ定義 YAML |
| `/api/cml-status` | GET | CML 接続設定の確認（パスワード除く） |
| `/api/sync-cml` | POST | YANG YAML を CML サーバーに Push |

### `POST /api/generate-clos`

CLOS パラメータ JSON を受け取り、トポロジの elements JSON と YANG モデル形式 YAML 文字列を返します。

**リクエスト（`ClosParams` フィールド）:**

```json
{
  "tiers": 3,
  "n_super_spine": 2,
  "n_pods": 2,
  "n_spine": 2,
  "n_leaf": 4,
  "n_server": 0,
  "loopback_prefix": "10.0.0.0/24",
  "p2p_prefix": "10.1.0.0/16",
  "ss_asn": 65000,
  "spine_asn_base": 65100,
  "leaf_asn_base": 65200,
  "vendor": "Cisco",
  "model_t1": "Nexus 9516",
  "model_t2": "Nexus 9508",
  "model_t3": "Nexus 9364C",
  "model_t4": "Generic Server",
  "os_version": "NX-OS 10.3",
  "port_speed_gbps": 100
}
```

**レスポンス:**

```json
{
  "elements": {
    "nodes": [ { "data": { "id": "SS-01", "tier": 1, "pod": "", ... } }, ... ],
    "edges": [ { "data": { "id": "e-SS-01-SP-POD1-01", "source": "SS-01", ... } }, ... ]
  },
  "yaml": "iida-network-model:network-model:\n  ..."
}
```

---

## CML 連携（cml_generator.py / cml_sync.py）

Cisco Modeling Labs (CML) でトポロジを動作させるための機能です。
詳細は [README-cml.md](README-cml.md) を参照してください。

### セットアップ

```bash
cp .env.example .env
vi .env   # CML_URL / CML_USERNAME / CML_PASSWORD を設定
```

`.env` は `.gitignore` により Git 管理対象外です。パスワードがリポジトリに入ることはありません。

### Web UI から Push する

1. トポロジを Generate（または YAML 読込）
2. **▶ CML へ Push** ボタンをクリック
3. モーダルで `.env` の接続先を確認し、Lab Title を入力して **▶ Push する**

### CLI から Push する

```bash
# YANG YAML を CML に Push（同名ラボがあれば自動上書き）
python bin/cml_sync.py clos-topology.yaml

# ラボ名を指定
python bin/cml_sync.py clos-topology.yaml --title "IP-CLOS-POC"

# CML 上のラボ一覧を表示
python bin/cml_sync.py --list

# 自己署名証明書の CML に対して SSL 検証を無効化
python bin/cml_sync.py clos-topology.yaml --no-ssl-verify
```

### CML ラボ定義 YAML のみ生成する（Push しない）

```bash
python bin/cml_generator.py clos-topology.yaml
# → clos-topology.cml.yaml を生成（CML GUI から手動インポート可）
```

### 処理フロー

```
YANG YAML
  │
  ├─ cml_generator.py
  │   ├─ devices   → CML nodes (frr ノード定義、Tier 別 2D 座標)
  │   ├─ interface → eth0/eth1/... に変換して frr.conf を埋め込み
  │   └─ connections → CML links
  │
  └─ cml_sync.py (.env から認証情報取得)
      ├─ POST /api/v0/authenticate → JWT トークン
      ├─ 同名ラボ検索 → 停止 → 削除
      └─ POST /api/v0/import → ラボ作成
```

---

## FRR 設定ファイルの生成（config_generator.py）

`bin/config_generator.py` は YANG モデル形式の YAML から各デバイスの FRR (`frr.conf`) を生成します。
Web UI の **📋 FRR Config 生成** ボタンでも同じ機能を利用できますが、このスクリプトを使うとターミナルから直接実行できます。

### 生成される設定内容

#### Numbered モード（デフォルト）

| 項目 | 内容 |
|---|---|
| インターフェース設定 | P2P リンクの IP アドレス + 接続先 description |
| ループバック設定 | `interface lo` に `/32` アドレス |
| BGP 設定 | eBGP ピアグループ `FABRIC`（BFD・タイマー付き）、全隣接ノードの `neighbor` 設定 |
| プレフィックスリスト | `PL-LOOPBACK-ONLY`（ループバック /32 のみ広告） |

#### BGP Unnumbered モード（RFC 5549）

IP アドレッシングセクションの **BGP Unnumbered** チェックボックスを有効にすると、P2P /31 アドレスの代わりに IPv6 link-local で eBGP セッションを確立する設定を生成します。

| 項目 | Numbered | Unnumbered (RFC 5549) |
|---|---|---|
| インターフェース | `ip address 10.1.x.x/31` | `ipv6 nd ra-interval 5` + `no ipv6 nd suppress-ra` |
| ピアグループ | `neighbor FABRIC` （ASN 個別設定） | `neighbor FABRIC remote-as external` |
| ネイバー定義 | `neighbor 10.1.x.x peer-group FABRIC` | `neighbor Ethernet1/N interface peer-group FABRIC` |
| address-family | 標準 | `neighbor FABRIC extended-nexthop` 追加 |

`config_generator.py` および `/api/generate-config` は YAML を自動検出して適切なテンプレートを展開します（YAML 読込時も対応）。

サーバー（`device-type: server`）の設定は生成対象外です。

### 使い方

```bash
# ヘルプを表示
python bin/config_generator.py

# デフォルト: ./frr-configs/<デバイス名>/frr.conf を生成
python bin/config_generator.py clos-topology.yaml

# 出力ディレクトリを指定
python bin/config_generator.py clos-topology.yaml -o /path/to/output

# ZIP ファイルとして出力（デフォルトファイル名: frr-configs.zip）
python bin/config_generator.py clos-topology.yaml --zip

# ZIP ファイル名を指定して出力
python bin/config_generator.py clos-topology.yaml --zip -o frr.zip
```

### 出力構造の例（3-tier: SS×2, Pod×2, Spine×2, Leaf×3）

```
frr-configs/
├── SS-01/frr.conf
├── SS-02/frr.conf
├── SP-POD1-01/frr.conf
├── SP-POD1-02/frr.conf
├── LF-POD1-01/frr.conf
├── LF-POD1-02/frr.conf
├── LF-POD1-03/frr.conf
├── SP-POD2-01/frr.conf
├── SP-POD2-02/frr.conf
├── LF-POD2-01/frr.conf
├── LF-POD2-02/frr.conf
└── LF-POD2-03/frr.conf
```

### 典型的なデプロイフロー

```bash
# 1. Web UI で Generate → 📥 YAML ダウンロード、または generate-clos API で YAML を取得
# 2. FRR 設定を生成
python bin/config_generator.py clos-topology.yaml -o ./device-configs

# 3. 各デバイスへ配布
scp device-configs/LF-POD1-01/frr.conf leaf01:/etc/frr/frr.conf
ssh leaf01 systemctl restart frr
```

---

## 配線リストの生成（cabling.py）

`bin/cabling.py` は YANG モデル形式の YAML から現場配線作業用の CSV を生成します。
Web UI の **🗆 配線リスト CSV** ボタンでも同じ機能を利用できます。

### CSV の列構成

| 列 | 内容 | 例 |
|---|---|---|
| 接続元ラック | 機器の location 値 | `DC-Pod1-SpineRow` |
| 接続元機器 | デバイス ID | `SP-POD1-01` |
| 接続元ポート | インターフェース ID | `Ethernet1/3` |
| 接続先ラック | 機器の location 値 | `DC-Pod1-Rack01` |
| 接続先機器 | デバイス ID | `LF-POD1-01` |
| 接続先ポート | インターフェース ID | `Ethernet1/1` |
| ケーブル種別 | cable-type | `100G` |

ソート順: 接続元ラック → 接続元機器 → 接続元ポート（ポート番号は自然順）

CSV は BOM 付き UTF-8 で出力されるため、Excel で文字化けせずに直接開けます。

### 使い方

```bash
# ヘルプを表示
python bin/cabling.py

# デフォルト: ./cabling-list.csv を生成
python bin/cabling.py clos-topology.yaml

# 出力ファイル名を指定
python bin/cabling.py clos-topology.yaml -o /path/to/cabling.csv
```

### 出力例（3-tier: SS×2, Pod×2, Spine×2, Leaf×3）

```
接続元ラック,接続元機器,接続元ポート,接続先ラック,接続先機器,接続先ポート,ケーブル種別
DC-Core,SS-01,Ethernet1/1,DC-Pod1-SpineRow,SP-POD1-01,Ethernet1/1,100G
DC-Core,SS-01,Ethernet1/2,DC-Pod1-SpineRow,SP-POD1-02,Ethernet1/1,100G
...
DC-Pod1-SpineRow,SP-POD1-01,Ethernet1/3,DC-Pod1-Rack01,LF-POD1-01,Ethernet1/1,100G
DC-Pod1-SpineRow,SP-POD1-01,Ethernet1/4,DC-Pod1-Rack02,LF-POD1-02,Ethernet1/1,100G
...
```

---

## Graphviz トポロジ図の生成（yaml2dot.py）

`bin/yaml2dot.py` は YANG モデル形式の YAML から Graphviz DOT ファイルを生成します。
（Web UI とは独立したスクリプトです）

```bash
# L1（物理トポロジ）のみ
python bin/yaml2dot.py example.yaml | dot -Tpng -o images/topology-l1.png

# L1 + L2（VLAN クラスター）
python bin/yaml2dot.py example.yaml --l2 | dot -Tpng -o images/topology-l1-l2.png

# L1 + L3（IP アドレス）
python bin/yaml2dot.py example.yaml --l3 | dot -Tpng -o images/topology-l1-l3.png

# L1 + L2 + L3（全情報）
python bin/yaml2dot.py example.yaml --l2 --l3 | dot -Tpng -o images/topology-l1-l2-l3.png
```

### トポロジ図サンプル

#### L1（物理トポロジ）
![L1 トポロジ](images/topology-l1.png)

#### L1 + L2（VLAN クラスター表示）
![L1+L2 トポロジ](images/topology-l1-l2.png)

#### L1 + L3（IP アドレス表示）
![L1+L3 トポロジ](images/topology-l1-l3.png)

#### L1 + L2 + L3（全情報）
![L1+L2+L3 トポロジ](images/topology-l1-l2-l3.png)

---

## Render.com へのデプロイ

`render.yaml`（Blueprint）と `wsgi.py`（Gunicorn エントリポイント）を同梱しています。

### 手順

1. GitHub にリポジトリを push する
2. [dashboard.render.com](https://dashboard.render.com) にログインし **New → Blueprint** を選択
3. GitHub リポジトリを接続して対象リポジトリを選択
4. `render.yaml` が自動検出されるので **Apply** をクリック
5. ビルド完了後、`https://<サービス名>.onrender.com` でアクセス可能

Blueprint を使わず手動で設定する場合は **New → Web Service** を選び以下を入力します。

| 項目 | 値 |
|---|---|
| Build Command | `pip install -r requirements.txt` |
| Start Command | `gunicorn --bind 0.0.0.0:$PORT wsgi:app` |

### 注意事項

| 項目 | 内容 |
|---|---|
| 無料プランのスリープ | 15 分間アクセスがないと停止。次のリクエストで再起動（数秒〜数十秒かかる） |
| ファイルシステム | 無料プランのストレージは一時的。再起動でローカルファイルが消える |
| Python バージョン | `render.yaml` の `PYTHON_VERSION` 環境変数で変更可能 |

---

## 関連ドキュメント

| ファイル | 内容 |
|---------|------|
| [README-cml.md](README-cml.md) | CML 連携の実装詳細・戦略 |
| [README-yang.md](README-yang.md) | YANG データモデルの詳細解説 |

---

## YANG モデル

`iida-network-model.yang` は物理層・L2・L3 の 3 階層でネットワークトポロジを表現する YANG データモデルです。
詳細は [README-yang.md](README-yang.md) を参照してください。

`pyang` でモデルを検証・確認できます。

```bash
# 構文検証
pyang iida-network-model.yang

# ツリー表示
pyang -f tree iida-network-model.yang
```
