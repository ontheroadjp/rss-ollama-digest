# frontend/templates/feeds.html

管理画面の基本設定・フィード設定・ログタブを表示するテンプレート。ヘッダーから記事一覧（`/`）およびスキップ済み記事タブ（`/?tab=skipped`）へ遷移できる（`frontend/templates/feeds.html:1-100`）。

- 基本設定タブでは自動取得設定・DB 容量・タイムゾーンに加え、「興味フィルタリング設定」セクションで評価済み記事数・プロファイル最終更新時刻・フィルタリング ON/OFF・スキップ閾値（0〜100）・興味プロファイル編集フォーム（`rows="10"`）・手動再生成フォームを表示する（`frontend/templates/feeds.html:36-49`）。
- ログタブでは取得完了ログに `skipped` 件数がある場合にスキップ件数を併記する（`frontend/templates/feeds.html:62-63`）。

## 変更履歴（git log より自動生成）

- bf8527e feat(#25): integrate skipped tab, unscored badge, and interest form layout
- 1824ae7 feat(#18): add skipped articles page with feedback controls and on-demand promotion (#22)
- 15918c7 feat(#16): add LLM interest profile generation and pre-summarization article scoring (#20)
- cf1cbfa feat(#14): separate retrieval control, activity logs and live progress (#19)
- 158696b feat(#12): schedule automatic RSS retrieval (#13)
- 898b50e feat(#8): store article content and improve run controls (#9)
- ce0a691 feat(#6): add timezone settings to administration (#7)
- ace5b15 feat(#4): manage RSS feeds and run summaries from the web (#5)
