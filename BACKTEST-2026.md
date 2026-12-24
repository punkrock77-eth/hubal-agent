# Backtest Hubal Agent — data live 2026, semua venue, band 79–97%

Paper only. Tidak ada uang asli, wallet, atau order. Dijalankan
24 Dec 2026 dengan `backtest_2026.py`, baris predict.fun ditambah
24 Dec 2026 dengan `backtest_predict_fun.py` setelah API key gratis
developer console terhubung (read-only market data); cache mentah di
`data/backtest_2026_cache.json`, hasil mesin di `data/backtest_2026_results.json`.
File ini terpisah dari `BACKTEST-REAL.md` (sampel histori paling awal tiap
venue) dan tidak menimpanya.

## Metodologi (seragam)

- **Entry snapshot:** harga publik terakhir pada atau sebelum **close − 24 jam**,
  dan titik harga itu wajib **fresh**: tidak lebih dari 72 jam sebelum close.
  (Run pertama tanpa syarat fresh dibuang: titik harga Polymarket bisa basi
  berbulan-bulan karena history ter-downsample, median lag 168 jam.)
- **Band 79–97%:** probabilitas sisi favorit `max(p, 1−p)` di rentang 0,79–0,97.
- **Kalibrasi:** expected win rate = rata-rata probabilitas pasar;
  realized = win rate nyata sisi favorit. EV per $1 stake =
  `p_realized × (1/harga − 1) − (1 − p_realized)`, sebelum biaya.
  Kelly dihitung dari p terkalibrasi (realized bucket, in-sample — dilabeli
  apa adanya), bukan dari implied mentah.
- **Biaya (asumsi seragam, konservatif, dinyatakan):** slippage +0,005 pada
  harga entry, fee 1% dari stake, untuk semua venue.
- **Strategi agent:** heuristik yang sudah ada (edge ≥3 poin, half-Kelly
  capped 2% bankroll paper $1.000), unfiltered vs filter band 79–97%.

## Sampel 2026 per venue (bias dinyatakan)

| Venue | Sumber publik | Sampling | Usable | Rentang close usable | Catatan jujur |
|---|---|---|---:|---|---|
| Polymarket | Gamma API + data-api v2 `prices-history` (fidelity 60) | Per bulan 2026, market closed binary teratas volume (`order=volumeNum`), maks 20 usable/bulan, volume ≥ $10k, durasi ≥48 jam, 818 kandidat discan | 226 | 2026-01-01 s/d 2026-12-09 | **Bias market likuid/besar**: yang terambil dominan event geopolitik volume raksasa. Desember cuma 6 usable (banyak market top-volume belum resolved / snapshot tidak fresh). |
| Kalshi | `external-api.kalshi.com` historical markets + candlesticks | Series KXHIGHNY (suhu NYC, sama dengan run histori-awal biar comparable), 1.848 settled close 2026, 320 kandidat disampel merata sepanjang tahun | 238 | 2026-01-01 s/d 2026-10-31 | Strike hari yang sama **berkorelasi**, sampel efektif lebih kecil. Kandidat Nov–Des tidak menghasilkan entry usable dari historical candlesticks saat run, jadi usable berhenti di Oktober. |
| Opinion Labs | `openapi.opinion.trade/openapi` market + token price-history | 112 halaman resolved binary disampel merata dari total 8.885, cutoff 2026, durasi ≥48 jam, 109 kandidat | 98 | 2026-01-01 s/d 2026-05-02 | Market durasi ≥48 jam yang lolos filter terkonsentrasi Jan–Mei 2026; market Opinion sesudahnya kebanyakan durasi pendek. Ada sub-market judul sama yang berkorelasi. Titik harga future-dated (backfill) dibuang. |
| predict.fun | `api.predict.fun/v1/markets` + timeseries `metric=chance` + status-logs, API key gratis developer console, dicek 24 Dec 2026 | DEFAULT RESOLVED sort volume total desc, 15 halaman pertama (1.496 resolved 2026), maks 20 usable/bulan by volume, durasi ≥48 jam, Yes/No payout bersih, 655 kandidat discan buat entry | 240 | 2026-01-01 s/d 2026-12-20 | **Bias market likuid**: banyak market DEFAULT top-volume adalah sub-market neg-risk satu kategori (mis. strike harga, tim juara) yang **berkorelasi**. API tidak punya field close trading, close diproksi timestamp `PRICE_PROPOSED` dari status-logs. Chance timeseries adalah % Yes. |

## Hasil band 79–97%: probabilitas pasar vs win rate nyata (2026)

| Venue | n band | Expected WR | Realized WR | Gap | SE | z | Flat $10 favorit, PnL setelah biaya | Brier (sisi Yes, semua usable) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|

