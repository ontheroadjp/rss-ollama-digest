# frontend/static/style.css

記事一覧、複数ヘッダーナビゲーションリンク（`.header-links`）、タブナビゲーション（`.settings-tabs`）、横スクロール可能なタグ一覧、記事状態ボタン、昇格中ステータス表示（`.promote-status`）、おすすめ度スコアバッジ（`.score-badge` および未採点用 `.score-badge-unscored`）、折り返し対応の検索・フィルタフォーム（`form[role="search"]`）、管理画面（タイムゾーン・興味フィルタリング設定フォーム）と小画面向け表示のスタイルを定義する（`frontend/static/style.css:1-87`）。

- `.interest-settings` は縦並び（`flex-direction: column`）のため、共通の `input { flex: 1; }` による高さ潰れを防ぐ目的で `.interest-settings input { flex: none; width: 100%; max-width: 12rem; }`（チェックボックスは `width: auto`）を指定し、テキストエリアには `min-height: 14rem` と `line-height: 1.6` を設定している（`frontend/static/style.css:55-60`）。
- 幅 600px 以下の指定は末尾の `@media` 1か所にまとめている。フォーム項目とフィード行を縦に並べ、長い語や URL を折り返し、ボタン・入力欄・ナビゲーション・タグの高さを 44px 以上、入力欄の文字を 16px 以上にする（`frontend/static/style.css:68-87`）。

## 変更履歴（git log より自動生成）

- bf8527e feat(#25): integrate skipped tab, unscored badge, and interest form layout
- 1824ae7 feat(#18): add skipped articles page with feedback controls and on-demand promotion (#22)
- 4dfa1fc feat(#17): add three-mode article sorting and score display (#21)
- 15918c7 feat(#16): add LLM interest profile generation and pre-summarization article scoring (#20)
- cf1cbfa feat(#14): separate retrieval control, activity logs and live progress (#19)
- 5bbfdc1 feat(#10): add article status and normalized tags (#11)
- 898b50e feat(#8): store article content and improve run controls (#9)
- ce0a691 feat(#6): add timezone settings to administration (#7)
- ace5b15 feat(#4): manage RSS feeds and run summaries from the web (#5)
- 833173f feat(#2): add Docker-based article browser (#3)
