#!/usr/bin/env python3
"""IP CLOS 設計ツール Flask サーバー。

起動方法:
    source .venv/bin/activate
    python bin/topology_server.py
    # → http://localhost:5000

REST API:
    POST /api/generate-clos   CLOSパラメータ JSON → elements JSON + YAML
"""

from __future__ import annotations

import dataclasses
import os
import sys
from pathlib import Path

# bin/ の親ディレクトリ（プロジェクトルート）をモジュール検索パスに追加
_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(_ROOT / 'bin'))

# プロジェクトルートの .env を読み込む（存在しない場合は無視）
from dotenv import load_dotenv
load_dotenv(_ROOT / '.env')

import yaml
from flask import Flask, Response, jsonify, request, send_from_directory
from flask_cors import CORS

from clos_generator import ClosParams, generate as clos_generate
from config_generator import generate_frr_zip
from cabling import generate_cabling_csv
from yaml_converter import yaml_to_elements
from cml_generator import CmlParams, generate_cml_yaml
from cml_sync import CmlConnection, push_lab

# ---------------------------------------------------------------------------
# 設定
# ---------------------------------------------------------------------------
_WEB_DIR = _ROOT / 'web'

app = Flask(__name__, static_folder=str(_WEB_DIR), static_url_path='')
CORS(app)


# ---------------------------------------------------------------------------
# 静的ファイル配信
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    return send_from_directory(str(_WEB_DIR), 'index.html')


# ---------------------------------------------------------------------------
# API: CLOS トポロジ生成
# ---------------------------------------------------------------------------

@app.route('/api/generate-clos', methods=['POST'])
def api_generate_clos():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({'error': 'JSON ボディが必要です'}), 400

    valid_fields = {f.name for f in dataclasses.fields(ClosParams)}
    filtered = {k: v for k, v in data.items() if k in valid_fields}

    try:
        params = ClosParams(**filtered)
        elements, yaml_str = clos_generate(params)
        return jsonify({'elements': elements, 'yaml': yaml_str})
    except (TypeError, ValueError, StopIteration) as e:
        return jsonify({'error': str(e)}), 400


# ---------------------------------------------------------------------------
# API: YAML 読込
# ---------------------------------------------------------------------------

@app.route('/api/load-yaml', methods=['POST'])
def api_load_yaml():
    yaml_text = request.get_data(as_text=True)
    if not yaml_text:
        return jsonify({'error': 'YAML テキストが必要です'}), 400
    try:
        network_yaml = yaml.safe_load(yaml_text)
        if not isinstance(network_yaml, dict):
            raise ValueError('YAML のルートがマッピングではありません')
        elements = yaml_to_elements(network_yaml)
        return jsonify({'elements': elements})
    except Exception as e:
        return jsonify({'error': str(e)}), 400


# ---------------------------------------------------------------------------
# API: FRR 設定生成
# ---------------------------------------------------------------------------

