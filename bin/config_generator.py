#!/usr/bin/env python3
"""FRR 設定ファイル生成モジュール。

YANG YAML から FRR (Free Range Routing) の frr.conf を生成し、
デバイス別ディレクトリ構造の ZIP バイト列を返す。
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

_TEMPLATES_DIR = Path(__file__).parent.parent / 'templates' / 'frr'


def generate_frr_zip(network_yaml: dict) -> bytes:
    """YANG YAML から各スイッチの frr.conf を生成し ZIP バイト列を返す。

    Args:
        network_yaml: YANG モデル形式の dict
                      (キー: 'iida-network-model:network-model')

    Returns:
        ZIP バイト列。各エントリは '<device-id>/frr.conf'

    Raises:
        ValueError: デバイスが見つからない場合
    """
    model    = network_yaml.get('iida-network-model:network-model', {})
    physical = model.get('physical-layer', {})
    devices  = physical.get('device', [])
    conns    = physical.get('physical-connection', [])

    if not devices:
        raise ValueError('デバイスが見つかりません (physical-layer/device が空です)')

    # BGP Unnumbered モードの自動検出
    # ethernet インターフェースに ip-address が一つもなければ Unnumbered と判定
    def _is_unnumbered() -> bool:
        for dev in devices:
            for ifc in dev.get('interface', []):
                if ifc.get('port-type') == 'ethernet' and ifc.get('ip-address'):
                    return False
        return bool(conns)  # 接続がなければデフォルト Numbered

    is_unnum = _is_unnumbered()

    # デバイス辞書 {device-id: device_dict}
    device_map: dict[str, dict] = {d['device-id']: d for d in devices}

    # インターフェース IP 辞書 {device-id: {ifc-id: ip-address}}
    ifc_ip_map: dict[str, dict[str, str]] = {
        dev['device-id']: {
            ifc['interface-id']: ifc.get('ip-address', '')
            for ifc in dev.get('interface', [])
        }
        for dev in devices
    }

    # ピア情報を構築 {device-id: [ {interface, local_ip, remote_ip, remote_asn, remote_hostname} ]}
    peers: dict[str, list[dict]] = {d['device-id']: [] for d in devices}

    for conn in conns:
        endpoints = conn.get('endpoint', [])
        if len(endpoints) >= 2:
            # 新フォーマット: endpoint[]
            ep0, ep1 = endpoints[0], endpoints[1]
            dev0_id, ifc0 = ep0['device-id'], ep0['interface-id']
            dev1_id, ifc1 = ep1['device-id'], ep1['interface-id']
        else:
            # 旧フォーマット: device1-id / device2-id
            dev0_id = conn.get('device1-id', '')
            dev1_id = conn.get('device2-id', '')
            ifc0    = conn.get('interface1-id', '')
            ifc1    = conn.get('interface2-id', '')

        if not dev0_id or not dev1_id:
            continue

        local_ip_0 = ifc_ip_map.get(dev0_id, {}).get(ifc0, '')
        local_ip_1 = ifc_ip_map.get(dev1_id, {}).get(ifc1, '')
        remote_ip_0 = local_ip_1.split('/')[0] if local_ip_1 else ''
        remote_ip_1 = local_ip_0.split('/')[0] if local_ip_0 else ''

        # Unnumbered: remote_ip なしでも追加（インターフェース名でピアリング）
        # Numbered:   remote_ip があるものだけ追加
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

    # Jinja2 環境（trim_blocks/lstrip_blocks で余分な空行を除去）
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES_DIR)),
        keep_trailing_newline=True,
        autoescape=False,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    template_name = 'frr-unnumbered.conf.j2' if is_unnum else 'frr.conf.j2'
    template = env.get_template(template_name)

    # ZIP 生成（スイッチのみ: device-type==server または asn==0 は除外）
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for dev in devices:
            dev_id = dev['device-id']
            asn    = dev.get('asn', 0)
            if dev.get('device-type') == 'server' or not asn:
                continue

            loopback    = dev.get('loopback', '0.0.0.0/32')
            loopback_ip = loopback.split('/')[0]

            # Numbered: remote_asn=0 は無効ピアとして除外
            # Unnumbered: interface が有効なピアのみ（remote_asn は使わない）
            if is_unnum:
                valid_peers = [p for p in peers[dev_id] if p['interface']]
            else:
                valid_peers = [p for p in peers[dev_id] if p['remote_asn'] and p['remote_ip']]

            config = template.render(
                hostname=dev_id,
                asn=asn,
                loopback=loopback,
                loopback_ip=loopback_ip,
                peers=valid_peers,
            )
            zf.writestr(f'{dev_id}/frr.conf', config)

    return buf.getvalue()


# ---------------------------------------------------------------------------
# CLI エントリポイント
# ---------------------------------------------------------------------------

def _main() -> None:
    import argparse
    import sys
    from pathlib import Path

    import yaml

    parser = argparse.ArgumentParser(
        description='YANG YAML から FRR (frr.conf) を生成する',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''\
使用例:
  # デフォルト: ./frr-configs/<device>/frr.conf を生成
  python bin/config_generator.py clos-topology.yaml

  # 出力ディレクトリを指定
  python bin/config_generator.py clos-topology.yaml -o /tmp/myconfigs

  # ZIP ファイルとして出力
  python bin/config_generator.py clos-topology.yaml --zip

  # ZIP ファイル名を指定
  python bin/config_generator.py clos-topology.yaml --zip -o frr.zip
''',
    )
    parser.add_argument('yaml_file', nargs='?', help='YANG YAML ファイルのパス')
    parser.add_argument(
        '-o', '--output',
        default=None,
        help='出力先ディレクトリ (デフォルト: ./frr-configs) または ZIP ファイル名',
    )
    parser.add_argument(
        '--zip',
        action='store_true',
        help='ディレクトリ展開の代わりに ZIP ファイルとして出力する',
    )
    args = parser.parse_args()

    if args.yaml_file is None:
        parser.print_help()
        sys.exit(0)

    # YAML 読込
    yaml_path = Path(args.yaml_file)
    if not yaml_path.exists():
        print(f'エラー: ファイルが見つかりません: {yaml_path}', file=sys.stderr)
        sys.exit(1)

    try:
        network_yaml = yaml.safe_load(yaml_path.read_text(encoding='utf-8'))
    except Exception as e:
        print(f'エラー: YAML 読込失敗: {e}', file=sys.stderr)
        sys.exit(1)

    if not isinstance(network_yaml, dict):
        print('エラー: YAML のルートがマッピングではありません', file=sys.stderr)
        sys.exit(1)

    # Config 生成
    try:
        zip_bytes = generate_frr_zip(network_yaml)
    except Exception as e:
        print(f'エラー: 生成失敗: {e}', file=sys.stderr)
        sys.exit(1)

    if args.zip:
        # ZIP ファイルとして保存
        out_path = Path(args.output) if args.output else Path('frr-configs.zip')
        out_path.write_bytes(zip_bytes)
        print(f'ZIP 出力: {out_path}')
    else:
        # ディレクトリに展開
        import zipfile
        out_dir = Path(args.output) if args.output else Path('frr-configs')
        out_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            for name in zf.namelist():
                dest = out_dir / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(zf.read(name))
                print(f'  生成: {dest}')
        print(f'完了: {out_dir} に {len(zf.namelist())} ファイルを生成しました')


if __name__ == '__main__':
    _main()
