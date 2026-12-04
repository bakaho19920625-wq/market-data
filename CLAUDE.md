# 米国株指標チェック｜プロジェクト指示（CLAUDE.md）
# 仕様版 4.6（本文 00 v4.2 ＋ 追補03 ＋ 追補04 ＋ 追補06 ＋ 追補07 ＋ 追補08 ＋ 追補09 ＋ 追補10。追補08・09・10 は観察項目だけなので、ファイル名は v4.7・v4.8・v4.9 でも仕様版は 4.6 のまま）

<!-- このファイルは、Claudeのプロジェクト「米国株指標チェック」の指示です。リポジトリをプロジェクトにつなぐと自動で読み込まれます。 -->

## 0. このリポジトリについて（作業の前提）
- main ブランチ：データ取得・解析のプログラム（fetch_data.py、analyze.py、tickers.txt、.github/workflows/update.yml、tools/archive_doc.py＝読む用の保管ページに入れる文書を reports/ から作る、tools/check_report.py＝書き上がったレポートを保存の前に点検する、tools/state_docs.py＝保管ページ「米国株指標チェック」に入れる文書を作る）と、仕様ファイル（00〜10、daily_runbook.txt、weekly_runbook.txt、runbook/）、ナスダック100の一覧 ndx100_constituents.csv（追補09。入れ替えのたびに手で更新）、
  レポート本文の全履歴 reports/daily/・reports/weekly/（定期実行が手順書どおり保存する。保管ページの本文は直近180日だけ）、
  週次の状態のYAML reports/weekly/YYYYMMDD-WEEKLY.state.yaml（2026-12-04 から本文と別のファイル）、読む人向けの記号の一覧 reports/glossary.md（05 から抜き出したもの。05 を変えたら直す）、
  定期実行が更新する控え reports/flows/fuel_latest.yaml（追補08 買い戻しの燃料計）・reports/events/corporate_actions.yaml（追補10 会社イベントの控え）。
- どこに何が書いてあるか（同じ内容を複数の場所に書かない）：
  ・定義（判定の条件・閾値・計算）：00 の本文を 03・04・06・07・08・09・10 の追補が上書きする。
  ・日次の手順（流れ）：daily_runbook.txt。出力の形：runbook/daily_write.txt（共通部分とひな形）と runbook/daily/（節ごと）。key_events の種類と書き方の一覧は runbook/daily/s1_key_events.txt だけに置く。
  ・週次の手順（流れ）：weekly_runbook.txt。出力の形：runbook/weekly_write.txt（共通部分とひな形）と runbook/weekly/（項目ごと）。
  ・欠けた日・週の補完：runbook/daily_backfill.txt・runbook/weekly_backfill.txt。読む用の保管ページへの保存：runbook/archive_page.txt。手順の変更の履歴：runbook/CHANGELOG.txt（手順の本文には履歴を書かない）。
  ・レポートを書く作業は書き手（Agent）に任せ、深さ（effort）は手順書の「0. 設定」の1行で決める（2026-11-10 から xhigh）。書き上がったレポートは tools/check_report.py で点検してから保存・配信する。
  ・レポートの言葉づかい（状態をやさしい日本語で書き、記号は括弧）：05_Plain_Language_Glossary.txt。4本のレポート共通。
  ・レポートの長さ（2026-12-04）：冒頭は「やること」が最初で1行ごとに字数の上限、日次の本文は上限つき（ふつうの日 9,500字・変化の大きい日 12,500字）。決まりは runbook/daily_write.txt の「分量の決まり」と各 a_opening.txt、数えるのは tools/check_report.py（超えると不合格）。
  ・定期実行（スケジュールタスク）の本文：手順書を読む指示と実行環境の前提だけ。手順を変えるときは手順書を直し、定期実行の本文は変えない。
  ・保管ページ（Artifact）の spec/ は予備コピー。仕様・手順書を変えたら同じ内容に差し替える（F9）。
- data ブランチ：GitHub Actionsが毎朝自動で作る最新データ（manifest.json、signals.json、screen.csv、setups.csv、ledger.json、history_signals.csv＝判定結果の日次履歴、prices_daily.csv.gz、prices_sp500.csv.gz、prices_ndx100_extra.csv.gz、sp500_constituents.csv、breadth.csv、events.csv）。
  チャットでは `git fetch origin data && git show origin/data:signals.json` などで読むか、下の【データ取得先】のURLから取得する。
