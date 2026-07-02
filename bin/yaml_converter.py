#!/usr/bin/env python3
"""YAML（YANG モデル）↔ トポロジエディタ用 JSON 変換モジュール。

3d-force-graph と Cytoscape.js の共通 elements 形式に変換する。

Node data フィールド:
  id, label, device_type, tier, pod, vendor, model, os_version, location
  fx, fy, fz  … 3D 固定座標

Edge data フィールド:
  id, source, target, connection_id, cable_type, length_meters,
  interface1_id, interface2_id
"""

from __future__ import annotations

import re
from typing import Any


# ---------------------------------------------------------------------------
# Tier / Pod 検出
# ---------------------------------------------------------------------------

# device-id プレフィックス → (tier番号, pod名)
_TIER_MAP: list[tuple[re.Pattern[str], int, str]] = [
    (re.compile(r'^SS-', re.I),         1, ''),
    (re.compile(r'^SP-POD(\d+)-', re.I), 2, ''),  # pod は match から取得
    (re.compile(r'^LF-POD(\d+)-', re.I), 3, ''),
    (re.compile(r'^SRV-POD(\d+)-', re.I), 4, ''),
    (re.compile(r'^SRV-', re.I),         4, ''),
]

# Tier → Y 座標（3D）
_TIER_Y: dict[int, int] = {1: 600, 2: 300, 3: 0, 4: -300}


def _detect_tier_pod(device_id: str) -> tuple[int, str]:
    """device-id からティア番号と Pod 名を返す。"""
    for pattern, tier, _ in _TIER_MAP:
        m = pattern.match(device_id)
        if m:
            pod = m.group(1) if m.lastindex and m.lastindex >= 1 else ''
            return tier, (f'pod{pod}' if pod else '')
    return 0, ''


def _compute_3d_positions(devices: list[dict]) -> dict[str, tuple[float, float, float]]:
    """各デバイスの 3D 固定座標 (fx, fy, fz) を計算する。

    Y 軸 = ティア層（上: T1, 下: Server）
    X 軸 = 同一層・同一 Pod 内でのインデックス
    Z 軸 = Pod 番号（Pod1: -200, Pod2: +200 など）
    """
    # ティア × Pod ごとにデバイスをグループ化
    groups: dict[tuple[int, str], list[str]] = {}
    for dev in devices:
        dev_id = dev['device-id']
        tier, pod = _detect_tier_pod(dev_id)
        key = (tier, pod)
        groups.setdefault(key, []).append(dev_id)

    # Pod → Z 座標マッピング（pod1=-200, pod2=+200 など）
    pod_names = sorted({pod for (_, pod) in groups.keys() if pod})
    n_pods = len(pod_names)
    pod_z: dict[str, float] = {}
    for i, pname in enumerate(pod_names):
        pod_z[pname] = (i - (n_pods - 1) / 2) * 300.0

    positions: dict[str, tuple[float, float, float]] = {}
    for (tier, pod), dev_ids in groups.items():
        y = float(_TIER_Y.get(tier, 0))
        z = pod_z.get(pod, 0.0)
        n = len(dev_ids)
        for idx, dev_id in enumerate(sorted(dev_ids)):
            x = (idx - (n - 1) / 2) * 200.0
            positions[dev_id] = (x, y, z)

    return positions


# ---------------------------------------------------------------------------
# YAML → JSON (elements)
# ---------------------------------------------------------------------------

def yaml_to_elements(network_yaml: dict) -> dict[str, list[dict]]:
    """YANG モデルの YAML を nodes/edges の elements 形式に変換する。

    Returns:
        {"nodes": [...], "edges": [...]}
    """
    model = network_yaml.get('iida-network-model:network-model', {})
    physical = model.get('physical-layer', {})
    devices: list[dict] = physical.get('device', [])
    connections: list[dict] = physical.get('physical-connection', [])

    # 3D 座標計算
    positions = _compute_3d_positions(devices)

    # ノード生成
    nodes: list[dict] = []
    for dev in devices:
        dev_id = dev['device-id']
        tier, pod = _detect_tier_pod(dev_id)
        fx, fy, fz = positions.get(dev_id, (0.0, 0.0, 0.0))
        node: dict[str, Any] = {
            'data': {
                'id':          dev_id,
                'label':       dev.get('device-name', dev_id),
                'device_type': dev.get('device-type', ''),
                'tier':        tier,
                'pod':         pod,
                'vendor':      dev.get('vendor', ''),
                'model':       dev.get('model', ''),
                'os_version':  dev.get('os-version', ''),
                'location':    dev.get('location', ''),
                'asn':         dev.get('asn', 0),
                'loopback':    dev.get('loopback', ''),
                # 3D 固定座標
                'fx': fx,
                'fy': fy,
                'fz': fz,
            }
        }
        nodes.append(node)

    # エッジ生成
    edges: list[dict] = []
    for conn in connections:
        conn_id = conn.get('connection-id', '')
        # endpoint[] リスト形式（新）と device1-id/device2-id フラット形式（旧）の両方に対応
        ep = conn.get('endpoint', [])
        if ep:
            ep0 = ep[0] if len(ep) > 0 else {}
            ep1 = ep[1] if len(ep) > 1 else {}
            src    = ep0.get('device-id', '')
            dst    = ep1.get('device-id', '')
            ifc1   = ep0.get('interface-id', '')
            ifc2   = ep1.get('interface-id', '')
        else:
            src    = conn.get('device1-id', '')
            dst    = conn.get('device2-id', '')
            ifc1   = conn.get('interface1-id', '')
            ifc2   = conn.get('interface2-id', '')
        edge: dict[str, Any] = {
            'data': {
                'id':            conn_id,
                'source':        src,
                'target':        dst,
                'connection_id': conn_id,
                'cable_type':    conn.get('cable-type', ''),
                'length_meters': conn.get('length-meters', ''),
                'interface1_id': ifc1,
                'interface2_id': ifc2,
            }
        }
        edges.append(edge)

    return {'nodes': nodes, 'edges': edges}


