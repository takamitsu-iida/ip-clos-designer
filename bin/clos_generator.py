#!/usr/bin/env python3
"""IP CLOS トポロジ生成モジュール。

CLOSパラメータから elements JSON (view3d/view2d 共通形式) と
YANG モデル形式 YAML を生成する。
"""

from __future__ import annotations

import dataclasses
import ipaddress
from dataclasses import dataclass

import yaml


# ---------------------------------------------------------------------------
# パラメータ定義
# ---------------------------------------------------------------------------

@dataclass
class ClosParams:
    # トポロジ構成
    tiers: int = 2              # 2 or 3
    n_super_spine: int = 2      # 3-tier のみ有効
    n_pods: int = 2             # Pod 数（2-tier では 1 固定）
    n_spine: int = 2            # Spine/Pod
    n_leaf: int = 4             # Leaf/Pod
    n_server: int = 0           # Server/Leaf（0 = Server なし）

    # IP アドレッシング
    loopback_prefix: str = '10.0.0.0/24'
    p2p_prefix: str = '10.1.0.0/16'
    bgp_unnumbered: bool = False  # True = RFC 5549 BGP Unnumbered（P2P IP 不要）

    # BGP AS 番号
    ss_asn: int = 65000
    spine_asn_base: int = 65100
    leaf_asn_base: int = 65200

    # デバイステンプレート（FRR/Linux 固定）
    vendor: str = 'Linux'
    model_t1: str = 'Generic Switch'
    model_t2: str = 'Generic Switch'
    model_t3: str = 'Generic Switch'
    model_t4: str = 'Generic Server'
    os_version: str = 'FRR 9.1'
    port_speed_gbps: int = 100


# ---------------------------------------------------------------------------
# スケール制限
# ---------------------------------------------------------------------------

MAX_NODES: int = 500   # 最大ノード数（超えるとブラウザ WebGL 描画が重くなる）
MAX_EDGES: int = 2000  # 最大リンク数


def estimate_scale(params: ClosParams) -> tuple[int, int]:
    """生成されるノード数・エッジ数を推定する軽量チェック。

    generate() を呼ぶ前のスケール検証に使用する。
    Returns:
        (n_nodes, n_edges)
    """
    p = params
    n_pods = p.n_pods if p.tiers == 3 else 1
    ss     = p.n_super_spine if p.tiers == 3 else 0
    n_nodes = (ss
               + n_pods * p.n_spine
               + n_pods * p.n_leaf
               + n_pods * p.n_leaf * p.n_server)
    n_edges = (ss * n_pods * p.n_spine            # SS ↔ Spine (3-tier のみ)
               + n_pods * p.n_spine * p.n_leaf    # Spine ↔ Leaf
               + n_pods * p.n_leaf * p.n_server)  # Leaf ↔ Server
    return n_nodes, n_edges


# ---------------------------------------------------------------------------
# 3D 座標計算
# ---------------------------------------------------------------------------

_TIER_Y: dict[int, float] = {1: 600.0, 2: 300.0, 3: 0.0, 4: -300.0}


def _set_positions(nodes: list[dict]) -> None:
    """各ノードの fx/fy/fz を in-place で設定する。"""
    groups: dict[tuple, list] = {}
    for n in nodes:
        k = (n['_tier'], n['_pod'])
        groups.setdefault(k, []).append(n)

    pod_names = sorted(
        {pod for (_, pod) in groups if pod},
        key=lambda s: int(s[3:]) if s[3:].isdigit() else 0,
    )
    npods = len(pod_names)
    pod_z = {p: (i - (npods - 1) / 2) * 300.0 for i, p in enumerate(pod_names)}

    for (tier, pod), members in groups.items():
        y = _TIER_Y.get(tier, 0.0)
        z = pod_z.get(pod, 0.0)
        n_members = len(members)
        for i, node in enumerate(members):
            node['fx'] = (i - (n_members - 1) / 2) * 200.0
            node['fy'] = y
            node['fz'] = z


# ---------------------------------------------------------------------------
# 生成メイン
# ---------------------------------------------------------------------------