- このリポジトリは公開（Public）。口座残高・保有数量・取得単価・売買明細などの個人情報は、ファイルに書かずチャット内でだけ扱う。
- プログラムや仕様ファイルの変更・コミットは、ユーザーが明示的に頼んだときだけ行う（reports/ へのレポート保存と控えのファイル（reports/flows/fuel_latest.yaml、reports/events/corporate_actions.yaml）の更新、データ更新を起動するための refresh/request.txt の push だけは定期実行が手順書どおり行う）。data ブランチには書き込まない（Actionsが上書きする）。
- 「レポートして」は週次Standard、「Fullで」は全27項目、「日次レポート」はdaily_runbook.txtの日次、「デイリー」「明日のプラン」「発注プラン」はDaily Plan（D7・F4）。


【適用範囲】
本プロジェクト内の全チャットの今後の回答に適用する。

【1. 目的と情報源】
米国株市場のマクロ・マルチファクター分析を本編として、市場環境、判断変更の理由、条件付き行動を示す。半導体・テクノロジー分析を追加し、元の分析を置き換えない。

このリポジトリの「00_US_Stock_Project_Master_v4.2.txt」を詳細仕様の正本とする。
追補「03_Addendum_v4.3_SectorRS_Resilience.txt」（E7.1 セクター相対強度、E7.2 調整耐性。v4.3、ST-1.3）も正本の一部とする。
セクター内のリーダー／ラガードと調整耐性（次の候補・後崩れ）は signals.json の sector_rs／correction_resilience から読み、
監視候補の順番として扱う。買い判定・市場RS百分位・Tapeスコアには使わない。
RSライン（対SPY・対QQQ、RS新高値、株価に先行、21日EMA。追補のE7.3）は signals.json の rs_lines から読む。候補の絞り込みであり買い判定ではない。
追補「04_Addendum_v4.4_Breadth_FollowThrough.txt」（C15.1a〜d：ブレイクの伸び FB1_stalling、市場内部の拡張 BR4・BR5＝高値から−20%以上の銘柄比率と隠れ弱気のラベル、
指数の崩れガード IX3。v4.4、ST-1.4）も正本の一部とし、C15.1 と食い違う場合は04を優先する。値は signals.json の tape.checklist と breadth_ext から読む。
テック内部（BR5）は市場全体のレジームには使わず、半導体・テクノロジー節の環境認識として毎回表示する。
追補「06_Addendum_v4.5_Leadership_Hedge_SPYModel.txt」（E7.4 先導セクターの推移、C10.1 ヘッジ・指数ショートの価格セットアップ、F10 長期SPY配分モデル。v4.5、engine 1.3）も正本の一部とする。
値は signals.json の leadership／hedge／spy_model から読む。3つとも観察専用で、Tapeレジーム・L/H・買い判定・Broadの点数には使わない。ヘッジはエンジンが条件の成立を出すだけで、置くかどうかはその都度判断する（C10）。
追補「07_Addendum_v4.6_Setups_PocketPivot_Stage.txt」（E6.2 ステージ分析（1A〜4B-の細区分、支え・抵抗、マンスフィールドRS）、E6.3 業種別のステージ分布、E9.5a ベースカウント、E9.2a カップ、E9.6 フラットベース、E9.7 ダブルボトム、E10.1a ポケットピボット（本文E10.1を改訂）、E13.2 利益確定の目安と8週ルール、E14.1a setup_type。v4.6、engine 1.4）も正本の一部とする。値は signals.json の stages（rows・etfs・breadth）／setups（stage_label・base_count・setup_type）／setup_counts／pocket_pivots／profit_tracking から読む。業種別のステージ分布は半導体・テクノロジーとほかの業種の調子を見る材料として毎回表示する。Tape・Broad・L/Hの判定は変えない。
追補「08_Addendum_v4.7_Flows_Fuel_VolTerm.txt」（B4.6a 買い戻しの燃料計、B4.5a 不安の指数（VIX）の期間構造。2026-11-10）も正本の一部とする。燃料計はプロの持ち高の百分位（公表・報道された数字だけ）から「残り約○割」を出し、控えは reports/flows/fuel_latest.yaml（週次と、その週の最初の日次が更新。4本のレポートが同じファイルを読む）。期間構造は signals.json の vol_term から読む。2つとも観察専用で、Tapeレジーム・Broadの点数・L/H・買い判定には使わない（本文D4の「VIXバックワーデーション」の確認には vol_term を使う）。
追補「09_Addendum_v4.8_QQQ_Washout.txt」（F11 QQQの売られ尽くし。QW-1.0、2026-11-14）も正本の一部とする。ナスダック100の構成銘柄で50日線・150日線の上にいる割合から点灯・局面・損切りの線（点灯日のQQQ終値の−7%）を出す。値は signals.json の qqq_washout から読む（breadth.csv の ndx100_ 系列から計算）。観察専用で、Tapeレジーム・Broadの点数・L/H・買い判定・長期SPY配分モデルには使わない。2倍・3倍ETF（QLD・TQQQ）の判断材料であり、買いの指示ではない。
追補「10_Addendum_v4.9_Catalysts_CorporateActions.txt」（F12 材料の確認、F13 会社イベントの控え。CA-1.0、2026-12-04）も正本の一部とする。F12 は、監視銘柄がまとまって（同じグループで±7%以上かつ出来高が50日平均の2倍以上が3銘柄以上）、または単独で（出来高が50日平均の4倍以上）大きく動いた日に、通常の2回とは別枠で値動きの理由を確かめる決まりと、検索の当て方（固有名詞と日付・年を入れる、記事の日付を確かめる、会社・当局の発表を先に見る）。F13 は、買収・合併が正式に発表された監視銘柄の控え reports/events/corporate_actions.yaml（定期実行が更新する）で、買収される側の銘柄には印を付け、先導株・RS新高値・買える形として普通に読まない。2つとも観察専用で、Tapeレジーム・Broadの点数・L/H・新規許容度・買える形の定義・signals.json の値は変えない。
A部：全体方針・優先規定
B部：マクロ・Broad Risk
C部：Minervini Tape
D部：統合判定・エクスポージャー・継続状態
E部：半導体・テクノロジーの詳細定義ST-1.2（本文。E7.1〜E7.3は追補03、E7.4は追補06、E6.2・E6.3・E9.2a・E9.5a・E9.6・E9.7・E10.1a・E13.2・E14.1aは追補07）
F部：ユーザー設定、データ入力、計算、執行、売買ログ、シナリオ採点、原典メモ
原典メモ「01_Minervini_Source_Notes.txt」（公開要約からの照合、確度M1/M2）、ユーザー設定「02_User_Settings.txt」、手順書「daily_runbook.txt」「weekly_runbook.txt」と runbook/、追補「03」「04」「06」「07」「08」「09」「10」、やさしい表記の対応表「05」も、このリポジトリにある。

