# CML (Cisco Modeling Labs) 連携

ip-clos-designer で生成した IP CLOS トポロジを Cisco Modeling Labs (CML) で実際に動作させるための機能です。
YANG YAML から CML のラボ定義ファイルを生成し、FRR が稼働する仮想ネットワーク環境を CML 上に自動展開できます。

---

## アーキテクチャ

```
YANG YAML
  │
  ├─ bin/cml_generator.py ─────────────────────────────────────────┐
  │     ・devices     → CML nodes (frr ノード定義・Tier 別 2D 座標)  │
  │     ・interfaces  → eth0/eth1/... に変換して frr.conf を埋め込み  │
  │     ・connections → CML links                                    │
  │                           ↓                                     │
  │                    CML ラボ定義 YAML                              │
  │                    (cml-lab.yaml)                                │
  │                           │                                     │
  │              ┌────────────┴─────────────┐                       │
  │              ▼                          ▼                       │
  │         ファイル DL               bin/cml_sync.py               │
  │       (手動 import)            (.env から認証情報を読み込み)      │
  │                                         │                       │
  │                               POST /api/v0/import               │
  │                                         ↓                       │
  └──────────────────────────────── CML サーバー ───────────────────┘
```

### 出力物の対応

| 出力物 | 生成方法 | 用途 |
|--------|---------|------|
| `frr-configs.zip` | FRR Config 生成 ボタン / `config_generator.py` | 実機・コンテナへの FRR 設定投入 |
| `cabling-list.csv` | 配線リスト CSV ボタン / `cabling.py` | 現場配線作業用 |
| `cml-lab.yaml` | **CML ラボ定義 DL ボタン / `cml_generator.py`** | CML への手動インポート |
| CML ラボ直接作成 | **▶ CML へ Push ボタン / `cml_sync.py`** | CML への自動デプロイ |

---

## セットアップ

### 1. `.env` ファイルを作成する

```bash
cp .env.example .env
```

`.env` を編集して CML の接続情報を設定します。

```ini
CML_URL=https://cml-server.example.com
CML_USERNAME=admin
CML_PASSWORD=your-password-here
CML_VERIFY_SSL=true          # 自己署名証明書の場合は false
```

`.env` は `.gitignore` に登録済みのため、Git には含まれません。

### 2. Python パッケージのインストール

```bash
pip install -r requirements.txt
```

CML 連携で追加される依存パッケージ:

| パッケージ | 用途 |
|-----------|------|
| `requests` | CML REST API との HTTP 通信 |
| `python-dotenv` | `.env` ファイルの読み込み |

---

## Web UI からの操作

Generate（またはYAML 読込）後、デザインパネルに以下のボタンが有効になります。

### 🖧 CML ラボ定義 DL

CML ラボ定義 YAML (`cml-lab.yaml`) をダウンロードします。
CML の GUI から **Import Lab** でこのファイルをインポートして手動でラボを作成できます。

### ▶ CML へ Push

`.env` で設定した CML サーバーにラボを直接デプロイします。

```
[▶ CML へ Push] をクリック
        ↓
┌────────────────────────────────────────┐
│  ▶ CML へ Push                      ✕ │
├────────────────────────────────────────┤
│  Server  https://cml.example.com       │  ← .env の値を表示（読み取り専用）
│  User    admin                         │
│  Lab Title │ IP-CLOS-Lab              │  ← 変更可能
│  Push 後   │ ☐ ラボを起動する          │  ← チェックすると Push 完了後にラボを自動起動
├────────────────────────────────────────┤
│              [▶ Push する] [キャンセル] │
└────────────────────────────────────────┘
```

- `.env` が未設定の場合、Push ボタンは無効化されエラーメッセージを表示します
- 同名ラボが CML に存在する場合は停止 → 削除 → 再作成します
- 「ラボを起動する」をチェックすると、Push 完了後に CML が全ノードを起動します

---

## CLI からの操作

### ラボを Push する

```bash
# YANG YAML を CML に Push（同名ラボがあれば自動上書き）
python bin/cml_sync.py clos-topology.yaml

# Push 後にラボを起動する
python bin/cml_sync.py clos-topology.yaml --start

# ラボ名を指定
python bin/cml_sync.py clos-topology.yaml --title "IP-CLOS-POC"

# Push して起動、ラボ名も指定
python bin/cml_sync.py clos-topology.yaml --title "IP-CLOS-POC" --start

# 自己署名証明書の CML に対して SSL 検証を無効化
python bin/cml_sync.py clos-topology.yaml --no-ssl-verify

# 同名ラボを上書きせず、新規ラボとして追加
python bin/cml_sync.py clos-topology.yaml --no-overwrite
```

### CML 上のラボ一覧を確認する

```bash
python bin/cml_sync.py --list
```

出力例:

```
CML サーバー: https://cml.example.com
ラボ一覧を取得中...
  Lab ID                                Title                           State
  ------------------------------------------------------------------------
  a1b2c3d4-...                          IP-CLOS-Lab                     STOPPED
  e5f6g7h8-...                          My-Other-Lab                    STARTED
```

### CML ラボ定義 YAML のみ生成する（Push しない）

```bash
python bin/cml_generator.py clos-topology.yaml
# → clos-topology.cml.yaml を生成
```

オプション:

```bash
python bin/cml_generator.py clos-topology.yaml -o my-lab.yaml
python bin/cml_generator.py clos-topology.yaml --node-def frr
python bin/cml_generator.py clos-topology.yaml --width 1920 --height 1080
```

