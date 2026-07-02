# iida-network-model YANG モデル解説

## 概要

`iida-network-model.yang` は、ネットワークのトポロジーを物理層・レイヤー2・レイヤー3の3階層で表現するための YANG データモデルです。OpenConfig の設計思想を参考に、ネットワーク構成の標準的な記述を目的として設計されています。

| 項目 | 値 |
|---|---|
| YANG バージョン | 1.1 |
| モジュール名 | `iida-network-model` |
| 名前空間 | `urn:iida:params:xml:ns:yang:iida-network-model` |
| プレフィックス | `nnm` |
| リビジョン | 2023-11-20 |
| 組織 | IIDA Inc. |

### インポートしている標準モジュール

| モジュール | プレフィックス | 用途 |
|---|---|---|
| `ietf-inet-types` | `inet` | IPv4 アドレス・プレフィックス型 |
| `ietf-yang-types` | `yang` | MAC アドレス型 |

---

## モデル構造

最上位コンテナは `network-model` で、その配下に3つの階層コンテナが存在します。

```
network-model
├── physical-layer      # 物理層（デバイス・物理接続）
│   ├── device []       # デバイスリスト
│   │   └── interface []  # インターフェースリスト
│   └── physical-connection []  # 物理ケーブル接続リスト
├── layer2-layer        # レイヤー2（VLAN・L2設定）
│   ├── vlan []
│   └── layer2-interface-config []
└── layer3-layer        # レイヤー3（IPアドレス・ルーティング）
    ├── ip-subnet []
    ├── layer3-interface-config []
    ├── host-config []
    └── static-route []
```

---

## 共通グルーピング

モデル全体で再利用されるグルーピングが2つ定義されています。

### `device-identification`

| リーフ | 型 | 説明 |
|---|---|---|
| `device-id` | `string` (パターン: `[a-zA-Z0-9_-]+`, 最大64文字) | デバイスの一意識別子 |
| `device-name` | `string` (最大128文字) | デバイスの人間可読な名称 |
| `device-type` | `enumeration` | デバイスの機能種別（下表参照） |

`device-type` の列挙値:

| 値 | 説明 |
|---|---|
| `router` | ルーター |
| `switch` | スイッチ |
| `server` | サーバー |
| `firewall` | ファイアウォール |
| `host` | ホスト端末 |
| `load-balancer` | ロードバランサー |

### `interface-identification`

| リーフ | 型 | 説明 |
|---|---|---|
| `interface-id` | `string` (パターン: `[a-zA-Z0-9_./-]+`, 最大128文字) | インターフェースの一意識別子 (例: `Gi0/1`, `eth0`) |

---

## physical-layer（物理層）

### `device` リスト

キー: `device-id`

デバイス共通情報に加え、以下のリーフを持ちます。

| リーフ | 型 | 説明 |
|---|---|---|
| `vendor` | `string` | ベンダー名 (例: Cisco, Juniper) |
| `model` | `string` | モデル名 |
| `os-version` | `string` | OS バージョン |
| `location` | `string` | 物理設置場所 (例: `Rack-A01`) |

#### `interface` サブリスト

キー: `interface-id`

| リーフ | 型 | 説明 |
|---|---|---|
| `description` | `string` | インターフェースの説明 |
| `port-type` | `enumeration` | ポートの媒体種別（`ethernet-铜` / `ethernet-光` / `serial` / `other`） |
| `hardware-mac-address` | `yang:mac-address` | MAC アドレス |
| `port-speed-gbps` | `uint16` (単位: Gbps) | ポート速度 |

### `physical-connection` リスト

キー: `connection-id`

2つのデバイス間の物理ケーブル接続を表現します。

| リーフ | 型 | 説明 |
|---|---|---|
| `connection-id` | `string` | 接続の一意識別子 |
| `device1-id` | `leafref` → `device/device-id` | 接続元デバイス |
| `interface1-id` | `leafref` → 対応デバイスの `interface/interface-id` | 接続元インターフェース |
| `device2-id` | `leafref` → `device/device-id` | 接続先デバイス |
| `interface2-id` | `leafref` → 対応デバイスの `interface/interface-id` | 接続先インターフェース |
| `cable-type` | `string` | ケーブル種別 (例: `Cat6`, `OS2`) |
| `length-meters` | `decimal64` (0.01以上, 単位: meters) | ケーブル長 |

---

## layer2-layer（レイヤー2）

### `vlan` リスト

キー: `vlan-id`

| リーフ | 型 | 説明 |
|---|---|---|
| `vlan-id` | `uint16` (1〜4094) | VLAN ID |
| `name` | `string` | VLAN の名称 |

### `layer2-interface-config` リスト

キー: `device-id interface-id`（複合キー）

各インターフェースのレイヤー2モードを定義します。

| リーフ/リスト | 型 | 説明 |
|---|---|---|
| `device-id` | `leafref` → `device/device-id` | 対象デバイス |
| `interface-id` | `leafref` → 対応デバイスの `interface/interface-id` | 対象インターフェース |
| `l2-mode` | `enumeration` | L2 動作モード（下表参照） |
| `access-vlan` | `leafref` → `vlan/vlan-id` | アクセスポートの所属 VLAN（`access` モード時必須） |
| `trunk-vlans` | リスト (`vlan-id`) | トランクポートで許可する VLAN 一覧（`trunk` モード時） |
| `native-vlan` | `leafref` → `vlan/vlan-id` | トランクポートのネイティブ VLAN（`trunk` モード時） |