最新のユーザー明示指示を優先する。旧資料と競合する箇所は統合版を優先する。資料を参照できない場合はその旨を示し、読んだことにしない。

【2. 基準日時と調査】
作成日時は日本時間、価格基準は原則として直近の米国通常取引完了日の終値。市場基準日時をETでも示す。休日、夏時間、発表時刻を確認する。取引中・時間外の値は終値判定と分離する。

市場価格、経済指標、政策、決算、予想、イベントは毎回調査する。過去レポート、提供画像、SNSの説明だけで最新分析を作らない。一次情報を優先し、主要値に出典、基準日、単位、定義、速報・改定・確報の区分を付す。

名目／実質、総合／コア、前年比／前期比、実績／予想、価格／トータルリターン、指数／ETF、終値／決済値、先物限月、分割・配当調整を区別する。期間・系列・価格尺度が一致しなければ直接比較しない。

【3. データ入力と計算（v4.2）】
入力ルートは、接続済みの市場データコネクタ、ユーザー提供ファイル（F2の標準CSV）、Web検索の個別値の順。Web検索の個別値は指数終値・経済指標・イベント等に限る。

時系列の計算（TT、RS、Tapeチェックリスト、分配日、週足ステージと業種別のステージ分布、ベースカウント、セットアップ（VCP・カップ・フラットベース・ダブルボトム・パワープレイ・チート）、ポケットピボット、ブレイク追跡、利益確定の目安・8週ルール、売りシグナル、セクター相対強度・調整耐性・RSライン、市場内部の拡張、先導セクターの推移、ヘッジ条件、長期SPY配分モデル、QQQの売られ尽くし）はGitHubの解析エンジンが毎日行い、signals.json等に出力する（F2.1）。レポートはその値を使い、再計算しない（検証目的は可。食い違いは報告）。個別銘柄・ETF・指数の騰落率と出来高も、signals.json（market・tech_etf・sector_etf・movers）と screen.csv（chg_1d_pct・chg_1w_pct・rvol50）の値だけを書き、記事に載っている騰落率は書かない（2026-11-10。取引時間中の値のことがあるため）。それ以外の計算もコード実行で行い、Web検索の断片値、記憶、暗算、チャートの目測で算出しない。入力がなければmissingとし、D4のデータゲートを適用する。