# ---------------------------------------------------------------------------
# YAML マージ更新（PATCH 操作）
# ---------------------------------------------------------------------------

def apply_patch(network_yaml: dict, patch: dict) -> dict:
    """PATCH リクエストの操作を YAML モデルに適用して返す。

    patch 形式:
        {"type": "update_device",   "id": "SS-01",  "fields": {...}}
        {"type": "update_connection","id": "T1T2-...", "fields": {...}}
        {"type": "delete_node",      "id": "SS-01"}
        {"type": "delete_connection","id": "T1T2-..."}
        {"type": "add_connection",   "data": {...}}  # physical-connection 1 件分
    """
    model = network_yaml['iida-network-model:network-model']
    physical = model.setdefault('physical-layer', {})
    devices: list[dict] = physical.setdefault('device', [])
    connections: list[dict] = physical.setdefault('physical-connection', [])

    op = patch.get('type')

    if op == 'update_device':
        dev_id = patch['id']
        fields = patch.get('fields', {})
        for dev in devices:
            if dev['device-id'] == dev_id:
                # YANG モデルのキー名（ハイフン区切り）に変換して更新
                _field_map = {
                    'device_name': 'device-name',
                    'device_type': 'device-type',
                    'vendor':      'vendor',
                    'model':       'model',
                    'os_version':  'os-version',
                    'location':    'location',
                }
                for js_key, yaml_key in _field_map.items():
                    if js_key in fields:
                        dev[yaml_key] = fields[js_key]
                break

    elif op == 'update_connection':
        conn_id = patch['id']
        fields = patch.get('fields', {})
        for conn in connections:
            if conn.get('connection-id') == conn_id:
                _field_map = {
                    'cable_type':    'cable-type',
                    'length_meters': 'length-meters',
                }
                for js_key, yaml_key in _field_map.items():
                    if js_key in fields:
                        conn[yaml_key] = fields[js_key]
                break

    elif op == 'delete_node':
        dev_id = patch['id']
        physical['device'] = [d for d in devices if d['device-id'] != dev_id]
        # 関連する接続も削除（endpoint[] 形式・旧フラット形式の両方に対応）
        def _conn_involves(c: dict, target_id: str) -> bool:
            ep = c.get('endpoint', [])
            if ep:
                return any(e.get('device-id') == target_id for e in ep)
            return c.get('device1-id') == target_id or c.get('device2-id') == target_id
        physical['physical-connection'] = [
            c for c in connections if not _conn_involves(c, dev_id)
        ]

    elif op == 'delete_connection':
        conn_id = patch['id']
        physical['physical-connection'] = [
            c for c in connections if c.get('connection-id') != conn_id
        ]

    elif op == 'add_connection':
        conn_data = patch.get('data', {})
        # JS キー → YANG モデル形式（endpoint[] リスト）
        new_conn: dict[str, Any] = {
            'connection-id': conn_data.get('connection_id', ''),
            'endpoint': [
                {
                    'device-id':    conn_data.get('device1_id', ''),
                    'interface-id': conn_data.get('interface1_id', ''),
                },
                {
                    'device-id':    conn_data.get('device2_id', ''),
                    'interface-id': conn_data.get('interface2_id', ''),
                },
            ],
            'cable-type':    conn_data.get('cable_type', ''),
            'length-meters': conn_data.get('length_meters', 1.0),
        }
        connections.append(new_conn)

    return network_yaml


# ---------------------------------------------------------------------------
# CLI（テスト用）
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    import json
    import sys
    import yaml

    if len(sys.argv) < 2:
        print('usage: yaml_converter.py <input.yaml>', file=sys.stderr)
        sys.exit(1)

    with open(sys.argv[1], encoding='utf-8') as f:
        data = yaml.safe_load(f)

    elements = yaml_to_elements(data)
    print(json.dumps(elements, ensure_ascii=False, indent=2))
