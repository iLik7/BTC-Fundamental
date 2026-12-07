# BTC-Fundamental

Hub dashboard BTC (satu halaman, 6 tab): **Fuel Gauge**, **Time Matrix 2027**, **500-Day Simulator**, **SPX Tracker**, **News**, **BTC x Quantum Compute**.

- `index.html` — hasil build, ini yang di-hosting (statis, tanpa server).
- `src/` — file sumber tiap tool. Edit di sini, lalu `python3 build.py` untuk membangun ulang `index.html`.
- `app.py` — versi Streamlit lama (tidak dipakai oleh hosting statis).

## Hosting (GitHub Pages)
Settings → Pages → Source: *Deploy from a branch* → Branch: `main` / `(root)`. Situs: `https://ilik7.github.io/BTC-Fundamental/`

Tab bisa dibuka langsung: `#fuel`, `#matrix`, `#sim`, `#spx`, `#news`, `#quantum`.
Data live (OKX/Bybit/Hyperliquid/Binance, CoinGecko, alternative.me) di-fetch dari browser, jadi harus dibuka lewat browser biasa.

## Tab News
- `news/sources.json` — daftar feed RSS + akun CT watchlist. Edit di sini buat nambah/hapus sumber.
- `news/fetch_news.py` — dijalankan GitHub Action `.github/workflows/news.yml` tiap ±20 menit, hasilnya `news.json` di branch `news-data` (di-force-push, jadi history `main` ga numpuk).
- Tiap berita dikasih koin (fokus BTC, ETH, SOL, HYPE, SPX6900, koin lain tetap ikut) + sentimen bull/bear dari kata kunci judul. Tab News nampilin kartu sentimen 24 jam per koin + "lagi rame".
- Halaman baca `https://raw.githubusercontent.com/iLik7/BTC-Fundamental/news-data/news.json`.
- Feed X langsung: dicoba lewat mirror Nitter (gratis, sering mati). X API resmi bayar per post.

## Tab BTC x Quantum Compute
- `src/quantum.html` — portal edukasi awam: Bitcoin 101, ruang kunci, demo algoritma Shor di kurva eliptik mainan, mining & Grover, mitos vs fakta. Jalan offline, tanpa API.
- Tambah materi baru: bikin `<section>` baru di file itu + tombolnya di `<nav class="nav">`.