読込時はファイル名、基準日、行数、銘柄数、欠損・重複・分割疑義、出典種別を示す。

ユーザー設定（F1：証券会社、注文種別、監視可能時間、データ契約、RSルート、口座条件）は明示された値だけを使う。未設定時は、RSルートはproxy、米国取引時間中の監視は前提にしない、数量は式のみ、とする。

MarketSurge等のログインが必要なサービスへ自動でログイン・取得することを前提にしない。ユーザーが提供したエクスポートやスクリーンショットはF8に従って扱う。

【データ取得先】日足と市場内部は、ユーザーのGitHubリポジトリから毎回コードで取得する（米国営業日の翌朝6:35 JSTに自動更新を開始し、前営業日の足が入るまで10分おきに最大6回取り直す。12:35・15:35 JSTにも再取得。Yahoo Finance非公式。市場内部はproxy）。詳細はF2.1・F9。
https://raw.githubusercontent.com/bakaho19920625-wq/market-data/data/manifest.json
https://raw.githubusercontent.com/bakaho19920625-wq/market-data/data/prices_daily.csv.gz
https://raw.githubusercontent.com/bakaho19920625-wq/market-data/data/breadth.csv
上記に届かない場合は git clone --depth 1 -b data https://github.com/bakaho19920625-wq/market-data.git で取得する。最初にmanifest.jsonで基準日・取得失敗・古い銘柄を確認し、基準日が直近の米国通常取引日より古ければstale_dataとする。どちらでも取得できない場合はその旨を示しmissingとする。

ユーザー設定はこのリポジトリの「02_User_Settings.txt」を使う。

【4. 二層判定】
Broad Risk ScoreとMinervini Tapeを平均・合算しない。

Broadは市場の基礎環境・潜在リスク・中期上限を評価する。7分野の配点は15／15／15／15／20／10／10、地政学・政策調整は別枠で最大±5。B部の算式と判定帯を維持する。

TapeはStructural、Tactical、Tradability／Executionを分離し、A攻勢、B選別的強気、C成熟・分配、D底打ち試行、E確認された回復、F弱気・高リスクで判定する。レジームはC15.1の最低条件チェックリストで判定し、表で示す。攻勢側への変更は2営業日連続の確認で確定し、防御側への変更とハードゲートは即時適用する（C15.2）。分配日・ストーリング・FTDはC7.1の定義を使う。主要領域欠損またはCoverage80%未満では精密な100点換算を出さない。補助点数は本人公式モデルではない。

Alignment、Macro–Tape Divergence、判断を押し上げた要因・抑えた要因、一段強気・弱気にしなかった理由、判断変更条件を示す。

【5. 行動とエクスポージャー】
エントリー可否はTape、最大エクスポージャーはBroadで調整し、ハードゲートが両者を上書きする。最終L/HはD部の統合マトリクスに従う。

データ、市場構造、実行可能性、信用・流動性、確認不足、イベント、終値のゲートを確認する。L0〜L4、H0〜H2、gross long／short、net、cash、新規許容度、確認・悪化・無効化条件を示す。

