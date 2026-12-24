# Backtest data real — histori paling awal tiap venue, band 79–97%

Paper only. Tidak ada uang asli, wallet, API key, atau order. Dijalankan 24 Dec 2026
dengan `real_backtest.py`; cache mentah di `data/real_cache.json`, hasil mesin di
`data/real_backtest_results.json`.

## Metodologi (seragam)

- **Entry snapshot:** harga publik terakhir pada atau sebelum **close − 24 jam**.
  Bukan harga settled, bukan last price dekat resolusi.
- **Band 79–97%:** probabilitas sisi favorit `max(p, 1−p)` di rentang 0,79–0,97.
- **Kalibrasi:** expected win rate = rata-rata probabilitas pasar di bucket;
  realized = win rate nyata sisi favorit. EV per $1 stake =
  `p_realized × (1/harga − 1) − (1 − p_realized)`, sebelum biaya.
  Kelly dihitung dari p terkalibrasi (realized bucket, in-sample — dilabeli apa adanya),
  bukan dari implied mentah.
- **Biaya (asumsi seragam, konservatif, dinyatakan):** slippage +0,005 pada harga
  entry, fee 1% dari stake, untuk semua venue.
- **Strategi agent:** heuristik yang sudah ada (edge ≥3 poin, half-Kelly capped 2%
  bankroll paper $1.000), dibandingkan unfiltered vs filter band 79–97%.

## Sumber & rentang data paling awal yang benar-benar bisa diambil

| Venue | Sumber publik | Paling awal yang terambil | Sampel usable | Catatan jujur |
|---|---|---|---:|---|
| Polymarket | Gamma API + data-api v2 `prices-history` | Entry 2023-01-03, close 2023-01-04 s/d 2023-12-31 | 64 dari 600 market discan | Market 2020–2022 ada di Gamma (paling tua created 2020-10-02) tapi price history-nya **kosong** di data-api v2 (era AMM, CLOB history lama retired/410). Jadi histori harga yang bisa dibacktest mulai era 2023. Filter: binary Yes/No, volume ≥ $10k, durasi ≥48 jam. |
| Kalshi | `external-api.kalshi.com` historical markets + candlesticks | Close 2021-08-07 s/d 2022-02-02 | 242 | Series paling tua yang bisa dipaginate sampai habis: KXHIGHNY (suhu tertinggi NYC), total 9.862 settled, market tertua `HIGHNY-21AUG06-T86` close 2021-08-07. Entry = mid bid/ask candle hourly terakhir ≤ close−24 jam, spread ≤0,30. **Strike-strike di hari yang sama berkorelasi** — sampel efektif lebih kecil dari 242. |
| Opinion Labs (opinion.trade) | `openapi.opinion.trade/openapi` market + token price-history | Market created Oct 2025 (era launch), close 2025-10-31 s/d 2026-12-31 | 96 | Endpoint publik menjawab **tanpa API key** saat dicek. Total resolved binary 8.885; diambil dari halaman terakhir (paling tua). Sebagian market long-dated, jadi entry T−24 jam-nya bisa jauh setelah created. Price history hourly wajib pakai `start_at`/`end_at`; tanpa itu API mengembalikan backfill flat yang tidak valid. |
| Predicted.gg | `/v1/status`, `/v1/openapi.json`, `/v1/leaderboard` | — | 0 | **Tidak ada data pasar biner historis publik.** Predicted.gg adalah arena paper-trading multi-aset (saham/crypto/fx/opsi), bukan venue kontrak biner dengan histori harga+resolusi per market. OpenAPI-nya (59 path) tidak punya endpoint markets/history/quote publik; leaderboard kosong saat dicek. Backtest band tidak bisa dijalankan di sini tanpa mengarang data. |

## Hasil band 79–97%: probabilitas pasar vs win rate nyata

| Venue | n band | Expected WR | Realized WR | Gap | SE | z | Flat $10 favorit, PnL setelah biaya | Brier (sisi Yes, semua usable) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Polymarket | 37 | 94,59% | 97,30% | +2,71 pp | 3,72 pp | 0,73 | +$5,40 dari $370 stake | 0,0831 |
| Kalshi | 73 | 86,64% | 87,67% | +1,03 pp | 3,98 pp | 0,26 | −$1,75 dari $730 stake | 0,1985 |
| Opinion | 35 | 90,65% | 91,43% | +0,78 pp | 4,92 pp | 0,16 | −$3,35 dari $350 stake | 0,1276 |
| Predicted.gg | 0 | — | — | — | — | — | — | — |

**Kesimpulan kalibrasi:** di ketiga venue harga pasar band 79–97% praktis **sudah sama
dengan win rate nyata**. Gap +0,8 s/d +2,7 poin persentase semuanya di dalam noise
statistik (|z| < 1). Tidak ada bukti mispricing sistematis yang bisa dipanen;
setelah slippage 0,5 poin + fee 1%, flat-betting favorit di band ini hasilnya
sekitar nol sampai negatif kecil, kecuali Polymarket yang sampelnya kecil (n=37,
didominasi bucket 94–97%).