`l2-mode` の列挙値:

| 値 | 説明 |
|---|---|
| `access` | アクセスポート（1 VLAN のみ） |
| `trunk` | トランクポート（複数 VLAN を通過） |
| `layer3` | L3 ルーティング用（L2 スイッチングなし） |

> **`when` 条件**: `access-vlan` は `l2-mode = 'access'` の場合のみ有効。`trunk-vlans` と `native-vlan` は `l2-mode = 'trunk'` の場合のみ有効。

---

## layer3-layer（レイヤー3）

### `ip-subnet` リスト

キー: `subnet-id`

| リーフ | 型 | 説明 |
|---|---|---|
| `subnet-id` | `string` | サブネットの一意識別子 |
| `prefix` | `inet:ipv4-prefix` | CIDR 形式のネットワークプレフィックス (例: `192.168.1.0/24`) |
| `description` | `string` | サブネットの説明 |
| `associated-vlan-id` | `leafref` → `vlan/vlan-id` (任意) | 関連する VLAN ID |

### `layer3-interface-config` リスト

キー: `device-id interface-id`（複合キー）

インターフェースの IP アドレス設定を定義します。

| リーフ/コンテナ | 型 | 説明 |
|---|---|---|
| `device-id` | `leafref` → `device/device-id` | 対象デバイス |
| `interface-id` | `leafref` → 対応デバイスの `interface/interface-id` | 対象インターフェース |
| `addresses` | リスト (キー: `ip-address`) | IP アドレス一覧（マルチホーミング対応） |
| `addresses/ip-address` | `inet:ipv4-address` | IPv4 アドレス |
| `addresses/prefix-length` | `uint8` (0〜32) | プレフィックス長 |
| `addresses/associated-subnet-id` | `leafref` → `ip-subnet/subnet-id` (任意) | 所属サブネット参照 |
| `ip-routing-enabled` | `boolean` (デフォルト: `true`) | IP ルーティングの有効/無効 |
| `ipv4-routing/ospf-area` | `string` | OSPF エリア ID (例: `0.0.0.0`) |

### `host-config` リスト

キー: `device-id`

ルーターではないホスト機器の IP 設定を定義します。

| リーフ | 型 | 説明 |
|---|---|---|
| `device-id` | `leafref` → `device/device-id` | 対象ホストデバイス |
| `primary-ip-address` | `inet:ipv4-address` | プライマリ IP アドレス |
| `primary-prefix-length` | `uint8` (0〜32) | プレフィックス長 |
| `default-gateway` | `inet:ipv4-address` | デフォルトゲートウェイ |
| `associated-subnet-id` | `leafref` → `ip-subnet/subnet-id` (任意) | 所属サブネット参照 |

### `static-route` リスト

キー: `destination-prefix next-hop`（複合キー）

| リーフ | 型 | 説明 |
|---|---|---|
| `device-id` | `leafref` → `device/device-id` | スタティックルートを設定するデバイス |
| `destination-prefix` | `inet:ipv4-prefix` | 宛先ネットワーク (CIDR) |
| `next-hop` | `inet:ipv4-address` | ネクストホップ IP アドレス |
| `administrative-distance` | `uint8` (デフォルト: `1`) | アドミニストレーティブディスタンス |

---

## leafref による参照整合性

このモデルでは、`leafref` を使って各階層間の参照整合性を保証しています。

```
physical-layer/device/device-id
    ↑ 参照元
    ├── physical-connection/device1-id, device2-id
    ├── layer2-interface-config/device-id
    ├── layer3-interface-config/device-id
    ├── host-config/device-id
    └── static-route/device-id

layer2-layer/vlan/vlan-id
    ↑ 参照元
    ├── layer2-interface-config/access-vlan
    ├── layer2-interface-config/trunk-vlans/vlan-id
    ├── layer2-interface-config/native-vlan
    └── layer3-layer/ip-subnet/associated-vlan-id

layer3-layer/ip-subnet/subnet-id
    ↑ 参照元
    ├── layer3-interface-config/addresses/associated-subnet-id
    └── host-config/associated-subnet-id
```

---

## 利用例

`example.yaml` は本モデルのインスタンスデータ例です。以下のツールで DOT 形式のネットワーク図に変換できます。

```bash
# YAML → DOT 変換
python bin/yaml2dot.py example.yaml -o output.dot

# DOT → PNG 変換（Graphviz が必要）
dot -Tpng output.dot -o output.png
```

---

## 拡張ポイント

現バージョンは基本構成のみを対象としており、以下の拡張が想定されています。

- **IPv6 対応**: `ietf-inet-types` の `ipv6-address` / `ipv6-prefix` を使った IPv6 アドレス設定
- **ルーティングプロトコル**: OSPF・BGP などのグローバル設定コンテナ
- **管理状態・運用状態**: OpenConfig 流の `config` / `state` 分離
- **L2 プロトコル**: STP 設定、EtherChannel (LAG) 設定
- **高可用性**: HSRP / VRRP 設定
- **セキュリティ**: ACL、NAT 設定