def generate(params: ClosParams) -> tuple[dict, str]:
    """CLOSトポロジを生成する。

    Returns:
        (elements_dict, yaml_str)
        elements_dict : {'nodes': [...], 'edges': [...]}
        yaml_str      : YANG モデル形式 YAML 文字列
    """
    p = params

    # スケール上限チェック
    n_nodes, n_edges = estimate_scale(p)
    if n_nodes > MAX_NODES:
        raise ValueError(
            f'ノード数が上限を超えています: '
            f'推定 {n_nodes} 台 (上限 {MAX_NODES} 台)。'
            'パラメータを小さくしてください。'
        )
    if n_edges > MAX_EDGES:
        raise ValueError(
            f'リンク数が上限を超えています: '
            f'推定 {n_edges} 本 (上限 {MAX_EDGES} 本)。'
            'パラメータを小さくしてください。'
        )

    # IP アドレスプール
    lo_hosts = iter(
        ipaddress.IPv4Network(p.loopback_prefix, strict=False).hosts()
    )
    p2p_subnets = iter(
        ipaddress.IPv4Network(p.p2p_prefix, strict=False).subnets(new_prefix=31)
    )

    spine_asn = p.spine_asn_base
    leaf_asn  = p.leaf_asn_base

    # ---- ノード生成ヘルパー ------------------------------------------------
    def _new_node(dev_id: str, tier: int, pod: str, asn: int, model: str) -> dict:
        try:
            lo = f'{next(lo_hosts)}/32'
        except StopIteration:
            lo = '0.0.0.0/32'
        return {
            'id':          dev_id,
            'label':       dev_id,
            'device_type': 'server' if tier == 4 else 'switch',
            'tier':        tier,
            'pod':         pod,
            'vendor':      p.vendor,
            'model':       model,
            'os_version':  p.os_version,
            'location':    '',
            'loopback':    lo,
            'asn':         asn,
            'fx': 0.0, 'fy': 0.0, 'fz': 0.0,
            # 作業用（elements 出力時に除外）
            '_tier': tier,
            '_pod':  pod,
            '_ifc':  1,
        }

    def _next_ifc(node: dict) -> str:
        idx = node['_ifc']
        node['_ifc'] += 1
        return f'Ethernet1/{idx}'

    # ---- ノード群を構築 ----------------------------------------------------
    all_nodes: list[dict] = []
    n_actual_pods = p.n_pods if p.tiers == 3 else 1

    # Super Spine（Tier 1）: 3-tier のみ
    ss_nodes: list[dict] = []
    if p.tiers == 3:
        for i in range(1, p.n_super_spine + 1):
            n = _new_node(f'SS-{i:02d}', 1, '', p.ss_asn, p.model_t1)
            ss_nodes.append(n)
            all_nodes.append(n)

    # Pod ごとに Spine / Leaf / Server を構築
    pod_spines:  list[list[dict]]       = []
    pod_leaves:  list[list[dict]]       = []
    pod_servers: list[list[list[dict]]] = []  # [pod][leaf][server]

    for pod_idx in range(n_actual_pods):
        pod = f'pod{pod_idx + 1}'
        pfx = f'POD{pod_idx + 1}-'

        spines: list[dict] = []
        for i in range(1, p.n_spine + 1):
            n = _new_node(f'SP-{pfx}{i:02d}', 2, pod, spine_asn, p.model_t2)
            spine_asn += 1
            spines.append(n)
            all_nodes.append(n)
        pod_spines.append(spines)

        leaves: list[dict] = []
        for i in range(1, p.n_leaf + 1):
            n = _new_node(f'LF-{pfx}{i:02d}', 3, pod, leaf_asn, p.model_t3)
            leaf_asn += 1
            leaves.append(n)
            all_nodes.append(n)
        pod_leaves.append(leaves)

        leaf_srvs: list[list[dict]] = []
        for li, _ in enumerate(leaves):
            srvs: list[dict] = []
            for si in range(1, p.n_server + 1):
                n = _new_node(
                    f'SRV-{pfx}LF{li+1:02d}-{si:02d}', 4, pod, 0, p.model_t4
                )
                srvs.append(n)
                all_nodes.append(n)
            leaf_srvs.append(srvs)
        pod_servers.append(leaf_srvs)

    # ---- ロケーション（ラック配置）を設定 ----------------------------------
    for n in ss_nodes:
        n['location'] = 'DC-Core'

    for pod_idx, spines in enumerate(pod_spines):
        loc = f'DC-Pod{pod_idx + 1}-SpineRow' if p.tiers == 3 else 'DC-Core'
        for n in spines:
            n['location'] = loc

    for pod_idx, leaves in enumerate(pod_leaves):
        for leaf_idx, n in enumerate(leaves):
            if p.tiers == 3:
                n['location'] = f'DC-Pod{pod_idx + 1}-Rack{leaf_idx + 1:02d}'
            else:
                n['location'] = f'DC-Rack{leaf_idx + 1:02d}'

    for pod_idx, leaf_srvs in enumerate(pod_servers):
        for leaf_idx, srvs in enumerate(leaf_srvs):
            for n in srvs:
                if p.tiers == 3:
                    n['location'] = f'DC-Pod{pod_idx + 1}-Rack{leaf_idx + 1:02d}'
                else:
                    n['location'] = f'DC-Rack{leaf_idx + 1:02d}'

    # ---- リンク生成 --------------------------------------------------------
    links: list[dict] = []

    def _add_link(a: dict, b: dict) -> None:
        if p.bgp_unnumbered:
            p2p_src = ''
            p2p_dst = ''
        else:
            subnet  = next(p2p_subnets)
            p2p_src = f'{subnet.network_address}/31'
            p2p_dst = f'{subnet.broadcast_address}/31'
        links.append({
            'src':     a['id'],
            'dst':     b['id'],
            'src_ifc': _next_ifc(a),
            'dst_ifc': _next_ifc(b),
            'p2p_src': p2p_src,
            'p2p_dst': p2p_dst,
        })

    # SS ↔ Spine（3-tier のみ）
    if p.tiers == 3:
        for spines in pod_spines:
            for ss in ss_nodes:
                for sp in spines:
                    _add_link(ss, sp)

    # Spine ↔ Leaf
    for spines, leaves in zip(pod_spines, pod_leaves):
        for sp in spines:
            for lf in leaves:
                _add_link(sp, lf)

    # Leaf ↔ Server
    for pi in range(n_actual_pods):
        for li, lf in enumerate(pod_leaves[pi]):
            for srv in pod_servers[pi][li]:
                _add_link(lf, srv)

    # ---- 3D 座標を設定 -----------------------------------------------------
    _set_positions(all_nodes)

    # ---- elements 形式に変換 -----------------------------------------------
    nodes_out = [
        {'data': {k: v for k, v in n.items() if not k.startswith('_')}}
        for n in all_nodes
    ]
    edges_out = [
        {'data': {
            'id':            f"{l['src']}__{l['dst']}",
            'source':        l['src'],
            'target':        l['dst'],
            'connection_id': f"{l['src']}__{l['dst']}",
            'cable_type':    f"{p.port_speed_gbps}G",
            'length_meters': 0,
            'interface1_id': l['src_ifc'],
            'interface2_id': l['dst_ifc'],
            'p2p_src':       l['p2p_src'],
            'p2p_dst':       l['p2p_dst'],
        }}
        for l in links
    ]

    elements = {'nodes': nodes_out, 'edges': edges_out}
    yaml_str = _build_yaml(p, all_nodes, links)

    return elements, yaml_str


