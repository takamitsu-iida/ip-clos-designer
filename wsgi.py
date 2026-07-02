"""Gunicorn エントリポイント（本番環境用）。

Render / Fly.io など WSGI サーバー経由で起動する場合に使用する。
    gunicorn --bind 0.0.0.0:$PORT wsgi:app
"""
import sys
from pathlib import Path

# bin/ をモジュール検索パスに追加（topology_server.py と同じ設定）
sys.path.insert(0, str(Path(__file__).parent / 'bin'))

from topology_server import app  # noqa: E402  (パス設定後にインポート)

__all__ = ['app']
