#!/usr/bin/env python3
"""YAMLで定義したネットワーク構成をGraphviz DOT形式に変換するスクリプト。

使い方:
    # レイヤ1のみ（デフォルト）
    python yaml2dot.py <input.yaml> [-o output.dot]

    # レイヤ2情報を追加
    python yaml2dot.py <input.yaml> --l2

    # レイヤ3情報を追加
    python yaml2dot.py <input.yaml> --l3

    # レイヤ2 + レイヤ3
    python yaml2dot.py <input.yaml> --l2 --l3

    # PNG 画像に変換
    dot -Tpng output.dot -o output.png
"""

import argparse
import re
import sys

import yaml


def safe_id(s: str) -> str:
    """DOTのノードIDに使えない文字をアンダースコアに置換する。"""
    return re.sub(r'[^A-Za-z0-9_]', '_', s)


def build_device_nodes(physical: dict) -> list[str]:
    """物理デバイスのノード定義を生成する。"""
    device_shape = {'router': 'diamond', 'switch': 'box', 'server': 'cylinder'}
    lines: list[str] = []
    for device in physical.get('device', []):
        dev_id = device['device-id']
        node_id = safe_id(dev_id)
        shape = device_shape.get(device.get('device-type', ''), 'box')
        label_lines = [
            device.get('device-name', dev_id),
            f"type: {device.get('device-type', '')}",
            f"model: {device.get('model', '')}",
            f"OS: {device.get('os-version', '')}",
        ]
        label = '\\n'.join(label_lines)
        lines.append(f'  {node_id} [label="{label}", shape={shape}];')
    return lines


def build_physical_edges(physical: dict) -> list[str]:
    """物理接続エッジを生成する。"""
    lines: list[str] = []
    for conn in physical.get('physical-connection', []):
        from_node = safe_id(conn['device1-id'])
        to_node = safe_id(conn['device2-id'])
        cable = conn.get('cable-type', '')
        length = conn.get('length-meters', '')
        edge_label = f"{cable} ({length}m)" if length else cable
        lines.append(f'  {from_node} -- {to_node} [label="{edge_label}"];')
    return lines


def build_l2_clusters(layer2: dict) -> list[str]:
    """VLAN クラスター（レイヤ2）を生成する。access ポートに所属するデバイスをまとめる。"""
    vlan_devices: dict[int, set] = {}
    for l2_cfg in layer2.get('layer2-interface-config', []):
        if l2_cfg.get('l2-mode') == 'access':
            vlan_id = l2_cfg['access-vlan']
            vlan_devices.setdefault(vlan_id, set()).add(l2_cfg['device-id'])

    vlan_info = {v['vlan-id']: v['name'] for v in layer2.get('vlan', [])}

    lines: list[str] = []
    for vlan_id, devices in sorted(vlan_devices.items()):
        vlan_name = vlan_info.get(vlan_id, '')
        lines.append(f'  subgraph cluster_vlan_{vlan_id} {{')
        lines.append(f'    label="VLAN {vlan_id}\\n{vlan_name}";')
        lines.append('    style=filled; fillcolor=lightyellow; color=blue;')
        for dev_id in sorted(devices):
            lines.append(f'    {safe_id(dev_id)};')
        lines.append('  }')
    return lines


def build_l3_nodes_and_edges(layer3: dict) -> tuple[list[str], list[str]]:
    """L3インターフェースノードとデバイスへの接続エッジを生成する。"""
    node_lines: list[str] = []
    edge_lines: list[str] = []
    for l3_cfg in layer3.get('layer3-interface-config', []):
        addresses = l3_cfg.get('addresses')
        if not addresses:
            continue
        dev_id = l3_cfg['device-id']
        iface_id = l3_cfg['interface-id']
        node_id = safe_id(f'{dev_id}_{iface_id}')
        addr_labels = [
            f"{a['ip-address']}/{a['prefix-length']}"
            for a in addresses
        ]
        label = '\\n'.join([iface_id] + addr_labels)
        node_lines.append(
            f'  {node_id} [label="{label}", shape=ellipse, style=filled, fillcolor=lightblue];'
        )
        edge_lines.append(
            f'  {safe_id(dev_id)} -- {node_id} [style=dotted];'
        )
    return node_lines, edge_lines


def generate_dot_from_yaml(yaml_data: dict, with_l2: bool = False, with_l3: bool = False) -> str:
    model = yaml_data['iida-network-model:network-model']
    physical = model['physical-layer']

    lines = ['graph network {', '  rankdir=LR;', '  node [fontname="Helvetica"];']

    # レイヤ2: VLAN クラスター（デバイスノードより前に出力する必要がある）
    if with_l2:
        layer2 = model.get('layer2-layer', {})
        lines += build_l2_clusters(layer2)

    # レイヤ1: デバイスノード
    lines += build_device_nodes(physical)

    # レイヤ3: L3 インターフェースノード
    if with_l3:
        layer3 = model.get('layer3-layer', {})
        l3_nodes, l3_edges = build_l3_nodes_and_edges(layer3)
        lines += l3_nodes

    # レイヤ1: 物理接続エッジ
    lines += build_physical_edges(physical)

    # レイヤ3: L3 インターフェース接続エッジ
    if with_l3:
        lines += l3_edges

    lines.append('}')
    return '\n'.join(lines) + '\n'


def main() -> None:
    parser = argparse.ArgumentParser(
        description='ネットワーク構成YAMLをGraphviz DOT形式に変換する'
    )
    parser.add_argument('input', help='入力YAMLファイル')
    parser.add_argument('-o', '--output', help='出力DOTファイル（省略時は標準出力）')
    parser.add_argument('--l2', action='store_true', help='レイヤ2情報（VLANクラスター）を含める')
    parser.add_argument('--l3', action='store_true', help='レイヤ3情報（IPアドレス）を含める')
    args = parser.parse_args()

    with open(args.input, 'r', encoding='utf-8') as f:
        network_yaml = yaml.safe_load(f)

    dot_code = generate_dot_from_yaml(network_yaml, with_l2=args.l2, with_l3=args.l3)

    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(dot_code)
        print(f'DOTファイルを書き出しました: {args.output}', file=sys.stderr)
        print(f'PNG変換例: dot -Tpng {args.output} -o output.png', file=sys.stderr)
    else:
        print(dot_code)


if __name__ == '__main__':
    main()