| Polymarket | 51 | 89,95% | 74,51% | -15,44 pp | 4,21 pp | -3,67 | $-95,51 dari $510 stake | 0,1881 |
| Kalshi | 90 | 89,64% | 94,44% | 4,80 pp | 3,21 pp | 1,49 | $37,36 dari $900 stake | 0,1444 |
| Opinion Labs | 33 | 88,30% | 90,91% | 2,61 pp | 5,60 pp | 0,47 | $4,64 dari $330 stake | 0,1867 |
| predict.fun | 187 | 93,95% | 96,79% | 2,84 pp | 1,74 pp | 1,63 | $27,91 dari $1.870 stake | 0,0653 |

**Bacaan jujur:**

- **Polymarket 2026 (sampel top-volume): favorit band 79–97% kemahalan.**
  Expected 89,95%, realized cuma 74,51% (n=51, gap −15,44 pp, z=−3,67).
  Flat $10 favorit rugi −$95,51 dari $510 stake setelah biaya. Ini sampel
  market besar geopolitik (mis. operasi anti-kartel, shutdown, strike Iran)
  yang favorit 90%+ sehari sebelum close masih sering flip. Bukan bukti
  semua market Polymarket mispriced — bias sampling-nya dinyatakan di atas —
  tapi di sampel ini membeli favorit band ini jelas EV negatif.
- **Kalshi KXHIGHNY 2026: harga praktis terkalibrasi, sedikit murah.**
  Expected 89,64%, realized 94,44% (n=90, gap +4,80 pp, z=1,49, masih dalam
  noise). Flat favorit +$37,36 dari $900 setelah biaya. Strike berkorelasi
  membuat z sebenarnya lebih kecil dari angka nominal.
- **Opinion Jan–Mei 2026: terkalibrasi dalam noise.** Expected 88,30%,
  realized 90,91% (n=33, gap +2,61 pp, z=0,47). Flat favorit +$4,64 dari $330.
- **predict.fun 2026 (sampel top-volume DEFAULT): favorit band 79–97%
  sedikit murah, dalam noise.** Expected 93,95%, realized 96,79% (n=187,
  gap +2,84 pp, z=1,63). Flat $10 favorit +$27,91 dari $1.870 setelah
  biaya. Tapi 130 dari 187 titik band ada di bucket 94–97% dan 139 dari
  187 favoritnya sisi No, dominan sub-market neg-risk berkorelasi, jadi
  sampel efektif jauh lebih kecil dan z nominal terlalu optimistis. EV
  bucket terbesar (94–97%) +0,0292 per $1 sebelum biaya, Kelly kalibrasi
  in-sample 0,786 bukan rekomendasi sizing.
- Dibanding run histori-awal (`BACKTEST-REAL.md`, gap +0,8 s/d +2,7 pp semua
  dalam noise), sampel 2026 menunjukkan kalibrasi band ini **tergantung
  venue dan jenis market**, bukan hukum universal. Tidak ada mispricing
  sistematis yang konsisten arahnya di keempat venue.

### Tabel kalibrasi per bucket


Polymarket (n band=51):

| Bucket | n | Expected | Realized | Gap pp | Implied odds | Fair odds (realized) | EV/$1 sblm biaya | Kelly p-kalibrasi |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 5 | 79,90% | 60,00% | -19,90 | 1,252 | 1,667 | -0,2491 | 0,000 |
| 82%-85% | 6 | 83,53% | 50,00% | -33,53 | 1,197 | 2,000 | -0,4014 | 0,000 |
| 85%-88% | 5 | 86,28% | 100,00% | 13,72 | 1,159 | 1,000 | 0,1590 | 1,000 |
| 88%-91% | 10 | 89,70% | 70,00% | -19,70 | 1,115 | 1,429 | -0,2196 | 0,000 |
| 91%-94% | 8 | 92,13% | 87,50% | -4,63 | 1,085 | 1,143 | -0,0503 | 0,000 |
| 94%-97% | 17 | 95,36% | 76,47% | -18,89 | 1,049 | 1,308 | -0,1981 | 0,000 |

Kalshi (n band=90):

| Bucket | n | Expected | Realized | Gap pp | Implied odds | Fair odds (realized) | EV/$1 sblm biaya | Kelly p-kalibrasi |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 9 | 80,33% | 100,00% | 19,67 | 1,245 | 1,000 | 0,2448 | 1,000 |
| 82%-85% | 9 | 84,00% | 100,00% | 16,00 | 1,190 | 1,000 | 0,1905 | 1,000 |
| 85%-88% | 19 | 86,76% | 89,47% | 2,71 | 1,153 | 1,118 | 0,0312 | 0,205 |
| 88%-91% | 12 | 89,37% | 83,33% | -6,04 | 1,119 | 1,200 | -0,0676 | 0,000 |
| 91%-94% | 18 | 92,36% | 100,00% | 7,64 | 1,083 | 1,000 | 0,0827 | 1,000 |
| 94%-97% | 24 | 95,81% | 95,83% | 0,02 | 1,044 | 1,043 | 0,0002 | 0,005 |