---

## CML ラボ定義の仕様

### ノード定義

デフォルトのノード定義は `frr`（CML 専用 FRR ノード）です。FRR が事前インストールされており、`configuration` フィールドに **frr.conf の内容をそのまま** 渡すだけで起動時に適用されます。

```yaml
nodes:
  - id: n0
    label: SS-01
    node_definition: frr
    x: 533
    y: 90
    configuration: |        # ← frr.conf をそのまま埋め込み
      frr version 9.1
      hostname SS-01
      interface eth0
       ip address 10.1.0.0/31
      ...
    interfaces:
      - id: i0
        label: eth0
        slot: 0
        type: physical
```

### インターフェース名マッピング

YANG モデルの論理インターフェース名を CML のスロット番号に変換します。

```
YANG interface-id (定義順)
  Loopback0   → frr.conf の "interface lo" のみ (CML インターフェースには含めない)
  Ethernet1/1 → slot 0 → eth0
  Ethernet1/2 → slot 1 → eth1
  Ethernet1/3 → slot 2 → eth2
  Ethernet1/4 → slot 3 → eth3
```

frr.conf 内のインターフェース名も自動で `eth0`, `eth1`, ... に置換されます。

**変換例 (SS-01):**

```
YANG モデル               CML frr.conf
──────────────────        ──────────────────────────
interface Ethernet1/1  →  interface eth0
 ip address 10.1.0.0/31    ip address 10.1.0.0/31
interface Ethernet1/2  →  interface eth1
 ip address 10.1.0.2/31    ip address 10.1.0.2/31
interface lo           →  interface lo
 ip address 10.0.0.1/32    ip address 10.0.0.1/32
```

### 2D レイアウト座標

ホスト名プレフィックスから Tier を判定して自動配置します。

| Tier | ホスト名パターン | y 座標 |
|------|----------------|--------|
| Tier 1 (Super Spine) | `SS-*` | canvas_height × 0.10 |
| Tier 2 (Spine)       | `SP-*` | canvas_height × 0.35 |
| Tier 3 (Leaf)        | `LF-*` | canvas_height × 0.65 |
| Tier 4 (Server)      | `device-type: server/host` | canvas_height × 0.90 |

各 Tier 内では x 軸方向に均等配置します（デフォルト: canvas 1600 × 900 px）。

---

## REST API

`topology_server.py` が提供する CML 関連エンドポイントです。

### `GET /api/cml-status`

サーバー側の CML 設定状況を返します。パスワードは含みません。

```json
// .env 設定済みの場合
{
  "configured": true,
  "cml_url": "https://cml.example.com",
  "cml_username": "admin"
}

// .env 未設定の場合
{
  "configured": false,
  "cml_url": "",
  "cml_username": ""
}
```

### `POST /api/generate-cml`

YANG YAML テキストを受け取り、CML ラボ定義 YAML ファイルを返します。

```
Body : YANG YAML テキスト (Content-Type: text/plain)
Resp : application/yaml  (filename: cml-lab.yaml)
```

### `POST /api/sync-cml`

YANG YAML を CML サーバーに直接 Push します。認証情報はサーバー側の `.env` から取得します。

```json
// リクエスト (JSON)
{
  "yaml_text":  "<YANG YAML 文字列>",
  "lab_title":  "IP-CLOS-Lab",
  "auto_start": false          // true にすると Push 後にラボを自動起動
}

// レスポンス（成功）
{
  "lab_id":    "a1b2c3d4-e5f6-...",
  "lab_url":   "https://cml.example.com/lab/a1b2c3d4-e5f6-...",
  "lab_state": "STOPPED"       // auto_start=true の場合は "STARTED" 等
}

// レスポンス（エラー）
{
  "error": "CML 接続情報が未設定です。..."
}
```

---

## ファイル一覧

| ファイル | 内容 |
|---------|------|
| `bin/cml_generator.py` | CML ラボ定義 YAML 生成コア（座標計算・interface 名変換） |
| `bin/cml_sync.py` | CML REST API クライアント（認証・ラボ Push・CLI） |
| `bin/topology_server.py` | `/api/generate-cml` / `/api/cml-status` / `/api/sync-cml` |
| `web/design.js` | CML ボタン・Push モーダルのロジック |
| `web/index.html` | CML ボタン・モーダル HTML |
| `web/style.css` | CML モーダルのスタイル |
| `.env.example` | 接続情報テンプレート（コピーして `.env` を作成） |
| `.env` | 接続情報（Git 管理外） |

---

## CML REST API リファレンス (使用エンドポイント)

| メソッド | エンドポイント | 用途 |
|---------|-------------|------|
| `POST` | `/api/v0/authenticate` | ユーザー認証 → JWT トークン |
| `GET` | `/api/v0/labs` | ラボ一覧取得 |
| `GET` | `/api/v0/labs/{lab_id}` | ラボ詳細取得（state 確認） |
| `PUT` | `/api/v0/labs/{lab_id}/start` | ラボ起動 |
| `PUT` | `/api/v0/labs/{lab_id}/stop` | ラボ停止 |
| `DELETE` | `/api/v0/labs/{lab_id}` | ラボ削除 |
| `POST` | `/api/v0/import` | ラボ定義 YAML をインポートして新規作成 |

CML API 公式ドキュメント: https://developer.cisco.com/docs/modeling-labs/


---