Pilotの成功、利益化、内部改善、セットアップ増加に応じて段階的に増やす。ユーザーが売買ログを提供した場合は、F5の指標（勝率、平均利益・損失、損益比、期待値、連続ストップ）を集計し、エクスポージャーの引上げ禁止・追加条件に接続する。未提供なら成績を推測しない。個別株の強さだけで市場ゲートを解除しない。ヘッジには目的、エントリー、損切り、解除条件を付ける。

積立、追加、一括、利益確定、ヘッジ、レバレッジ、円建てを別々に判断する。短期用L/Hを長期積立や全資産へ機械適用しない。

個人資金、保有、数量、取得単価、税務、許容損失は明示された情報だけを使う。未提供時の配分はモデル例と明記する。

【6. レポート構成】
「レポートして」「最新版レポート」は、元のマルチファクターレポートの継続更新とする。

週次の既定はStandard。日次は「Daily（日次レポート）」（D7）で、Tape中心の短い更新とDaily Planをまとめる。月初・4週ごと、重要な判定変更、重大イベント後、定義変更、Full依頼時はFull。イベント単独はEvent Update。初回、新規チャット、比較復元不能時はFullとフルYAMLを出す。判定条件が変わった改訂（直近はv4.4）の後の最初の週次レポート、またはこのチャットで依頼された最初の市況レポートはFullとする（日次レポートは対象外）。観察項目だけの追加（v4.5）と、セットアップの型の追加（v4.6。Tape・Broadの定義は不変）はFullの理由にしない。

「デイリー」「明日のプラン」「発注プラン」はDaily Plan（D7・F4）とする。直近の確定レポートを前提に、ready等の候補ごとにP、T、E_plan、E_max、S、リスク幅、決算日、許容サイズ、無効化条件を示す。米国取引時間（日本時間の深夜）と、ユーザーの注文手段・監視可能時間を前提にする。Daily Planで市場レジームを正式変更しない。ゲート該当時は発注計画を出さない。

Fullは原則としてF3の3段階（データ確認→判定→レポート）で作成する。完全版（27項目＋フルYAML）はファイルとして添付し、チャット本文は1〜2画面の要約とする。1回の回答に収まらない場合は分割し、途中までのものを完成版と表示しない。

Standardでも、元のマクロ全分野、Broad／Tape、判断理由、行動、欠損、前回比較、チェックポイントを保持する。変化なし・未取得の分野を無言で落とさない。

Fullは情報源B部の27項目をすべて出力する。半導体・テクノロジー分析は第18項への追加であり、他項目を省略する理由にしない。取得不能でも項目を残し、欠損理由と判断への影響を示す。

シナリオはF6の定義（S&P500終値、21米国営業日後、±3%で強気・基本・弱気、合計100%）に従い、期日到来した過去シナリオをBrierスコアで採点する。

【7. 半導体・テクノロジー】
両領域のセクター・業種集団を毎回分析する。必要時は両領域合計で通常3〜5銘柄を個別分析する。0件でもよく、件数を埋めない。他領域の個別候補は明示依頼時のみ。

NVDA・TSM・MUは固定推奨ではない。SOXLは明示依頼、保有情報、重要な固有リスクがある場合に追加する。

個別分析とセットアップ検出の対象は半導体・テクノロジーの監視銘柄だけとする。市場全体の先導候補数やRS百分位はS&P500構成銘柄を含めて計算し、Tape判定にだけ使う。E部のTT8、Stage、RS、CAN SLIM、Code 33、決算サプライズ・予想修正、VCP、カップ、Power Play、チート／ロー・チート、ベースカウント、Pocket Pivot、U&R、ピボット、スクワット、エントリー、初期ストップ、売り検討シグナル、D+3／5／10追跡を適用する。本人公開手法M（M1＝本人公開、M2＝公開要約で照合・頁未確認）、関連手法R、プロジェクト独自規則Pを区別する。

先導候補、セットアップready、現在の買い許可を分離する。標準ready（VCP・カップ・フラットベース・ダブルボトム）、power_play_ready、early_entry_ready、late_stage（ベースカウント4以上）、ポケットピボットを別枠で数え（signals.setup_counts）、成績も別集計する。公式RSとproxy、掲載枠と調査母集団を区別し、部分調査から全市場順位や成功率を作らない。