@app.route('/api/generate-config', methods=['POST'])
def api_generate_config():
    yaml_text = request.get_data(as_text=True)
    if not yaml_text:
        return jsonify({'error': 'YAML テキストが必要です'}), 400
    try:
        network_yaml = yaml.safe_load(yaml_text)
        if not isinstance(network_yaml, dict):
            raise ValueError('YAML のルートがマッピングではありません')
        zip_bytes = generate_frr_zip(network_yaml)
        return Response(
            zip_bytes,
            mimetype='application/zip',
            headers={'Content-Disposition': 'attachment; filename="frr-configs.zip"'},
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 400


# ---------------------------------------------------------------------------
# API: ケーブリングリスト (CSV)
# ---------------------------------------------------------------------------

@app.route('/api/generate-cabling', methods=['POST'])
def api_generate_cabling():
    yaml_text = request.get_data(as_text=True)
    if not yaml_text:
        return jsonify({'error': 'YAML テキストが必要です'}), 400
    try:
        network_yaml = yaml.safe_load(yaml_text)
        if not isinstance(network_yaml, dict):
            raise ValueError('YAML のルートがマッピングではありません')
        csv_text = generate_cabling_csv(network_yaml)
        return Response(
            csv_text.encode('utf-8-sig'),
            mimetype='text/csv; charset=utf-8',
            headers={'Content-Disposition': 'attachment; filename="cabling-list.csv"'},
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 400


# ---------------------------------------------------------------------------
# API: CML ラボ定義 YAML 生成
# ---------------------------------------------------------------------------

@app.route('/api/generate-cml', methods=['POST'])
def api_generate_cml():
    yaml_text = request.get_data(as_text=True)
    if not yaml_text:
        return jsonify({'error': 'YAML テキストが必要です'}), 400
    try:
        network_yaml = yaml.safe_load(yaml_text)
        if not isinstance(network_yaml, dict):
            raise ValueError('YAML のルートがマッピングではありません')
        cml_yaml = generate_cml_yaml(network_yaml)
        return Response(
            cml_yaml.encode('utf-8'),
            mimetype='application/yaml',
            headers={'Content-Disposition': 'attachment; filename="cml-lab.yaml"'},
        )
    except Exception as e:
        return jsonify({'error': str(e)}), 400


# ---------------------------------------------------------------------------
# API: CML 設定確認
# ---------------------------------------------------------------------------

@app.route('/api/cml-status', methods=['GET'])
def api_cml_status():
    """サーバー側の CML 設定状況を返す（パスワードは含まない）。"""
    cml_url      = os.environ.get('CML_URL', '').strip()
    cml_username = os.environ.get('CML_USERNAME', '').strip()
    configured   = bool(cml_url and cml_username and os.environ.get('CML_PASSWORD', ''))
    return jsonify({
        'configured': configured,
        'cml_url':    cml_url,
        'cml_username': cml_username,
    })


# ---------------------------------------------------------------------------
# API: CML ラボ Push
# ---------------------------------------------------------------------------

@app.route('/api/sync-cml', methods=['POST'])
def api_sync_cml():
    """CML にラボを Push する。認証情報はサーバー側の環境変数 (.env) から取得する。"""
    data = request.get_json(silent=True)
    if not data:
        return jsonify({'error': 'JSON ボディが必要です'}), 400

    # 認証情報はリクエストボディから受け取らず、サーバー環境変数から読む
    cml_url      = os.environ.get('CML_URL', '').strip()
    cml_username = os.environ.get('CML_USERNAME', '').strip()
    cml_password = os.environ.get('CML_PASSWORD', '')
    verify_ssl   = os.environ.get('CML_VERIFY_SSL', 'true').lower() not in ('false', '0', 'no')

    if not cml_url or not cml_username or not cml_password:
        return jsonify({
            'error': 'CML 接続情報が未設定です。サーバーの .env に '
                     'CML_URL / CML_USERNAME / CML_PASSWORD を設定してください。'
        }), 400

    yaml_text = str(data.get('yaml_text', ''))
    lab_title  = str(data.get('lab_title', 'IP-CLOS-Lab')).strip() or 'IP-CLOS-Lab'
    auto_start = bool(data.get('auto_start', False))

    if not yaml_text:
        return jsonify({'error': 'yaml_text は必須です'}), 400

    try:
        network_yaml = yaml.safe_load(yaml_text)
        if not isinstance(network_yaml, dict):
            raise ValueError('YAML のルートがマッピングではありません')
        cml_yaml = generate_cml_yaml(network_yaml)

        conn   = CmlConnection(
            url=cml_url,
            username=cml_username,
            password=cml_password,
            verify_ssl=verify_ssl,
        )
        result = push_lab(conn, cml_yaml, lab_title=lab_title, auto_start=auto_start)

        return jsonify({'lab_id': result.lab_id, 'lab_url': result.lab_url, 'lab_state': result.lab_state})
    except Exception as e:
        # 認証情報がエラーメッセージに漏れないよう str(e) のみ返す
        return jsonify({'error': str(e)}), 400


# ---------------------------------------------------------------------------
# エントリポイント
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f'IP CLOS 設計ツール起動中: http://localhost:{port}')
    app.run(host='0.0.0.0', port=port, debug=True, use_reloader=False)
