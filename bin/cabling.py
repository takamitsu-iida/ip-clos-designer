#!/usr/bin/env python3
"""ケーブリングリスト生成モジュール。

YANG YAML から物理接続情報を読み取り、現場配線作業用の CSV を生成する。

CSV 列:
  接続元ラック, 接続元機器, 接続元ポート, 接続先ラック, 接続先機器, 接続先ポート, ケーブル種別
"""

from __future__ import annotations

import csv
import io
import re


def _natural_sort_key(s: str) -> list:
    """ポート名などを数値込みで自然順ソートするキー。

    例: Ethernet1/2 < Ethernet1/10 < Ethernet2/1
    """
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s)]


def generate_cabling_csv(network_yaml: dict) -> str:
    """YANG YAML から配線リストを CSV 文字列として返す。

    Args:
        network_yaml: YANG モデル形式の dict
                      (キー: 'iida-network-model:network-model')

    Returns:
        UTF-8 CSV 文字列（BOM 付き: Excel で直接開けるよう）

    Raises:
        ValueError: 必要なデータが見つからない場合
    """
    model    = network_yaml.get('iida-network-model:network-model', {})
    physical = model.get('physical-layer', {})
    devices  = physical.get('device', [])
    conns    = physical.get('physical-connection', [])

    if not devices:
        raise ValueError('デバイスが見つかりません (physical-layer/device が空です)')

    # ロケーション辞書 {device-id: location}
    location_map: dict[str, str] = {
        d['device-id']: d.get('location', '') for d in devices
    }

    rows: list[tuple] = []

    for conn in conns:
        cable_type = conn.get('cable-type', '')
        endpoints  = conn.get('endpoint', [])

        if len(endpoints) >= 2:
            ep0, ep1 = endpoints[0], endpoints[1]
            dev0_id, ifc0 = ep0['device-id'], ep0['interface-id']
            dev1_id, ifc1 = ep1['device-id'], ep1['interface-id']
        else:
            # 旧フォーマット
            dev0_id = conn.get('device1-id', '')
            ifc0    = conn.get('interface1-id', '')
            dev1_id = conn.get('device2-id', '')
            ifc1    = conn.get('interface2-id', '')

        if not dev0_id or not dev1_id:
            continue

        rows.append((
            location_map.get(dev0_id, ''),
            dev0_id,
            ifc0,
            location_map.get(dev1_id, ''),
            dev1_id,
            ifc1,
            cable_type,
        ))

    # ソート: 接続元ラック → 接続元機器 → 接続元ポート（自然順）
    rows.sort(key=lambda r: (
        _natural_sort_key(r[0]),  # 接続元ラック
        _natural_sort_key(r[1]),  # 接続元機器
        _natural_sort_key(r[2]),  # 接続元ポート
    ))

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        '接続元ラック', '接続元機器', '接続元ポート',
        '接続先ラック', '接続先機器', '接続先ポート',
        'ケーブル種別',
    ])
    writer.writerows(rows)

    # BOM 付き UTF-8: Excel で文字化けせずに開ける
    return '\ufeff' + buf.getvalue()


# ---------------------------------------------------------------------------
# CLI エントリポイント
# ---------------------------------------------------------------------------

def _main() -> None:
    import argparse
    import sys
    from pathlib import Path

    import yaml

    parser = argparse.ArgumentParser(
        description='YANG YAML からケーブリングリスト (CSV) を生成する',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''\
使用例:
  python bin/cabling.py clos-topology.yaml
  python bin/cabling.py clos-topology.yaml -o cabling.csv
''',
    )
    parser.add_argument('yaml_file', nargs='?', help='YANG YAML ファイルのパス')
    parser.add_argument('-o', '--output', default=None,
                        help='出力 CSV ファイル名 (デフォルト: cabling-list.csv)')
    args = parser.parse_args()

    if args.yaml_file is None:
        parser.print_help()
        sys.exit(0)

    yaml_path = Path(args.yaml_file)
    if not yaml_path.exists():
        print(f'エラー: ファイルが見つかりません: {yaml_path}', file=sys.stderr)
        sys.exit(1)

    try:
        network_yaml = yaml.safe_load(yaml_path.read_text(encoding='utf-8'))
    except Exception as e:
        print(f'エラー: YAML 読込失敗: {e}', file=sys.stderr)
        sys.exit(1)

    try:
        csv_text = generate_cabling_csv(network_yaml)
    except Exception as e:
        print(f'エラー: 生成失敗: {e}', file=sys.stderr)
        sys.exit(1)

    out_path = Path(args.output) if args.output else Path('cabling-list.csv')
    out_path.write_text(csv_text, encoding='utf-8-sig')
    n_rows = csv_text.count('\n') - 1  # ヘッダーを除く行数
    print(f'出力: {out_path}  ({n_rows} 接続)')


if __name__ == '__main__':
    _main()