Opinion Labs (n band=33):

| Bucket | n | Expected | Realized | Gap pp | Implied odds | Fair odds (realized) | EV/$1 sblm biaya | Kelly p-kalibrasi |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 6 | 80,25% | 100,00% | 19,75 | 1,246 | 1,000 | 0,2461 | 1,000 |
| 82%-85% | 9 | 83,50% | 66,67% | -16,83 | 1,198 | 1,500 | -0,2016 | 0,000 |
| 85%-88% | 0 | — | — | — | — | — | — | — |
| 88%-91% | 0 | — | — | — | — | — | — | — |
| 91%-94% | 9 | 92,23% | 100,00% | 7,77 | 1,084 | 1,000 | 0,0842 | 1,000 |
| 94%-97% | 9 | 94,53% | 100,00% | 5,47 | 1,058 | 1,000 | 0,0578 | 1,000 |

predict.fun (n band=187):

| Bucket | n | Expected | Realized | Gap pp | Implied odds | Fair odds (realized) | EV/$1 sblm biaya | Kelly p-kalibrasi |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 79%-82% | 6 | 81,00% | 100,00% | 19,00 | 1,235 | 1,000 | 0,2346 | 1,000 |
| 82%-85% | 9 | 82,88% | 66,67% | -16,21 | 1,207 | 1,500 | -0,1956 | 0,000 |
| 85%-88% | 12 | 86,38% | 100,00% | 13,62 | 1,158 | 1,000 | 0,1577 | 1,000 |
| 88%-91% | 8 | 89,38% | 100,00% | 10,62 | 1,119 | 1,000 | 0,1189 | 1,000 |
| 91%-94% | 31 | 92,71% | 90,32% | -2,38 | 1,079 | 1,107 | -0,0257 | 0,000 |
| 94%-97% | 130 | 96,41% | 99,23% | 2,82 | 1,037 | 1,008 | 0,0292 | 0,786 |

Bucket n kecil tidak bisa disimpulkan sendiri-sendiri; Kelly=1,000 di bucket
n kecil adalah artefak in-sample, **bukan** rekomendasi sizing.

## Strategi agent di data 2026: unfiltered vs band 79–97%

Bankroll paper $1.000, biaya sama seperti di atas.

| Venue | Mode | Trades | Win rate | PnL | Max drawdown |
|---|---|---:|---:|---:|---:|
| Polymarket | unfiltered | 6 | 16,67% | $-30,75 | 9,65% |
| Polymarket | band 79–97% | 0 | — | $0,00 | 0,00% |
| Kalshi | unfiltered | 0 | — | $0,00 | 0,00% |
| Kalshi | band 79–97% | 0 | — | $0,00 | 0,00% |
| Opinion Labs | unfiltered | 6 | 50,00% | $31,87 | 5,94% |
| Opinion Labs | band 79–97% | 0 | — | $0,00 | 0,00% |
| predict.fun | unfiltered | 4 | 50,00% | $84,15 | 3,60% |
| predict.fun | band 79–97% | 0 | — | $0,00 | 0,00% |

Sama seperti run histori-awal: heuristik agent **tidak pernah trade di band
79–97%** di venue mana pun (shrinkage favourite-longshot membuat edge favorit
negatif). Trade unfiltered 2026 hasilnya campur dan sampelnya kecil
(Polymarket 6 trade −$30,75; Opinion 6 trade +$31,87; predict.fun 4 trade +$84,15; Kalshi 0 trade).
**Edge agent belum terbukti.** Yang terverifikasi dari backtest ini adalah
kalibrasi harga pasar per venue di 2026, bukan profitabilitas agent.

## Batas jujur

- Sampel bukan sensus: Polymarket bias top-volume per bulan, Kalshi satu
  series cuaca dengan strike berkorelasi dan usable berhenti Oktober,
  Opinion terkonsentrasi Jan–Mei dan ada sub-market berkorelasi.
- Entry T−24 jam satu snapshot fresh (≤72 jam); entry lebih awal/intraday
  bisa beda hasil.
- Fee/slippage asumsi seragam, bukan jadwal fee persis tiap venue.
- Kelly dari realized bucket bersifat in-sample; untuk menunjukkan arah EV,
  bukan sizing live.
- predict.fun sampelnya top-volume DEFAULT dengan sub-market neg-risk
  berkorelasi dan close diproksi `PRICE_PROPOSED`; bukan sensus venue,
  dan variant pendek (crypto up/down, sports) tidak ikut.

