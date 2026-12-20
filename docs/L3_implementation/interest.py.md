# interest.py

ユーザーの記事評価履歴（`is_read`: `2`=興味あり、`3`=既読、`1`=興味なし）を用いた興味プロファイル生成と、要約前の記事関連度スコアリング（0〜100）を担う（`interest.py:1-280`）。

## 主な処理と設計判断
- **コールドスタート保護**: `MIN_FEEDBACK_FOR_FILTERING = 5` 未満の評価件数では `has_sufficient_feedback` / `needs_profile_refresh` が `False` を返し、自動フィルタリングを抑止する（`interest.py:16-17, 118-137`）。
- **決定論的ハッシュによる更新判定**: `collect_feedback` は評価済み記事の `(id, is_read)` 一覧を昇順ソートして SHA-256 ハッシュを算出し、前回の `interest_profile_feedback_hash` と比較することで新規・変更評価があるときだけ自動再生成する（`interest.py:77-115, 127-137`）。
- **Ollama 連携**: `generate_interest_profile` は 3 段階の重み付きプロンプトで日本語プロファイルを生成し、`score_article` は JSON schema 指定（`0..100` 整数）でタイトルと RSS 概要を採点する（`interest.py:153-280`）。

## 統合ポイント
- `summarize.py`: 取得開始前の自動プロファイル更新と各記事の事前スコアリングから呼び出される。
- `frontend/services.py`: 管理画面・API からの設定参照、手動編集時のハッシュ同期、手動再生成から呼び出される。