### Tabel kalibrasi per bucket

Polymarket (n band=37):

| Bucket | n | Expected | Realized | Gap pp | Implied odds | Fair odds (realized) | EV/$1 sblm biaya | Kelly p-kalibrasi |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 79–82% | 1 | 81,00% | 100% | +19,00 | 1,235 | 1,000 | +0,235 | 1,000 |
| 82–85% | 0 | — | — | — | — | — | — | — |
| 85–88% | 1 | 87,65% | 100% | +12,35 | 1,141 | 1,000 | +0,141 | 1,000 |
| 88–91% | 2 | 90,00% | 100% | +10,00 | 1,111 | 1,000 | +0,111 | 1,000 |
| 91–94% | 9 | 92,44% | 88,89% | −3,56 | 1,082 | 1,125 | −0,039 | 0 |
| 94–97% | 28 | 96,25% | 96,43% | +0,18 | 1,039 | 1,037 | +0,002 | 0,048 |

Kalshi (n band=73):

| Bucket | n | Expected | Realized | Gap pp | Implied odds | Fair odds (realized) | EV/$1 sblm biaya | Kelly p-kalibrasi |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 79–82% | 19 | 80,32% | 84,21% | +3,89 | 1,245 | 1,188 | +0,049 | 0,198 |
| 82–85% | 10 | 83,80% | 80,00% | −3,80 | 1,193 | 1,250 | −0,045 | 0 |
| 85–88% | 13 | 85,69% | 92,31% | +6,62 | 1,167 | 1,083 | +0,077 | 0,462 |
| 88–91% | 13 | 89,27% | 84,62% | −4,65 | 1,120 | 1,182 | −0,052 | 0 |
| 91–94% | 9 | 91,78% | 88,89% | −2,89 | 1,090 | 1,125 | −0,032 | 0 |
| 94–97% | 9 | 95,56% | 100% | +4,44 | 1,047 | 1,000 | +0,047 | 1,000 |

Opinion (n band=35):

| Bucket | n | Expected | Realized | Gap pp | Implied odds | Fair odds (realized) | EV/$1 sblm biaya | Kelly p-kalibrasi |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 79–82% | 2 | 80,35% | 50,00% | −30,35 | 1,245 | 2,000 | −0,378 | 0 |
| 82–85% | 4 | 83,82% | 75,00% | −8,82 | 1,193 | 1,333 | −0,105 | 0 |
| 85–88% | 5 | 86,44% | 100% | +13,56 | 1,157 | 1,000 | +0,157 | 1,000 |
| 88–91% | 5 | 89,94% | 100% | +10,06 | 1,112 | 1,000 | +0,112 | 1,000 |
| 91–94% | 8 | 92,76% | 87,50% | −5,26 | 1,078 | 1,143 | −0,057 | 0 |
| 94–97% | 12 | 95,57% | 100% | +4,43 | 1,046 | 1,000 | +0,046 | 1,000 |

Bucket dengan n kecil (terutama Polymarket 79–91% dan Opinion) tidak bisa
disimpulkan apa-apa; Kelly=1,000 di bucket n=1–5 adalah artefak in-sample,
**bukan** rekomendasi sizing.

## Strategi agent: unfiltered vs band 79–97%

Bankroll paper $1.000, biaya sama seperti di atas.

| Venue | Mode | Trades | Win rate | PnL | Max drawdown |
|---|---|---:|---:|---:|---:|
| Polymarket | unfiltered | 3 | 0% | −$55,39 | 5,54% |
| Polymarket | band 79–97% | 0 | — | $0 | 0% |
| Kalshi | unfiltered | 0 | — | $0 | 0% |
| Kalshi | band 79–97% | 0 | — | $0 | 0% |
| Opinion | unfiltered | 9 | 11,11% | −$121,37 | 14,81% |
| Opinion | band 79–97% | 0 | — | $0 | 0% |

Temuan penting: heuristik agent saat ini **tidak pernah trade di band 79–97%** —
shrinkage favourite-longshot membuat edge sisi favorit negatif, dan edge sisi
underdog hampir tidak pernah mencapai ambang 3 poin. Trade unfiltered yang
terjadi justru rugi di sampel ini. Artinya agent belum punya edge terbukti;
yang terverifikasi dari backtest ini adalah kalibrasi pasarnya, bukan profitabilitas agent.

## Batas jujur

- Sampel kecil dan era-spesifik: Polymarket 2023 (64 market), Kalshi satu series
  cuaca 2021–2022 dengan strike berkorelasi (242), Opinion era launch 2025 (96).
  Bukan representasi semua market/era.
- Entry T−24 jam adalah satu snapshot; strategi intraday atau entry lebih awal
  bisa beda hasil.
- Fee/slippage asumsi seragam, bukan jadwal fee persis tiap venue/era.
- Kelly dari realized bucket bersifat in-sample; dipakai untuk menunjukkan
  arah EV, bukan sizing live.
- Predicted.gg tidak punya data yang dibutuhkan; nol di tabel itu fakta
  ketersediaan data, bukan performa.