# ---------------------------------------------------------------------------
# YAML 生成（YANG モデル形式）
# ---------------------------------------------------------------------------

def _build_yaml(p: ClosParams, nodes: list[dict], links: list[dict]) -> str:
    """YANG モデル形式の YAML 文字列を生成する。"""
    # ノードごとのインターフェースリスト
    ifc_map: dict[str, list[dict]] = {n['id']: [] for n in nodes}

    # Loopback0
    for n in nodes:
        ifc_map[n['id']].append({
            'interface-id':    'Loopback0',
            'description':     f'Loopback - {n["loopback"]}',
            'port-type':       'other',
            'port-speed-gbps': 0,
            'ip-address':      n['loopback'],
        })

    # Ethernet（P2P リンク）
    for l in links:
        src_entry: dict = {
            'interface-id':    l['src_ifc'],
            'description':     f'to {l["dst"]}' + (f' - {l["p2p_src"]}' if l['p2p_src'] else ''),
            'port-type':       'ethernet',
            'port-speed-gbps': p.port_speed_gbps,
        }
        if l['p2p_src']:
            src_entry['ip-address'] = l['p2p_src']
        ifc_map[l['src']].append(src_entry)

        dst_entry: dict = {
            'interface-id':    l['dst_ifc'],
            'description':     f'to {l["src"]}' + (f' - {l["p2p_dst"]}' if l['p2p_dst'] else ''),
            'port-type':       'ethernet',
            'port-speed-gbps': p.port_speed_gbps,
        }
        if l['p2p_dst']:
            dst_entry['ip-address'] = l['p2p_dst']
        ifc_map[l['dst']].append(dst_entry)

    devices = [
        {
            'device-id':   n['id'],
            'device-name': n['id'],
            'device-type': n['device_type'],
            'vendor':      n['vendor'],
            'model':       n['model'],
            'os-version':  n['os_version'],
            'location':    n['location'],
            'asn':         n['asn'],
            'loopback':    n['loopback'],
            'interface':   ifc_map[n['id']],
        }
        for n in nodes
    ]

    connections = [
        {
            'connection-id': f"{l['src']}__{l['dst']}",
            'cable-type':    f"{p.port_speed_gbps}G",
            'endpoint': [
                {'device-id': l['src'], 'interface-id': l['src_ifc']},
                {'device-id': l['dst'], 'interface-id': l['dst_ifc']},
            ],
        }
        for l in links
    ]

    model = {
        'iida-network-model:network-model': {
            'physical-layer': {
                'device':              devices,
                'physical-connection': connections,
            }
        }
    }

    return yaml.dump(
        model, allow_unicode=True, sort_keys=False, default_flow_style=False
    )
