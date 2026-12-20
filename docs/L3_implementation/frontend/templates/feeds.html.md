# frontend/templates/feeds.html

管理画面の基本設定・フィード設定・ログタブを表示するテンプレート。ヘッダーから記事一覧（`/`）およびスキップ済み記事（`/skipped`）へ遷移できる（`frontend/templates/feeds.html:1-100`）。

- 基本設定タブでは自動取得設定・DB 容量・タイムゾーンに加え、「興味フィルタリング設定」セクションで評価済み記事数・プロファイル最終更新時刻・フィルタリング ON/OFF・スキップ閾値（0〜100）・興味プロファイル編集フォーム・手動再生成フォームを表示する（`frontend/templates/feeds.html:36-49`）。
- ログタブでは取得完了ログに `skipped` 件数がある場合にスキップ件数を併記する（`frontend/templates/feeds.html:62-63`）。
