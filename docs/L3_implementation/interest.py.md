# interest.py

ユーザーの記事評価履歴（`is_read`: `2`=興味あり、`3`=既読、`1`=興味なし）を用いた興味プロファイル生成と、要約前の記事関連度スコアリング（0〜100）を担う（`interest.py:1-761`）。

## 主な処理と設計判断
- **コールドスタート保護と自動更新の間引き**: `MIN_FEEDBACK_FOR_FILTERING = 5` 未満の評価件数では `has_sufficient_feedback` / `needs_profile_refresh` が `False` を返し、自動フィルタリングを抑止する。初回プロファイル未生成時は即時生成し、更新済みプロファイルがある場合は評価ハッシュに変化があり、かつ前回保存件数から `AUTO_REFRESH_MIN_DELTA = 3` 件以上の差分または前回更新から `AUTO_REFRESH_MAX_AGE_HOURS = 24` 時間以上経過しているときだけ自動再生成する（`force=True` の手動再生成は常に即時実行）（`interest.py:17-19, 476-512, 648-693`）。
- **月次確定バケットキャッシュと経過月数重み付け**: `collect_feedback` は評価済み記事を `COALESCE(evaluated_at, created_at)` の年月（`YYYY-MM`）単位でグルーピングし、確定済みの過去月（`period_month < current_month`）の集計（代表記事＋タグスコア＋月次ハッシュ）を `interest_period_cache` に永続キャッシュする。日付が進んでも過去月の評価に変化がなければキャッシュを再利用し、当月のみ最新集計する。プロファイル統合時には経過月数に応じた時間減衰重み（当月 `1.0`・1 ヶ月前 `0.7`・2〜3 ヶ月前 `0.4`・4 ヶ月以前 `0.2`）を掛けて直近・中期・全期間タグ傾向を構築する（`interest.py:32-40, 209-473`）。
- **Ollama 連携と 5 段階採点ルーブリック**: `generate_interest_profile` は直近（タイトル＋タグ＋要約 1 行目）・中期（タイトル＋タグ）・長期ベースライン（減衰重み付きタグランキング）の階層プロンプトで日本語プロファイルを生成する。`score_article` は 5 段階の採点基準（`80〜100` / `60〜79` / `40〜59` / `20〜39` / `0〜19`）と JSON schema 指定（`0..100` 整数）でタイトルと RSS 概要を採点する（`interest.py:535-619, 696-761`）。

## 統合ポイント
- `summarize.py`: 取得開始前の自動プロファイル更新と各記事の事前スコアリングから呼び出される。
- `frontend/services.py`: 管理画面・API からの設定参照、手動編集時のハッシュ同期、手動再生成から呼び出される。

## 変更履歴（git log より自動生成）

- 5a7d6a8 feat(#27): add monthly period cache, time-decayed weighting, and calibrated scoring
- 15918c7 feat(#16): add LLM interest profile generation and pre-summarization article scoring (#20)
