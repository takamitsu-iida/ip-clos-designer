#!/usr/bin/env python3
"""CML (Cisco Modeling Labs) ラボ定義 YAML 生成モジュール。

YANG YAML から CML 2.x ラボ定義 YAML (VIRL2 フォーマット) を生成する。

CML frr ノードの仕様:
  - configuration フィールドに frr.conf の内容をそのまま渡す
  - 物理インターフェースは slot 0 = eth0, slot 1 = eth1, ... として OS に見える
  - ループバックは CML インターフェースリストに含めず frr.conf の "interface lo" で設定する
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader

_TEMPLATES_DIR = Path(__file__).parent.parent / 'templates' / 'frr'


# ---------------------------------------------------------------------------
# パラメータ定義
# ---------------------------------------------------------------------------

@dataclass
class CmlParams:
    node_definition: str = 'frr'   # CML ノード定義名
    canvas_width:    int = 1600    # キャンバス幅 (px)
    canvas_height:   int = 900     # キャンバス高さ (px)


# ---------------------------------------------------------------------------
# 内部ヘルパー
# ---------------------------------------------------------------------------

def _detect_tier(device: dict) -> int:
    """デバイスの Tier を 1–4 で返す。

    ホスト名プレフィックスで判定:
      SS-* / SS_* → 1  (Super Spine)
      SP-* / SP_* → 2  (Spine)
      LF-* / LF_* → 3  (Leaf)
      device-type が server/host → 4
      それ以外 → 3 (Leaf 相当)
    """
    dev_id   = device.get('device-id', '')
    dev_type = device.get('device-type', '')
    if dev_type in ('server', 'host'):
        return 4
    if re.match(r'^SS[-_]', dev_id, re.IGNORECASE):
        return 1
    if re.match(r'^SP[-_]', dev_id, re.IGNORECASE):
        return 2
    if re.match(r'^LF[-_]', dev_id, re.IGNORECASE):
        return 3
    return 3


def _build_ifc_map(device: dict) -> dict[str, str]:
    """YANG interface-id → CML インターフェース名のマッピングを返す。

    Loopback 系 → 'lo'  (CML インターフェースリストには含めない)
    Ethernet 系 → 'eth0', 'eth1', ... (YANG 定義順)
    """
    mapping: dict[str, str] = {}
    eth_index = 0
    for ifc in device.get('interface', []):
        ifc_id = ifc.get('interface-id', '')
        if re.match(r'^[Ll]oopback', ifc_id) or ifc_id.lower() == 'lo':
            mapping[ifc_id] = 'lo'
        else:
            mapping[ifc_id] = f'eth{eth_index}'
            eth_index += 1
    return mapping


def _render_frr_config(
    device: dict,
    ifc_map: dict[str, str],
    valid_peers: list[dict],
    is_unnumbered: bool,
) -> str:
    """デバイス 1 台分の frr.conf を CML インターフェース名 (eth0/eth1/lo) で生成する。"""
    dev_id      = device.get('device-id', '')
    asn         = device.get('asn', 0)
    loopback    = device.get('loopback', '0.0.0.0/32')
    loopback_ip = loopback.split('/')[0]

    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        keep_trailing_newline=True,
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template_name = 'frr-unnumbered.conf.j2' if is_unnumbered else 'frr.conf.j2'
    template = env.get_template(template_name)

    # interface 名を CML 名 (eth0, eth1, ...) に変換
    cml_peers = [
        {**p, 'interface': ifc_map.get(p['interface'], p['interface'])}
        for p in valid_peers
    ]

    return template.render(
        hostname=dev_id,
        asn=asn,
        loopback=loopback,
        loopback_ip=loopback_ip,
        peers=cml_peers,
    )


# ---------------------------------------------------------------------------
# メイン生成関数
# ---------------------------------------------------------------------------

def generate_cml_yaml(
    network_yaml: dict,
    params: CmlParams | None = None,
) -> str:
    """YANG YAML から CML ラボ定義 YAML 文字列を返す。

    Args:
        network_yaml: YANG モデル形式の dict
                      (キー: 'iida-network-model:network-model')
        params:       CML 生成パラメータ（省略時はデフォルト値）

    Returns:
        CML ラボ定義 YAML 文字列

    Raises:
        ValueError: デバイスが見つからない場合
    """
    if params is None:
        params = CmlParams()

    model    = network_yaml.get('iida-network-model:network-model', {})
    physical = model.get('physical-layer', {})
    devices  = physical.get('device', [])
    conns    = physical.get('physical-connection', [])

    if not devices:
        raise ValueError('デバイスが見つかりません (physical-layer/device が空です)')

    # ---- BGP Unnumbered 自動検出 -------------------------------------------
    def _is_unnumbered() -> bool:
        for dev in devices:
            for ifc in dev.get('interface', []):
                if ifc.get('port-type') == 'ethernet' and ifc.get('ip-address'):
                    return False
        return bool(conns)

    is_unnum = _is_unnumbered()

    # ---- 各種辞書の準備 -------------------------------------------------------
    device_map: dict[str, dict] = {d['device-id']: d for d in devices}

    # {device-id: {orig-ifc-id: cml-ifc-name (eth0/lo/...)}}
    ifc_maps: dict[str, dict[str, str]] = {
        d['device-id']: _build_ifc_map(d) for d in devices
    }

    # {device-id: {ifc-id: ip-address}}
    ifc_ip_map: dict[str, dict[str, str]] = {
        dev['device-id']: {
            ifc['interface-id']: ifc.get('ip-address', '')
            for ifc in dev.get('interface', [])
        }
        for dev in devices
    }

    # ---- ピア情報構築 ---------------------------------------------------------
    peers: dict[str, list[dict]] = {d['device-id']: [] for d in devices}

    for conn in conns:
        endpoints = conn.get('endpoint', [])
        if len(endpoints) >= 2:
            ep0, ep1 = endpoints[0], endpoints[1]
            dev0_id, ifc0 = ep0['device-id'], ep0['interface-id']
            dev1_id, ifc1 = ep1['device-id'], ep1['interface-id']
        else:
            dev0_id = conn.get('device1-id', '')
            dev1_id = conn.get('device2-id', '')
            ifc0    = conn.get('interface1-id', '')
            ifc1    = conn.get('interface2-id', '')

        if not dev0_id or not dev1_id:
            continue

        local_ip_0  = ifc_ip_map.get(dev0_id, {}).get(ifc0, '')
        local_ip_1  = ifc_ip_map.get(dev1_id, {}).get(ifc1, '')
        remote_ip_0 = local_ip_1.split('/')[0] if local_ip_1 else ''
        remote_ip_1 = local_ip_0.split('/')[0] if local_ip_0 else ''

        if dev0_id in peers and (is_unnum or remote_ip_0):
            peers[dev0_id].append({
                'interface':       ifc0,
                'local_ip':        local_ip_0,
                'remote_ip':       remote_ip_0,
                'remote_asn':      device_map.get(dev1_id, {}).get('asn', 0),
                'remote_hostname': dev1_id,
            })
        if dev1_id in peers and (is_unnum or remote_ip_1):
            peers[dev1_id].append({
                'interface':       ifc1,
                'local_ip':        local_ip_1,
                'remote_ip':       remote_ip_1,
                'remote_asn':      device_map.get(dev0_id, {}).get('asn', 0),
                'remote_hostname': dev0_id,
            })

    # ---- Tier 別グループ化（座標計算用）---------------------------------------
    tier_groups: dict[int, list[dict]] = defaultdict(list)
    for dev in devices:
        tier_groups[_detect_tier(dev)].append(dev)

    tier_y: dict[int, int] = {
        1: int(params.canvas_height * 0.10),
        2: int(params.canvas_height * 0.35),
        3: int(params.canvas_height * 0.65),
        4: int(params.canvas_height * 0.90),
    }

    # ---- CML ノード・インターフェースを構築 ------------------------------------
    # device-id → CML node-id (n0/n1/...)
    node_id_map:  dict[str, str]            = {}
    # device-id → {orig-ifc-id → CML iface-id (i0/i1/...)}
    iface_id_map: dict[str, dict[str, str]] = {}
    cml_nodes:    list[dict]                = []
    node_index = 0

    for tier in sorted(tier_groups):
        tier_devs = tier_groups[tier]
        n_in_tier = len(tier_devs)
        y_val     = tier_y.get(tier, int(params.canvas_height * 0.5))

        for pos, dev in enumerate(tier_devs):
            dev_id = dev['device-id']
            n_id   = f'n{node_index}'
            node_id_map[dev_id] = n_id
            node_index += 1

            # x 座標: Tier 内で横均等配置
            x_val = int(params.canvas_width * (pos + 1) / (n_in_tier + 1))

            # CML インターフェースリストを構築
            # frr ノードではループバックを CML インターフェースには含めない
            ifc_map = ifc_maps[dev_id]
            iface_id_map[dev_id] = {}
            cml_ifaces: list[dict] = []
            iface_index = 0

            for orig_ifc_id, cml_ifc_name in ifc_map.items():
                if cml_ifc_name == 'lo':
                    # ループバック: frr.conf にのみ現れる (CML iface には不要)
                    continue
                if_id = f'i{iface_index}'
                iface_id_map[dev_id][orig_ifc_id] = if_id
                iface_index += 1

                # eth0 → slot 0, eth1 → slot 1, ...
                slot_num = int(cml_ifc_name[3:])
                cml_ifaces.append({
                    'id':    if_id,
                    'label': cml_ifc_name,
                    'slot':  slot_num,
                    'type':  'physical',
                })

            # FRR 設定生成（スイッチ/ルーター系のみ）
            asn = dev.get('asn', 0)
            if asn and dev.get('device-type') not in ('server', 'host'):
                if is_unnum:
                    valid_peers = [p for p in peers[dev_id] if p['interface']]
                else:
                    valid_peers = [p for p in peers[dev_id]
                                   if p['remote_asn'] and p['remote_ip']]
                config = _render_frr_config(dev, ifc_map, valid_peers, is_unnum)
            else:
                config = ''

            cml_nodes.append({
                'id':              n_id,
                'label':           dev_id,
                'node_definition': params.node_definition,
                'x':               x_val,
                'y':               y_val,
                'configuration':   config,
                'interfaces':      cml_ifaces,
            })

    # ---- CML リンクを構築 ---------------------------------------------------
    cml_links:  list[dict] = []
    link_index = 0

    for conn in conns:
        endpoints = conn.get('endpoint', [])
        if len(endpoints) >= 2:
            ep0, ep1   = endpoints[0], endpoints[1]
            dev0_id, orig_ifc0 = ep0['device-id'], ep0['interface-id']
            dev1_id, orig_ifc1 = ep1['device-id'], ep1['interface-id']
        else:
            dev0_id   = conn.get('device1-id', '')
            orig_ifc0 = conn.get('interface1-id', '')
            dev1_id   = conn.get('device2-id', '')
            orig_ifc1 = conn.get('interface2-id', '')

        if not dev0_id or not dev1_id:
            continue

        n1 = node_id_map.get(dev0_id)
        n2 = node_id_map.get(dev1_id)
        i1 = iface_id_map.get(dev0_id, {}).get(orig_ifc0)
        i2 = iface_id_map.get(dev1_id, {}).get(orig_ifc1)

        if not all([n1, n2, i1, i2]):
            continue

        cml_links.append({
            'id': f'l{link_index}',
            'n1': n1,
            'i1': i1,
            'n2': n2,
            'i2': i2,
        })
        link_index += 1

    # ---- ラボ定義を組み立てて YAML 文字列で返す --------------------------------
    lab_def = {
        'lab': {
            'title':       'IP-CLOS-Lab',
            'description': 'ip-clos-designer で生成した IP CLOS トポロジ',
            'version':     '0.1.0',
            'notes':       '',
        },
        'nodes': cml_nodes,
        'links': cml_links,
    }

    return yaml.dump(
        lab_def,
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    )


# ---------------------------------------------------------------------------
# CLI エントリポイント
# ---------------------------------------------------------------------------

def _main() -> None:
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description='YANG YAML から CML ラボ定義 YAML を生成する',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''\
使用例:
  python bin/cml_generator.py clos-topology.yaml
  python bin/cml_generator.py clos-topology.yaml -o my-lab.yaml
  python bin/cml_generator.py clos-topology.yaml --node-def frr
''',
    )
    parser.add_argument('yaml_file', nargs='?', help='YANG YAML ファイルのパス')
    parser.add_argument('-o', '--output', default=None,
                        help='出力ファイル名（省略時: <入力名>.cml.yaml）')
    parser.add_argument('--node-def', default='frr',
                        help='CML ノード定義名（デフォルト: frr）')
    parser.add_argument('--width',  type=int, default=1600, help='キャンバス幅 px')
    parser.add_argument('--height', type=int, default=900,  help='キャンバス高さ px')
    args = parser.parse_args()

    if args.yaml_file is None:
        parser.print_help()
        sys.exit(0)

    yaml_path = Path(args.yaml_file)
    if not yaml_path.exists():
        print(f'エラー: ファイルが見つかりません: {yaml_path}', file=sys.stderr)
        sys.exit(1)

    with yaml_path.open(encoding='utf-8') as f:
        network_yaml = yaml.safe_load(f)

    params = CmlParams(
        node_definition=args.node_def,
        canvas_width=args.width,
        canvas_height=args.height,
    )

    try:
        cml_yaml = generate_cml_yaml(network_yaml, params)
    except ValueError as e:
        print(f'エラー: {e}', file=sys.stderr)
        sys.exit(1)

    out_path = Path(args.output) if args.output else yaml_path.with_suffix('.cml.yaml')
    out_path.write_text(cml_yaml, encoding='utf-8')
    print(f'CML ラボ定義を生成しました: {out_path}')


if __name__ == '__main__':
    _main()
