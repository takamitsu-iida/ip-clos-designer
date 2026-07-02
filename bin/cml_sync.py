#!/usr/bin/env python3
"""CML (Cisco Modeling Labs) REST API クライアント。

CML サーバーへの認証・ラボ Push を行う。

対応 CML バージョン: 2.x (API v0)
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

import requests
import urllib3


# ---------------------------------------------------------------------------
# データクラス
# ---------------------------------------------------------------------------

@dataclass
class CmlConnection:
    url:         str          # 例: https://cml-server.example.com
    username:    str
    password:    str          # ← ログ・レスポンスに絶対出力しない
    verify_ssl:  bool = True  # 自己署名証明書の場合 False
    timeout_sec: int  = 30


@dataclass
class CmlLabResult:
    lab_id:    str
    lab_url:   str
    lab_state: str = ''   # 'STOPPED' | 'STARTED' | 'BOOTED' | ... (auto_start 時に設定)


# ---------------------------------------------------------------------------
# 内部ヘルパー
# ---------------------------------------------------------------------------

def _base(url: str) -> str:
    """末尾スラッシュを除去したベース URL を返す。"""
    return url.rstrip('/')


def _headers(token: str) -> dict[str, str]:
    return {'Authorization': f'Bearer {token}'}


def _authenticate(conn: CmlConnection) -> str:
    """CML に認証して JWT トークン文字列を返す。

    Raises:
        requests.HTTPError: 認証 HTTP エラー (401 等)
        ValueError: トークンが取得できなかった場合
    """
    if not conn.verify_ssl:
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

    resp = requests.post(
        f'{_base(conn.url)}/api/v0/authenticate',
        json={'username': conn.username, 'password': conn.password},
        verify=conn.verify_ssl,
        timeout=conn.timeout_sec,
    )
    resp.raise_for_status()

    # CML バージョンによって応答形式が異なる
    #   2.5 以前: JSON 文字列 "eyJhbGci..."
    #   2.6+    : {"token": "eyJhbGci..."}
    content_type = resp.headers.get('content-type', '')
    if 'application/json' in content_type:
        body = resp.json()
        token = body.get('token', body) if isinstance(body, dict) else body
    else:
        token = resp.text.strip().strip('"')

    if not isinstance(token, str) or not token:
        raise ValueError('認証トークンが取得できませんでした')
    return token


def _list_labs(base: str, token: str, conn: CmlConnection) -> list[dict]:
    """ラボ一覧（詳細オブジェクト）を返す。

    CML は lab_id リストを返す場合とオブジェクトリストを返す場合がある。
    いずれの場合も dict のリストに正規化して返す。
    """
    resp = requests.get(
        f'{base}/api/v0/labs',
        headers=_headers(token),
        verify=conn.verify_ssl,
        timeout=conn.timeout_sec,
    )
    resp.raise_for_status()
    data = resp.json()

    if not isinstance(data, list):
        return []

    # ID 文字列リスト → 詳細を個別取得
    if data and isinstance(data[0], str):
        labs: list[dict] = []
        for lab_id in data:
            r = requests.get(
                f'{base}/api/v0/labs/{lab_id}',
                headers=_headers(token),
                verify=conn.verify_ssl,
                timeout=conn.timeout_sec,
            )
            r.raise_for_status()
            labs.append(r.json())
        return labs

    return data


def _stop_lab(base: str, token: str, lab_id: str, conn: CmlConnection) -> None:
    """ラボを停止する。すでに停止済みの場合はエラーを無視する。"""
    try:
        requests.put(
            f'{base}/api/v0/labs/{lab_id}/stop',
            headers=_headers(token),
            verify=conn.verify_ssl,
            timeout=conn.timeout_sec,
        )
    except Exception:
        pass  # 停止済み・状態遷移中などは無視


def _delete_lab(base: str, token: str, lab_id: str, conn: CmlConnection) -> None:
    """ラボを削除する。

    Raises:
        requests.HTTPError: 削除失敗時
    """
    resp = requests.delete(
        f'{base}/api/v0/labs/{lab_id}',
        headers=_headers(token),
        verify=conn.verify_ssl,
        timeout=conn.timeout_sec,
    )
    resp.raise_for_status()


def _import_lab(base: str, token: str, lab_yaml: str, conn: CmlConnection) -> dict:
    """CML ラボ定義 YAML をインポートして作成されたラボ情報 dict を返す。

    Raises:
        requests.HTTPError: インポート失敗時
        ValueError: レスポンスから lab_id が取得できない場合
    """
    resp = requests.post(
        f'{base}/api/v0/import',
        data=lab_yaml.encode('utf-8'),
        headers={**_headers(token), 'Content-Type': 'text/plain'},
        verify=conn.verify_ssl,
        timeout=conn.timeout_sec,
    )
    resp.raise_for_status()
    return resp.json()


# ---------------------------------------------------------------------------
# パブリック API
# ---------------------------------------------------------------------------

def push_lab(
    conn: CmlConnection,
    lab_yaml: str,
    lab_title:  str  = 'IP-CLOS-Lab',
    overwrite:  bool = True,
    auto_start: bool = False,
) -> CmlLabResult:
    """CML にラボを Push する。

    同名ラボが存在する場合は停止→削除してから再作成する。
    auto_start=True のときはインポート後にラボを起動する。

    Args:
        conn:        CML 接続情報
        lab_yaml:    CML ラボ定義 YAML 文字列
        lab_title:   ラボタイトル（同名ラボ検索用）
        overwrite:   True のとき同名ラボを削除して再作成する
        auto_start:  True のときインポート後にラボを起動する

    Returns:
        CmlLabResult (lab_id, lab_url, lab_state)

    Raises:
        requests.HTTPError: HTTP エラー時
        ValueError:         認証失敗・lab_id 取得失敗時
    """
    base  = _base(conn.url)
    token = _authenticate(conn)

    # 同名ラボがあれば停止→削除
    if overwrite:
        labs = _list_labs(base, token, conn)
        for lab in labs:
            title = lab.get('title') or lab.get('lab_title', '')
            if title == lab_title:
                existing_id = lab.get('id') or lab.get('lab_id', '')
                if existing_id:
                    _stop_lab(base, token, existing_id, conn)
                    _delete_lab(base, token, existing_id, conn)

    # ラボをインポート
    lab_info = _import_lab(base, token, lab_yaml, conn)
    lab_id = lab_info.get('id') or lab_info.get('lab_id', '')
    if not lab_id:
        raise ValueError(f'ラボ作成後の ID が取得できませんでした: {lab_info}')

    lab_state = 'STOPPED'
    if auto_start:
        resp = requests.put(
            f'{base}/api/v0/labs/{lab_id}/start',
            headers=_headers(token),
            verify=conn.verify_ssl,
            timeout=conn.timeout_sec,
        )
        resp.raise_for_status()
        # 起動後の状態を取得
        r = requests.get(
            f'{base}/api/v0/labs/{lab_id}',
            headers=_headers(token),
            verify=conn.verify_ssl,
            timeout=conn.timeout_sec,
        )
        r.raise_for_status()
        lab_state = r.json().get('state', 'STARTED')

    return CmlLabResult(
        lab_id=lab_id,
        lab_url=f'{base}/lab/{lab_id}',
        lab_state=lab_state,
    )


def start_lab(
    conn: CmlConnection,
    lab_id: str,
) -> str:
    """既存のラボを起動して最終状態文字列を返す。

    Args:
        conn:   CML 接続情報
        lab_id: 起動するラボの ID

    Returns:
        ラボの状態文字列 ('STARTED' / 'BOOTED' など)

    Raises:
        requests.HTTPError: 起動 API 失敗時
        ValueError:         認証失敗時
    """
    base  = _base(conn.url)
    token = _authenticate(conn)

    resp = requests.put(
        f'{base}/api/v0/labs/{lab_id}/start',
        headers=_headers(token),
        verify=conn.verify_ssl,
        timeout=conn.timeout_sec,
    )
    resp.raise_for_status()

    # 起動後の状態を取得
    r = requests.get(
        f'{base}/api/v0/labs/{lab_id}',
        headers=_headers(token),
        verify=conn.verify_ssl,
        timeout=conn.timeout_sec,
    )
    r.raise_for_status()
    return r.json().get('state', 'STARTED')


# ---------------------------------------------------------------------------
# CLI エントリポイント
# ---------------------------------------------------------------------------

def _main() -> None:
    """YANG YAML を CML に Push する CLI。

    認証情報はプロジェクトルートの .env から読み込む。
    .env がない場合は環境変数 CML_URL / CML_USERNAME / CML_PASSWORD を参照する。

    使用例:
        python bin/cml_sync.py clos-topology.yaml
        python bin/cml_sync.py clos-topology.yaml --title "My Lab"
        python bin/cml_sync.py clos-topology.yaml --no-ssl-verify
        python bin/cml_sync.py --list
    """
    import argparse
    import yaml

    # .env 読み込み（存在しなくても無視）
    try:
        from dotenv import load_dotenv
        _root = Path(__file__).parent.parent
        load_dotenv(_root / '.env')
    except ImportError:
        pass

    parser = argparse.ArgumentParser(
        description='YANG YAML を CML にインポートする',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''\
認証情報の設定:
  プロジェクトルートの .env に以下を記述してください（.env.example を参照）:
    CML_URL=https://cml-server.example.com
    CML_USERNAME=admin
    CML_PASSWORD=your-password
    CML_VERIFY_SSL=true

使用例:
  # YANG YAML を Push（同名ラボがあれば上書き）
  python bin/cml_sync.py clos-topology.yaml

  # ラボ名を指定して Push
  python bin/cml_sync.py clos-topology.yaml --title "IP-CLOS-POC"

  # 自己署名証明書の CML に対して SSL 検証を無効化
  python bin/cml_sync.py clos-topology.yaml --no-ssl-verify

  # CML 上のラボ一覧を表示
  python bin/cml_sync.py --list
''',
    )
    parser.add_argument('yaml_file', nargs='?', help='YANG YAML ファイルのパス')
    parser.add_argument('--title', default='IP-CLOS-Lab',
                        help='CML ラボのタイトル（デフォルト: IP-CLOS-Lab）')
    parser.add_argument('--start', action='store_true',
                        help='Push 後にラボを起動する')
    parser.add_argument('--no-overwrite', action='store_true',
                        help='同名ラボが存在しても削除せず新規作成する')
    parser.add_argument('--no-ssl-verify', action='store_true',
                        help='SSL 証明書の検証を無効化する（自己署名証明書用）')
    parser.add_argument('--list', action='store_true',
                        help='CML 上のラボ一覧を表示して終了する')
    args = parser.parse_args()

    # 認証情報を環境変数から取得
    cml_url      = os.environ.get('CML_URL', '').strip()
    cml_username = os.environ.get('CML_USERNAME', '').strip()
    cml_password = os.environ.get('CML_PASSWORD', '')
    verify_ssl_env = os.environ.get('CML_VERIFY_SSL', 'true').lower() not in ('false', '0', 'no')
    verify_ssl   = verify_ssl_env and not args.no_ssl_verify

    if not cml_url or not cml_username or not cml_password:
        print('エラー: CML 接続情報が未設定です。', file=sys.stderr)
        print('  .env に CML_URL / CML_USERNAME / CML_PASSWORD を設定してください。', file=sys.stderr)
        print('  cp .env.example .env  して編集してください。', file=sys.stderr)
        sys.exit(1)

    conn = CmlConnection(
        url=cml_url,
        username=cml_username,
        password=cml_password,
        verify_ssl=verify_ssl,
    )

    # --list モード
    if args.list:
        print(f'CML サーバー: {cml_url}')
        print('ラボ一覧を取得中...')
        try:
            base  = _base(conn.url)
            token = _authenticate(conn)
            labs  = _list_labs(base, token, conn)
            if not labs:
                print('  (ラボなし)')
            else:
                print(f'  {"Lab ID":<36}  {"Title":<30}  State')
                print('  ' + '-' * 72)
                for lab in labs:
                    lab_id = lab.get('id') or lab.get('lab_id', '?')
                    title  = lab.get('title') or lab.get('lab_title', '?')
                    state  = lab.get('state', '?')
                    print(f'  {lab_id:<36}  {title:<30}  {state}')
        except Exception as e:
            print(f'エラー: {e}', file=sys.stderr)
            sys.exit(1)
        return

    # Push モード
    if args.yaml_file is None:
        parser.print_help()
        sys.exit(0)

    yaml_path = Path(args.yaml_file)
    if not yaml_path.exists():
        print(f'エラー: ファイルが見つかりません: {yaml_path}', file=sys.stderr)
        sys.exit(1)

    # YANG YAML → CML YAML 変換
    _root = Path(__file__).parent.parent
    sys.path.insert(0, str(_root / 'bin'))
    from cml_generator import generate_cml_yaml

    with yaml_path.open(encoding='utf-8') as f:
        network_yaml = yaml.safe_load(f)

    print(f'CML ラボ定義を生成中...')
    try:
        cml_yaml = generate_cml_yaml(network_yaml)
    except ValueError as e:
        print(f'エラー: {e}', file=sys.stderr)
        sys.exit(1)

    # CML に Push
    print(f'CML ({cml_url}) に Push 中...')
    try:
        result = push_lab(
            conn,
            cml_yaml,
            lab_title=args.title,
            overwrite=not args.no_overwrite,
            auto_start=args.start,
        )
        print(f'Push 成功!')
        print(f'  Lab ID : {result.lab_id}')
        print(f'  Lab URL: {result.lab_url}')
        if result.lab_state:
            print(f'  State  : {result.lab_state}')
    except Exception as e:
        print(f'Push エラー: {e}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    _main()