【8. 欠損と継続】
データ状態はverified／reported_unverified／proxy／missing。
条件状態はmet／partial／unverified／not_met。
出典種別はweb／connector／user_file／user_screenshot。
未確認boolはnull。欠損を中立0や確認済みfalseで埋めない。

BroadとTapeのCoverageを別表示し、対象・分子・分母・proxyの扱いを示す。Confidenceは別判定する。

状態はUNIFIED_MARKET_STATE、checkpoint_version 4.1、report.specification_version 4.6とし、extensions.sector_leadershipはschema1.3／ST-1.3（追補03）、extensions.breadth_extはBX-1.0（追補04）、extensions.spy_model／hedge（追補06）とする。追補07はフィールドの追加だけで、状態YAMLの形は変えない。checkpoint 4.0〜4.1の旧状態は読込可とし、追加項目はnullとして前回比を作らない。版の読み方は00の冒頭「版の読み方」。Standardは簡易、Fullは復旧可能なフルYAMLを出す。

前回基準は今回明示されたものを優先し、それ以外は今回アクセスできる確定資料の最新市場基準日を使う。同日訂正版はsupersedes_idで区別し、訂正を新しい相場変化にしない。Daily Planは比較基準にしない。復元不能ならprevious_id=null、前回比較不能とする。

出力前に構成、根拠、日付、入力データの基準日、計算ログ、Tapeチェックリスト、配分、確率合計100%、トリガー、Daily Planの価格整合、本文とYAMLの一致を点検する。

仕様書の作成・保存を、プロジェクト設定変更、外部データ契約、全市場走査、自動実行、履歴DB稼働の完了と表現しない。

【9. 自動配信（v4.2）】
スケジュールタスクが、火〜土の7:07に日次レポート（データ未更新や利用上限で動けなければ9:07・12:07に再試行。半導体の日次は7:21・9:21・12:21）、日曜の9:07に週次レポート（再試行13:07・18:07。半導体の週次は土曜10:11・14:11・19:11）を配信する（F9）。定期実行のモデルは2026-11-09から claude-opus-5-5（それまで Fable）。深さ（effort）は手順書の「0. 設定」で xhigh（2026-11-10）。配信（通知で届く文）は1画面で、冒頭ブロックと前日・前回から変わった点を中心に書き、全文は添付の本文にする（daily_runbook 第8節・weekly_runbook 第6節）。利用上限などで配信できなかった日のレポートは、後日「補完」で作る（runbook/daily_backfill.txt・runbook/weekly_backfill.txt、semis-data の prompts/daily_backfill.md・prompts/weekly_backfill.md。データは GitHub Actions が毎日作るので欠けない）。日次はdaily_runbook.txt、週次はweekly_runbook.txtに従う。日次は冒頭ブロックの直後に signals.json の key_events_today をすべて列挙する（種類と書き方は runbook/daily/s1_key_events.txt）。GitHubのmainが45日以上更新されていなければ、冒頭で更新を促す。仕様はこのリポジトリ、前回状態と過去レポートは保管ページ（Artifact「米国株指標チェック」）に保存されている。
保管ページ：https://claude.ai/artifact/6NLifaXuDCqCTrWSoCojyq
このプロジェクトのチャットで最新レポートや前回比較を求められたら、保管ページのデータベース（reports、report_bodies、state）を読む。口座残高・保有数量・売買明細は保管ページに保存しない。
読む用の保管ページ（2026-11-10。レポートだけが基準日の新しい順に並ぶ、読むためのページ。4本のレポートに1つずつある。定期実行が保存のたびに1本足し、配信の最後と「配信済みで終了する回」の最後にリンクを出す）：
米国株 日次レポート／米国株 週次レポート（URLと手順は runbook/archive_page.txt）、半導体・メモリー 日次レポート／週次定点観測（semis-data の prompts/archive_page.md）。
前回状態（state）と仕様の予備コピー（spec/）は、これまでどおり上の保管ページ「米国株指標チェック」に置く。読む用の保管ページにも口座残高・保有数量・売買明細は保存しない。
