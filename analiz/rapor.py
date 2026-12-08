"""Analiz sonuçlarından tek dosyalık HTML rapor üretir.

Sunucunun CSP'si dış kaynağa izin vermez: CSS, SVG grafikler ve küçük JS (sekmeler, ipucu) satır içidir.
Müşteri yorumları gibi dışarıdan gelen metinler her zaman kaçışlanır.
"""
from __future__ import annotations

import html
import json
import math
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

import hesap
from hesap import AY, AY_UZUN, TY, YS, etiket


# ---------------------------------------------------------------- biçimleme

class Ham(str):
    """Kaçışlanmayacak (bizim ürettiğimiz) HTML parçası."""


def e(x) -> str:
    return x if isinstance(x, Ham) else html.escape(str(x), quote=True)


def _bos(x) -> bool:
    return x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))) or x is pd.NaT


def sayi(x, ondalik=0) -> str:
    if _bos(x):
        return "—"
    s = f"{float(x):,.{ondalik}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def tl(x, ondalik=0) -> str:
    s = sayi(x, ondalik)
    return s if s == "—" else s + " TL"


def yuzde(x, ondalik=1) -> str:
    return "—" if _bos(x) else "%" + sayi(x * 100, ondalik)


def gun(d) -> str:
    return "—" if _bos(d) or d is None else f"{d.day} {AY[d.month - 1]}"


def zaman(t) -> str:
    return "—" if t is None or pd.isna(t) else pd.Timestamp(t).strftime("%d.%m.%Y %H:%M")


def oran(a, b):
    return a / b if b else np.nan


def degisim(yeni, eski) -> str:
    if _bos(yeni) or _bos(eski) or not eski:
        return ""
    d = yeni / eski - 1
    ok = "▲" if d > 0.005 else "▼" if d < -0.005 else "■"
    return f"{ok} {yuzde(abs(d), 0)}"


def tablo(basliklar, satirlar, sag=None, sinif="", alt=None) -> str:
    """sag: sağa yaslanacak sütun numaraları (sayılar). alt: toplam satırı."""
    sag = set(sag or [])
    h = ['<div class="tablo-kap"><table class="%s"><thead><tr>' % sinif]
    h += [f'<th class="{"r" if i in sag else ""}">{e(b)}</th>' for i, b in enumerate(basliklar)]
    h.append("</tr></thead><tbody>")
    for s in satirlar:
        h.append("<tr>" + "".join(f'<td class="{"r" if i in sag else ""}">{e(c)}</td>' for i, c in enumerate(s)) + "</tr>")
    h.append("</tbody>")
    if alt:
        h.append("<tfoot><tr>" + "".join(f'<td class="{"r" if i in sag else ""}">{e(c)}</td>' for i, c in enumerate(alt)) + "</tr></tfoot>")
    h.append("</table></div>")
    return "".join(h)


def rozet(durum: str) -> Ham:
    d = durum.lower()
    if d in ("tuttu", "tutuyor"):
        return Ham(f'<span class="rozet iyi">✓ {e(durum)}</span>')
    if "trendyol karşıladı" in d:  # bedelin bir bölümünü/tamamını Trendyol üstlendi: hata değil, bilgi
        return Ham(f'<span class="rozet notr">i {e(durum)}</span>')
    if "kapsamıyor" in d or d in ("harcama yok", "—"):
        return Ham(f'<span class="rozet notr">{e(durum)}</span>')
    if "yok" in d or "fark" in d or "bulunamadı" in d or "tutmuyor" in d or "faturadan fazla" in d:
        return Ham(f'<span class="rozet kotu">✕ {e(durum)}</span>')
    return Ham(f'<span class="rozet dikkat">! {e(durum)}</span>')


SEVIYE = {"hata": ("kotu", "✕", "Hata"), "uyari": ("dikkat", "!", "Uyarı"), "bilgi": ("notr", "i", "Bilgi")}


def uyari_listesi(uyarilar) -> str:
    if not uyarilar:
        return '<p class="tamam">✓ Kontrollerde sorun bulunmadı.</p>'
    sira = {"hata": 0, "uyari": 1, "bilgi": 2}
    h = ['<ul class="uyarilar">']
    for u in sorted(uyarilar, key=lambda u: sira[u.seviye]):
        s, i, ad = SEVIYE[u.seviye]
        h.append(f'<li class="{s}"><span class="ikon">{i}</span><b>{ad}:</b> {e(u.metin)}</li>')
    h.append("</ul>")
    return "".join(h)


def lejant(ogeler) -> str:
    return '<div class="lejant">' + "".join(
        f'<span><i style="background:var({r})"></i>{e(ad)}</span>' for ad, r in ogeler) + "</div>"


# ---------------------------------------------------------------- SVG grafikler

W, H = 720, 250
SOL, SAG, UST, ALT = 64, 96, 14, 34
DAR = 16  # doğrudan etiket olmayan grafiklerde sağ boşluk


def _guzel(maks: float):
    if not maks or maks <= 0 or _bos(maks):
        return 1.0, [0.0, 1.0]
    us = 10 ** math.floor(math.log10(maks))
    for c in (1, 2, 2.5, 5, 10):
        adim = c * us
        if maks / adim <= 5:
            break
    tepe = math.ceil(maks / adim - 1e-9) * adim
    return tepe, [i * adim for i in range(int(round(tepe / adim)) + 1)]


def _iskelet(etiketler, tepe, ticks, yfmt, w=W, h=H, sag=SAG, goster=None) -> list[str]:
    """goster: hangi x etiketlerinin yazılacağı (None: hepsi)."""
    ph = h - UST - ALT
    n = len(etiketler)
    gw = (w - SOL - sag) / max(n, 1)
    out = [f'<svg viewBox="0 0 {w} {h}" class="grafik" role="img">']
    for t in ticks:
        y = UST + ph * (1 - t / tepe)
        sinif = "taban" if t == 0 else "izgara"
        out.append(f'<line class="{sinif}" x1="{SOL}" x2="{w - sag}" y1="{y:.1f}" y2="{y:.1f}"/>')
        out.append(f'<text class="eksen" x="{SOL - 8}" y="{y + 4:.1f}" text-anchor="end">{e(yfmt(t))}</text>')
    for i, et in enumerate(etiketler):
        if et and (goster is None or goster[i]):
            x = SOL + gw * (i + 0.5)
            out.append(f'<text class="eksen" x="{x:.1f}" y="{h - 12}" text-anchor="middle">{e(et)}</text>')
    return out


def seyrek(n: int, adim: int) -> list[bool]:
    """İlk, son ve her `adim`'ıncı etiket görünsün."""
    return [i == 0 or i == n - 1 or (i % adim == 0 and n - 1 - i >= adim / 2) for i in range(n)]


def cizgi_grafik(etiketler, seriler, yfmt, ipucu_fmt=None, w=W, h=H, etiketli=True, goster=None) -> str:
    """seriler: [(ad, değerler, renk_değişkeni)]. Eksik değerler çizgide boşluk bırakır.
    etiketli=False: tek seri, başlık seriyi adlandırır; çizginin ucuna ad yazılmaz."""
    ipucu_fmt = ipucu_fmt or yfmt
    hepsi = [v for _, d, _ in seriler for v in d if not _bos(v)]
    if not hepsi:
        return ""
    sag = SAG if etiketli else DAR
    tepe, ticks = _guzel(max(hepsi))
    ph = h - UST - ALT
    gw = (w - SOL - sag) / len(etiketler)
    x = lambda i: SOL + gw * (i + 0.5)  # noqa: E731
    y = lambda v: UST + ph * (1 - v / tepe)  # noqa: E731
    out = _iskelet(etiketler, tepe, ticks, yfmt, w, h, sag, goster)
    son_y = []
    for ad, deg, renk in seriler:
        parca, yol = [], []
        for i, v in enumerate(deg):
            if _bos(v):
                if parca:
                    yol.append(parca)
                parca = []
            else:
                parca.append(f"{x(i):.1f},{y(v):.1f}")
        if parca:
            yol.append(parca)
        for p in yol:
            out.append(f'<polyline class="cizgi" style="stroke:var({renk})" points="{" ".join(p)}"/>')
        for i, v in enumerate(deg):
            if not _bos(v):
                out.append(f'<circle class="nokta" style="fill:var({renk})" cx="{x(i):.1f}" cy="{y(v):.1f}" r="4"/>')
                out.append(f'<circle class="isabet" cx="{x(i):.1f}" cy="{y(v):.1f}" r="13" data-t="{e(etiketler[i])} · {e(ad)}: {e(ipucu_fmt(v))}"/>')
        son = [(i, v) for i, v in enumerate(deg) if not _bos(v)]
        if son and etiketli:
            i, v = son[-1]
            yy = y(v) + 4
            for o in son_y:
                if abs(o - yy) < 16:
                    yy = o + 16 if yy >= o else o - 16
            son_y.append(yy)
            out.append(f'<text class="dogrudan" x="{x(i) + 10:.1f}" y="{yy:.1f}">{e(ad)}</text>')
    out.append("</svg>")
    return "".join(out)


def _cubuk_yolu(x, y_ust, w, h, yuvarla=True) -> str:
    if h <= 0:
        return ""
    r = min(4, w / 2, h) if yuvarla else 0
    alt = y_ust + h
    if r <= 0:
        return f'M{x:.1f},{alt:.1f}V{y_ust:.1f}H{x + w:.1f}V{alt:.1f}Z'
    return (f'M{x:.1f},{alt:.1f}V{y_ust + r:.1f}Q{x:.1f},{y_ust:.1f} {x + r:.1f},{y_ust:.1f}'
            f'H{x + w - r:.1f}Q{x + w:.1f},{y_ust:.1f} {x + w:.1f},{y_ust + r:.1f}V{alt:.1f}Z')


def yigin_grafik(etiketler, katmanlar, yfmt, w=W, h=H, goster=None, ipucu_basi=None) -> str:
    """katmanlar: alttan üste [(ad, değerler, renk)]. Negatif değerler 0 çizilir, ipucunda gerçek değer görünür."""
    n = len(etiketler)
    ipucu_basi = ipucu_basi or etiketler
    toplam = [sum(max(0.0, k[1][i] or 0.0) for k in katmanlar) for i in range(n)]
    tepe, ticks = _guzel(max(toplam) if toplam else 0)
    ph = h - UST - ALT
    gw = (w - SOL - DAR) / max(n, 1)
    bw = min(44, gw * 0.62)
    out = _iskelet(etiketler, tepe, ticks, yfmt, w, h, DAR, goster)
    for i in range(n):
        x0 = SOL + gw * (i + 0.5) - bw / 2
        taban = UST + ph
        dolu = [(ad, max(0.0, d[i] or 0.0), d[i], r) for ad, d, r in katmanlar]
        dolu_var = [k for k in dolu if k[1] > 0]
        for j, (ad, v, gercek, renk) in enumerate(dolu_var):
            yh = ph * v / tepe
            ust = taban - yh
            bosluk = 2 if j < len(dolu_var) - 1 else 0
            yol = _cubuk_yolu(x0, ust + bosluk, bw, yh - bosluk, yuvarla=(j == len(dolu_var) - 1))
            pay = f" ({yuzde(oran(v, toplam[i]), 0)})" if toplam[i] else ""
            out.append(f'<path class="dilim" style="fill:var({renk})" d="{yol}" data-t="{e(ipucu_basi[i])} · {e(ad)}: {e(yfmt(gercek))}{pay}"/>')
            taban = ust
    out.append("</svg>")
    return "".join(out)


def cubuk_grafik(etiketler, degerler, renkler, yfmt, ipuclari, w=W, h=H, goster=None, zirve=False) -> str:
    """Tek sıra çubuk; her çubuğun rengi ayrı verilebilir (ör. reklam türü). zirve=True: en yüksek çubuğun değeri yazılır."""
    n = len(etiketler)
    tepe, ticks = _guzel(max([v for v in degerler if not _bos(v)] or [0]))
    ph = h - UST - ALT
    gw = (w - SOL - DAR) / max(n, 1)
    bw = max(2.0, gw - 2)
    out = _iskelet(etiketler, tepe, ticks, yfmt, w, h, DAR, goster)
    en = max(range(n), key=lambda i: -1 if _bos(degerler[i]) else degerler[i]) if n else None
    for i, v in enumerate(degerler):
        if _bos(v) or v <= 0:
            continue
        yh = ph * v / tepe
        x0 = SOL + gw * i + (gw - bw) / 2
        out.append(f'<path class="dilim" style="fill:var({renkler[i]})" d="{_cubuk_yolu(x0, UST + ph - yh, bw, yh)}" data-t="{e(ipuclari[i])}"/>')
        if zirve and i == en:
            out.append(f'<text class="zirve" x="{x0 + bw / 2:.1f}" y="{UST + ph - yh - 6:.1f}" text-anchor="middle">{e(yfmt(v))}</text>')
    out.append("</svg>")
    return "".join(out)


def yuzde_cubugu(katmanlar) -> str:
    """Tek yatay çubukta payların dağılımı: [(ad, tutar, renk)]. %5'ten geniş dilimin içine payı yazılır."""
    toplam = sum(max(0.0, v) for _, v, _ in katmanlar)
    if toplam <= 0:
        return ""
    h = ['<div class="yuzde-cubuk">']
    for ad, v, renk in katmanlar:
        if v <= 0:
            continue
        p = v / toplam
        yazi = yuzde(p, 0) if p >= 0.05 else ""
        yazi_rengi = "#0b0b0b" if renk == "--s4" else "#fff"  # sarı dolgu üstünde koyu yazı
        h.append(f'<span style="flex:{p:.5f} 1 0;background:var({renk});color:{yazi_rengi}" data-t="{e(ad)}: {e(tl(v))} ({e(yuzde(p))})">'
                 f'{e(yazi)}</span>')
    h.append("</div>")
    return "".join(h)


def grafik_kutu(baslik, aciklama, govde, lej="") -> str:
    if not govde:
        return ""
    alt = f"<span>{e(aciklama)}</span>" if aciklama else ""
    return f'<figure class="kart"><figcaption><b>{e(baslik)}</b>{alt}</figcaption>{lej}{govde}</figure>'


# ---------------------------------------------------------------- bölümler

PLATFORM_RENK = {TY: "--ty", YS: "--ys"}  # marka renkleri: Trendyol Go yeşil, Yemeksepeti fuşya
AY_YONELME = ["Ocak'a", "Şubat'a", "Mart'a", "Nisan'a", "Mayıs'a", "Haziran'a", "Temmuz'a", "Ağustos'a", "Eylül'e", "Ekim'e",
              "Kasım'a", "Aralık'a"]
KISA_GUN = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]


def _donem_et(r) -> str:
    return etiket(r["bas"], r["bit"])


def _ay_adi(ay) -> str:
    return f"{AY_UZUN[ay[1] - 1]} {ay[0]}"


def _ok(fark: float, iyi_yon: int, metin: str, sonek: str) -> str:
    """Değişim oku: yön iyiyse yeşil, kötüyse kırmızı (ok ve metinle birlikte; renk tek başına anlam taşımaz)."""
    if _bos(fark):
        return ""
    if abs(fark) < 1e-9:
        return f'<span class="degisim">■ değişmedi {e(sonek)}</span>'
    iyi = (fark > 0) == (iyi_yon > 0)
    return f'<span class="degisim {"iyi" if iyi else "kotu"}">{"▲" if fark > 0 else "▼"} {e(metin)} {e(sonek)}</span>'


def _ay_metrik(r) -> dict:
    g = r["gun"]
    return {"siparis": r["siparis"] / g, "brut": r["brut"] / g, "indirim": oran(r["kampanya"], r["brut"]),
            "komisyon": oran(r["komisyon"], r["brut"]), "reklam": r["reklam"], "kalan": r["kalan"] / g}


def ana_ay(a, m):
    """Raporun öne çıkardığı ay: son tam ay (yoksa son ay); önceki tam ay ve süren ay ile birlikte."""
    y = hesap.aylar(a, m)
    if y.empty:
        return None, None, None, y
    tam = y[y["tam"]]
    ana = tam.iloc[-1] if len(tam) else y.iloc[-1]
    i = int(ana.name)
    onceki = y.iloc[i - 1] if i > 0 else None
    suren = y.iloc[-1] if i < len(y) - 1 and not y.iloc[-1]["tam"] else None
    return ana, onceki, suren, y


def ay_kutulari(a, m) -> str:
    ana, onceki, suren, _ = ana_ay(a, m)
    if ana is None:
        return ""
    n, o = _ay_metrik(ana), (_ay_metrik(onceki) if onceki is not None else None)
    sonek = f"{AY_YONELME[onceki['ay'][1] - 1]} göre" if onceki is not None else ""

    def kutu(baslik, deger, fmt, fark_metni):
        return (f'<div class="kutu"><span class="etiket">{e(baslik)}</span><span class="deger">{e(fmt(deger))}</span>'
                f'{fark_metni}</div>')

    def yuzde_fark(k, yon):
        if o is None or not o[k]:
            return ""
        f = n[k] / o[k] - 1
        return _ok(f, yon, f"{'+' if f > 0 else '−'}{yuzde(abs(f))}", sonek)

    def puan_fark(k, yon):
        if o is None or _bos(o[k]):
            return ""
        f = (n[k] - o[k]) * 100
        return _ok(f, yon, f"{'+' if f > 0 else '−'}{sayi(abs(f), 1)} puan", sonek)

    def tl_fark(k, yon):
        if o is None:
            return ""
        f = n[k] - o[k]
        return _ok(f, yon, f"{'+' if f > 0 else '−'}{tl(abs(f))}", sonek)
    k = [kutu("Günlük sipariş", n["siparis"], lambda v: sayi(v, 1), yuzde_fark("siparis", 1)),
         kutu("Günlük brüt satış", n["brut"], tl, yuzde_fark("brut", 1)),
         kutu("İndirim oranı", n["indirim"], yuzde, puan_fark("indirim", -1)),
         kutu("Komisyon / brüt", n["komisyon"], yuzde, puan_fark("komisyon", -1)),
         kutu("Reklam", n["reklam"], tl, tl_fark("reklam", -1)),
         kutu("Günlük restorana kalan", n["kalan"], tl, yuzde_fark("kalan", 1))]
    baslik = _ay_adi(ana["ay"]) + ("" if ana["tam"] else f" ({gun(ana['bas'])}–{gun(ana['bit'])}, ay sürüyor)")
    h = [f'<h3 class="ay-basligi">{e(baslik)}</h3><div class="kutular alti">{"".join(k)}</div>']
    if suren is not None:
        s = _ay_metrik(suren)
        h.append(f'<p class="alt-baslik">{e(_ay_adi(suren["ay"]))}: {e(gun(suren["bas"]))}–{e(gun(suren["bit"]))} arası '
                 f'({int(suren["gun"])} gün, ay sürüyor): günde {e(sayi(s["siparis"], 1))} sipariş, indirim {e(yuzde(s["indirim"]))}, '
                 f'günlük restorana kalan {e(tl(s["kalan"]))}.</p>')
    h.append("<p class='not'>İndirim oranı: restoranın karşıladığı indirim ve kuponların brüt satışa oranı. Reklam: ayın reklam "
             "bedelinden restorana düşen kısım (Trendyol'un karşıladığı kısım hariç). Restorana kalan: komisyon, indirim, reklam ve vergi kesintilerinden sonra.</p>")
    return "".join(h)


DAGILIM = [("kalan", "Restorana kalan", "--s1"), ("kampanya", "İndirim ve kupon", "--s2"), ("komisyon", "Komisyon (KDV dahil)", "--s3"),
           ("reklam", "Reklam", "--s4"), ("diger_iade", "Vergi, iade ve diğer", "--s5")]


def brut_dagilimi(a, m) -> str:
    ana, _, _, _ = ana_ay(a, m)
    if ana is None or not ana["brut"]:
        return ""
    r = dict(ana)
    r["diger_iade"] = r["diger"] + r["iade"]
    kat = [(ad, r[k], renk) for k, ad, renk in DAGILIM]
    satir = [[ad, tl(v), yuzde(oran(v, ana["brut"]))] for ad, v, _ in kat]
    baslik = f"{m} · {_ay_adi(ana['ay'])}: aylık brüt satışın ({tl(ana['brut'])}) dağılımı"
    g = _ay_metrik(ana)
    alt = (f"İki platform birlikte, {sayi(ana['gun'])} günün toplamı: {sayi(ana['siparis'])} sipariş; günde ortalama "
           f"{sayi(g['siparis'], 1)} sipariş ve {tl(g['brut'])} brüt satış. Çubuğun tamamı brüt satış (menü fiyatıyla, indirimden önce).")
    return (f'<figure class="kart"><figcaption><b>{e(baslik)}</b><span>{e(alt)}</span></figcaption>'
            f'{yuzde_cubugu(kat)}{lejant([(ad, renk) for ad, _, renk in kat])}'
            + tablo(["Kalem", "Tutar", "Brütün payı"], satir, sag=[1, 2], sinif="dar") + "</figure>")


def odeme_bolumu(a, m) -> str:
    od = hesap.odeme_ozeti(a, m)
    if not od:
        kod = a.magaza_no.get(m, {}).get(YS, "")
        ek = f" (Yemeksepeti şube kodu: {kod})" if kod else ""
        return f"<p class='not'>{e(m)}{e(ek)} için henüz fatura, sipariş veya ödeme verisi yok. Raporlar yüklendikçe otomatik gösterilecektir.</p>"

    def kutu(baslik, deger, alt_not=""):
        return (f'<div class="kutu"><span class="etiket">{e(baslik)}</span>'
                f'<span class="deger kucuk">{e(deger)}</span>'
                f'{f"<span class=degisim>{e(alt_not)}</span>" if alt_not else ""}</div>')

    h = ["<h3>Ödemeler, stopaj ve beklenen hakediş</h3>"]
    if TY in od:
        t = od[TY]
        h.append("<h4>Trendyol Go cari hesap ve ödeme durumu</h4>")
        if t.get("ekstre_var"):
            kutular = [
                kutu("Net hakediş (ekstre)", tl(t["net_hakedis"], 2), f"{gun(t['ilk'])} – {gun(t['son'])}"),
                kutu("Bankaya ödenen", tl(t["odeme"], 2), f"{t['odeme_adet']} havale"),
                kutu("Beklenen / içerideki bakiye", tl(t["beklenen"], 2), "ekstre sonu itibarıyla"),
                kutu("%1 E-ticaret stopajı", tl(t["stopaj"], 2),
                     f"beyan: {tl(t['stopaj_beyan'], 2)}" if t["stopaj_beyan"] else "cari ekstreden"),
            ]
            if t["faturasiz_siparis"]:
                kutular.append(kutu("Faturasız güncel satış", tl(t["faturasiz_tutar"], 2), f"{t['faturasiz_siparis']} sipariş"))
            if not _bos(t["reklam_bakiye"]):
                kutular.append(kutu("Reklam cüzdanı farkı", tl(t["reklam_bakiye"], 2), "alınan − harcanan"))
            h.append(f'<div class="kutular">{"".join(kutular)}</div>')
            satir = [
                ["Brüt satış (Satış)", tl(t["satis"], 2)],
                ["İndirim ve kupon", tl(-t["indirim"], 2)],
                ["Komisyon ve kapıda ödeme faturaları", tl(-t["komisyon"], 2)],
                ["Reklam Bedeli (satın alınan bütçe)", tl(-t["reklam_bedeli"], 2)],
                ["E-ticaret Stopajı (%1)", tl(-t["stopaj"], 2)],
            ]
            if t["gelen_havale"] or t["diger_net"]:
                satir.append(["Gelen havale / diğer", tl(t["gelen_havale"] + t["diger_net"], 2)])
            satir.append([Ham("<b>Toplam net hakediş</b>"), Ham(f"<b>{e(tl(t['net_hakedis'], 2))}</b>")])
            satir.append(["Bankaya yapılan ödemeler", tl(-t["odeme"], 2)])
            satir.append([Ham("<b>Beklenen / içerideki bakiye</b>"), Ham(f"<b>{e(tl(t['beklenen'], 2))}</b>")])
            h.append(tablo(["Cari kalem", "Tutar"], satir, sag=[1], sinif="dar"))
            detay_parca = []
            odemeler = t["odemeler"]
            if len(odemeler):
                osatir = [[zaman(r.zaman), zaman(r.vade), r.odeme_no or "—", tl(r.borc, 2)] for r in odemeler.itertuples()]
                detay_parca.append(tablo(["İşlem zamanı", "Vade", "Ödeme no", "Tutar"], osatir, sag=[3]))
            st_df = t["stopaj_df"]
            if len(st_df):
                st_oz = st_df.groupby("beyan", as_index=False).agg(
                    kayit=("kayit", "size"), kdv_dahil=("kdv_dahil", "sum"), matrah=("matrah", "sum"), stopaj=("stopaj", "sum")
                )
                ssatir = [[r.beyan, sayi(r.kayit), tl(r.kdv_dahil, 2), tl(r.matrah, 2), tl(r.stopaj, 2)] for r in st_oz.itertuples()]
                detay_parca.append("<h4>Stopaj bildirimi (KDV hariç matrahın %1'i)</h4>" + tablo(
                    ["Beyan dönemi", "Satır", "Ürün tutarı (KDV dahil)", "Matrah (KDV hariç)", "Bildirilen stopaj"],
                    ssatir, sag=[1, 2, 3, 4],
                ))
            if detay_parca:
                h.append(f"<details><summary>Trendyol banka ödemelerini ({len(odemeler)}) ve stopaj dökümünü göster</summary>"
                         f"{''.join(detay_parca)}</details>")
        else:
            h.append(f"<p class='not'>Trendyol Cari Hesap Ekstresi yüklenmediği için bankaya yapılan ödemeler ve stopaj kesintisi "
                     f"bu mağazada takip edilemiyor (sipariş detaylarına göre reklam sonrası tahmini hakediş: <b>{e(tl(t['net_hakedis'], 2))}</b>).</p>")

    if YS in od:
        y = od[YS]
        h.append("<h4>Yemeksepeti fatura ve ödeme durumu</h4>")
        kutular = [
            kutu("Faturalanan net ödeme", tl(y["odenecek_toplam"], 2), f"{y['fatura_adet']} fatura (nakit sonrası)"),
            kutu("Bankaya yatan", tl(y["banka_odenen"], 2) if y["odeme_var"] else "—",
                 f"{y['odenen_adet']} / {y['fatura_adet']} fatura" if y["odeme_var"] else "ödeme raporu yok"),
            kutu("Ödeme bekleyen fatura", tl(y["odenmemis_tutar"], 2) if y["odeme_var"] else "—",
                 f"{y['odenmemis_adet']} adet" if y["odeme_var"] else "ödeme raporu yok"),
            kutu("Faturalanmamış alacak", tl(y["faturasiz_alacak"], 2), f"{y['faturasiz_adet']} güncel sipariş"),
            kutu("Toplam beklenen ödeme", tl(y["beklenen_toplam"] if y["odeme_var"] else y["faturasiz_alacak"], 2),
                 f"{y['son_fatura_bit'].strftime('%d.%m')} sonrası dahil" if y["son_fatura_bit"] else "faturasız tüm siparişler"),
        ]
        h.append(f'<div class="kutular">{"".join(kutular)}</div>')
        if y["odeme_var"] and len(y["odenmemis_df"]):
            usatir = [[etiket(r.bas, r.bit), r.fatura_no, tl(r.toplam_kazanc, 2), tl(abs(r.nakit), 2),
                       tl(r.toplam_odeme, 2), rozet("Ödeme bekliyor")] for r in y["odenmemis_df"].itertuples()]
            h.append("<p class='not'>Faturası kesilmiş ancak henüz Yemeksepeti ödeme listesine girmemiş dönemler:</p>"
                     + tablo(["Dönem", "Fatura no", "Toplam kazanç", "Elden nakit", "Ödenecek tutar", "Durum"], usatir, sag=[2, 3, 4]))
        if y["fatura_adet"] == 0 and y["faturasiz_adet"] > 0:
            h.append(f"<p class='not'>Bu şubede Yemeksepeti henüz fatura özeti ve ödeme kaydı üretmemiş. Faturalanabilir "
                     f"{y['faturasiz_adet']} siparişin brütü {e(tl(y['faturasiz_brut'], 2))}, elden tahsil edilen nakit "
                     f"{e(tl(y['faturasiz_nakit'], 2))}; kalan tahmini net alacak {e(tl(y['faturasiz_alacak'], 2))} "
                     f"(aşağıdaki formülle tutmayan siparişlerdeki eksik tutarlar ayrıca incelenmelidir).</p>")
        if y["odeme_var"] and not a.ys_odeme.empty:
            fat_set = set(a.ys_fatura[a.ys_fatura["magaza"] == m]["fatura_no"]) if not a.ys_fatura.empty else set()
            oy = a.ys_odeme[a.ys_odeme["faturalar"].map(lambda s: any(i.strip() in fat_set for i in str(s).split(",")))].sort_values("gun", ascending=False)
            if len(oy):
                osatir = [[gun(r.gun), r.odeme_no, sayi(r.siparis), r.faturalar, tl(r.tutar, 2)] for r in oy.head(30).itertuples()]
                h.append(f"<details><summary>Yemeksepeti ödeme geçmişini göster (son {min(30, len(oy))} / {len(oy)} ödeme)</summary>"
                         + tablo(["Ödeme tarihi", "Ödeme no", "Sipariş", "Bağlı faturalar", "Bankaya ödenen"], osatir, sag=[2, 4])
                         + "</details>")
    return "".join(h)


def bolum_fatura(a, m) -> str:
    od_html = odeme_bolumu(a, m)
    h = ['<h3>Trendyol Go</h3>']
    plat = hesap.platformlar(a, m)
    if TY in plat:
        k = hesap.ty_komisyon_kontrol(a, m, "ty_online")
        if not k.empty:
            satir = [[etiket(r.donem, min(hesap.donem_bit(r.donem), a.son)) if r.donem else "—", r.fatura_no or "—", zaman(r.fatura_tarihi),
                      tl(r.fatura, 2), tl(r.detay, 2), tl(r.fark, 2), rozet(r.durum)] for r in k.itertuples()]
            h.append("<h4>Haftalık komisyon faturaları</h4><p class='not'>Fatura listesindeki tutar, komisyon fatura detayındaki "
                     "satırların toplamıyla karşılaştırıldı.</p>")
            h.append(tablo(["Dönem", "Fatura no", "Fatura tarihi", "Fatura", "Detay toplamı", "Fark", "Durum"], satir, sag=[3, 4, 5],
                           alt=["Toplam", "", "", tl(k["fatura"].sum(), 2), tl(k["detay"].sum(), 2), "", ""]))
        k = hesap.ty_komisyon_kontrol(a, m, "ty_kapida")
        if not k.empty:
            iyi = (k["durum"] == "Tuttu").sum()
            h.append(f"<h4>Kapıda ödeme komisyon faturaları</h4><p class='not'>{len(k)} faturanın {iyi} tanesi detay dosyasıyla "
                     f"kuruşu kuruşuna tuttu. Toplam {tl(k['fatura'].sum(), 2)}.</p>")
            satir = [[etiket(r.donem, hesap.donem_bit(r.donem)) if r.donem else "—", r.fatura_no or "—", zaman(r.fatura_tarihi),
                      tl(r.fatura, 2), tl(r.detay, 2), rozet(r.durum)] for r in k.itertuples()]
            h.append("<details><summary>Faturaları göster</summary>" + tablo(
                ["Dönem", "Fatura no", "Fatura tarihi", "Fatura", "Detay", "Durum"], satir, sag=[3, 4]) + "</details>")
        sap = a.ty_satir_sapma
        if not sap.empty:
            x = sap[sap["magaza"] == m].assign(gun=lambda d: d["zaman"].dt.date)
            x = x[(x["gun"] >= a.bas) & (x["gun"] <= a.son)]
            if len(x):
                satir = [[zaman(r.zaman), r.siparis, r.urun[:60], sayi(r.oran, 1), tl(r.tutar, 2), tl(r.ty_hak, 2), tl(r.beklenen, 2)]
                         for r in x.head(30).itertuples()]
                h.append(f"<h4>Komisyon formülünden sapan satırlar ({len(x)})</h4>" + tablo(
                    ["Sipariş zamanı", "Sipariş", "Ürün", "Oran", "Tutar", "Kesilen", "Beklenen"], satir, sag=[3, 4, 5, 6]))
            else:
                h.append("<p class='not'>✓ Bütün satırlarda komisyon, tutar × komisyon oranına eşit (kuruş yuvarlaması dışında).</p>")
    rk = a.ty_reklam_kampanya
    if not rk.empty and (rk["magaza"] == m).any():
        x = rk[(rk["magaza"] == m) & (rk["son"] >= a.bas)]
        satir = [[r.kampanya, f"{gun(r.ilk)} – {gun(r.son)}", sayi(r.gun), tl(r.harcama, 2), tl(r.fatura, 2), int(r.fatura_adet),
                  tl(r.trendyol_payi, 2) if r.trendyol_payi else "—", tl(r.fark, 2), rozet(r.durum)] for r in x.itertuples()]
        h.append("<h4>Reklam Bedeli faturaları</h4><p class='not'>Her reklam kampanyasının harcaması (reklam raporu) ile restorana "
                 "kesilen Reklam Bedeli faturaları. Bazı kampanyalarda bedelin bir bölümünü ya da tamamını Trendyol karşılıyor; "
                 "bu kısım restorana faturalanmıyor ve raporda reklam maliyetine yazılmıyor. Günlük veya ön ödemeli bütçeli kampanyalarda "
                 "harcanmayan tutar iade faturası olarak kesilmez, Reklam Bakiyesi cüzdanında sonraki kampanyalar için kalır. Kampanyanın adı, "
                 "başladığı gün ve saattir (GGAASSDD).</p>")
        h.append(tablo(["Kampanya", "Tarih", "Reklam günü", "Harcama", "Restorana kesilen", "Fatura adedi", "Trendyol'un payı",
                        "Fatura − harcama", "Durum"], satir,
                       sag=[2, 3, 4, 5, 6, 7], alt=["Toplam", "", "", tl(x["harcama"].sum(), 2), tl(x["fatura"].sum(), 2),
                                                   int(x["fatura_adet"].sum()), tl(x["trendyol_payi"].sum(), 2),
                                                   tl(x["fatura"].sum() - x["harcama"].sum(), 2), ""]))
    if TY not in plat and (rk.empty or not (rk["magaza"] == m).any()):
        h = []
    if YS in plat:
        h.append("<h3>Yemeksepeti</h3>")
        k = hesap.ys_fatura_kontrol(a, m)
        if not k.empty:
            od = hesap.odeme_ozeti(a, m).get(YS, {})
            od_map = od.get("odenen_map", {})
            od_var = od.get("odeme_var", False)
            satir = []
            for r in k.itertuples():
                row = [etiket(r.bas, r.bit), r.fatura_no or "—", f"{sayi(r.siparis)} / {sayi(r.siparis_h)}", tl(r.brut, 2),
                       tl(r.komisyon, 2), tl(r.cpc, 2), tl(r.kazanc, 2), tl(r.kazanc_h, 2), tl(r.fark, 2), rozet(r.durum)]
                if od_var:
                    if not r.fatura_no:
                        row.append("—")
                    elif r.fatura_no in od_map:
                        row.append(rozet(f"Ödendi ({gun(od_map[r.fatura_no]['odeme_gun'])})"))
                    else:
                        row.append(rozet("Ödeme bekliyor"))
                satir.append(row)
            h.append("<p class='not'>Fatura özetindeki her kalem sipariş listesinden yeniden hesaplandı: sipariş sayısı, brüt satış, "
                     "komisyon, işletme indirim ve kuponu, tahsil edilen nakit. Toplam kazanç = siparişlerin tahmini kazancı − "
                     "CPC reklam bedeli ve KDV'si.</p>")
            basliklar = ["Dönem", "Fatura no", "Sipariş (fatura / liste)", "Brüt satış", "Komisyon", "CPC reklam", "Toplam kazanç",
                         "Hesaplanan", "Fark", "Durum"] + (["Ödeme"] if od_var else [])
            h.append(tablo(basliklar, satir, sag=[3, 4, 5, 6, 7, 8]))
        if not a.ys_sapma.empty:
            x = a.ys_sapma[a.ys_sapma["magaza"] == m]
            x = x[(x["gun"] >= a.bas) & (x["gun"] <= a.son)]
            if len(x):
                satir = [[zaman(r.zaman), r.siparis, r.odeme, tl(r.brut, 2), tl(r.kampanya, 2), tl(r.ham_kom, 2), tl(r.kalan, 2), r.neden]
                         for r in x.itertuples()]
                h.append(f"<h4>Formülle tutmayan siparişler ({len(x)})</h4>" + tablo(
                    ["Sipariş zamanı", "Sipariş", "Ödeme", "Ara toplam", "İndirim+kupon", "Komisyon", "Tahmini kazanç", "Neden"],
                    satir, sag=[3, 4, 5, 6]))
    return od_html + "".join(h)


TREND_SUTUN = ["Dönem", "Platform", "Sipariş", "Sipariş/gün", "Brüt satış", "Ort. sepet", "Kampanya", "Komisyon", "Reklam",
               "Vergi ve diğer", "Restorana kalan", "Kalan %"]


def _trend_satiri(et, r):
    return [et, r["platform"], sayi(r["siparis"]), sayi(oran(r["siparis"], r["gun"]), 1), tl(r["brut"]),
            tl(oran(r["brut"], r["siparis"])), tl(r["kampanya"]), tl(r["komisyon"]), tl(r["reklam"]) + (" *" if r["reklam_eksik"] else ""),
            tl(r["diger"] + r["iade"]), tl(r["kalan"]), yuzde(oran(r["kalan"], r["brut"]))]


def bolum_trend(a, m, t, tt) -> str:
    if t.empty:
        return "<p>Veri yok.</p>"
    et = [etiket(b, s) for b, s in zip(tt["bas"], tt["bit"])]
    n = len(et)
    h = [brut_dagilimi(a, m)]
    # dönem eğilimi: üç küçük grafik
    kucuk = [("Sipariş / gün", list(tt["siparis"] / tt["gun"]), lambda v: sayi(v, 0), lambda v: sayi(v, 1)),
             ("Restorana kalan / gün", list(tt["kalan"] / tt["gun"]), lambda v: tl(v), lambda v: tl(v)),
             ("İndirim oranı", [oran(k, b) * 100 if b else np.nan for k, b in zip(tt["kampanya"], tt["brut"])],
              lambda v: "%" + sayi(v, 0), lambda v: "%" + sayi(v, 1))]
    h.append('<h4>Dönem eğilimi</h4><p class="not">İki platform birlikte, fatura dönemi başına günlük ortalama. '
             'İndirim oranı: restoranın karşıladığı indirim ve kuponların brüt satışa oranı.</p><div class="ucluk">')
    for baslik, deg, fmt, ifmt in kucuk:
        h.append(grafik_kutu(baslik, "", cizgi_grafik(et, [(baslik, deg, "--s1")], fmt, ifmt, w=380, h=210, etiketli=False,
                                                     goster=seyrek(n, 3))))
    h.append("</div>")
    seriler = []
    eksen = tt[["bas", "bit"]]
    for p in hesap.platformlar(a, m):
        x = eksen.merge(t[t["platform"] == p][["bas", "bit", "siparis", "gun"]], on=["bas", "bit"], how="left")
        seriler.append((p, [np.nan if pd.isna(g) or not g else s / g for s, g in zip(x["siparis"], x["gun"])], PLATFORM_RENK[p]))
    h.append(grafik_kutu("Platforma göre günlük sipariş", "Fatura dönemi başına günlük ortalama; 2–3 günlük ay sonu dönemleri de karşılaştırılabilir.",
                         cizgi_grafik(et, seriler, lambda v: sayi(v, 0), lambda v: sayi(v, 1)),
                         lejant([(p, PLATFORM_RENK[p]) for p, _, _ in seriler])))
    katman = [(ad, list((tt["diger"] + tt["iade"] if k == "diger_iade" else tt[k]) / tt["gun"]), renk) for k, ad, renk in DAGILIM]
    h.append(grafik_kutu("Günlük brüt satış nereye gidiyor", "İki platform birlikte, dönem başına günlük ortalama TL. Çubuğun tamamı brüt satış.",
                         yigin_grafik(et, katman, lambda v: tl(v)), lejant([(k[0], k[2]) for k in katman])))
    satir = []
    for (b, s), x in t.groupby(["bas", "bit"], sort=True):
        for _, r in x.iterrows():
            satir.append(_trend_satiri(etiket(b, s), r))
        if len(x) > 1:
            r = tt[(tt["bas"] == b)].iloc[0]
            satir.append([Ham(f"<b>{e(etiket(b, s))}</b>"), Ham("<b>Toplam</b>")] + [Ham(f"<b>{e(c)}</b>") for c in _trend_satiri("", r)[2:]])
    h.append("<h4>Dönem dönem</h4>")
    h.append(tablo(TREND_SUTUN, satir, sag=list(range(2, 12))))
    ay = hesap.aylik(pd.concat([t, tt], ignore_index=True))
    if not ay.empty:
        satir = []
        ay = ay.assign(_sira=ay["platform"].map({TY: 0, YS: 1, "Toplam": 2})).sort_values(["ay", "_sira"])
        onceki = {}
        for _, r in ay.iterrows():
            yil, no = r["ay"]
            tam = r["bas"].day == 1 and r["bit"] >= hesap.ay_sonu(r["bas"])
            et_ay = f"{AY_UZUN[no - 1]} {yil}" + ("" if tam else f" ({gun(r['bas'])}–{gun(r['bit'])})")
            spd, ior = oran(r["siparis"], r["gun"]), oran(r["kampanya"], r["brut"])
            o = onceki.get(r["platform"])
            degis = degisim(spd, o[0]) if o else ""
            ifark = "" if not o or _bos(ior) or _bos(o[1]) else f"{'+' if ior >= o[1] else '−'}{sayi(abs(ior - o[1]) * 100, 1)} puan"
            satir_ = _trend_satiri(et_ay, r) + [degis or "—", ifark or "—"]
            if r["platform"] == "Toplam":
                satir_ = [Ham(f"<b>{e(c)}</b>") for c in satir_]
            satir.append(satir_)
            onceki[r["platform"]] = (spd, ior)
        h.append("<h4>Ay ay</h4>" + tablo(["Ay"] + TREND_SUTUN[1:] + ["Sipariş/gün değişimi", "İndirim oranı farkı"], satir,
                                          sag=list(range(2, 14))))
    if t["reklam_eksik"].any():
        h.append("<p class='not'>* Yemeksepeti fatura özeti olmayan dönemlerde CPC reklam bedeli bilinmiyor; reklam ve restorana kalan bu "
                 "dönemlerde CPC'siz.</p>")
    h.append("<p class='not'>Kampanya: restoranın karşıladığı indirim ve kuponlar. Komisyon KDV dahil. Reklam: Trendyol'da restorana "
             "kesilen Reklam Bedeli (harcamanın Trendyol'un karşıladığı kısmı hariç), Yemeksepeti'nde CPC bedeli + Joker reklam ücreti (KDV dahil). Vergi ve diğer: Yemeksepeti'nin online "
             "siparişlerde kestiği stopaj, iadeler ve formülle açıklanamayan farklar.</p>")
    h.append(ay_ayrintisi_html(a, m))
    return "".join(h)


def ay_ayrintisi_html(a, m) -> str:
    ana, _, _, _ = ana_ay(a, m)
    if ana is None:
        return ""
    d = hesap.ay_ayrintisi(a, m, ana["bas"], ana["bit"])
    plat = hesap.platformlar(a, m)
    h = [f"<h3>{e(_ay_adi(ana['ay']))} ayrıntısı</h3><div class='ikilik'>"]
    s = d["saat"]
    if not s.empty:
        saatler = list(range(int(s.index.min()), int(s.index.max()) + 1))
        s = s.reindex(saatler, fill_value=0)
        kat = [(p, list(s[p]), PLATFORM_RENK[p]) for p in plat if p in s]
        h.append(grafik_kutu("Saate göre sipariş", f"{_ay_adi(ana['ay'])} toplamı, siparişin verildiği saate göre.",
                             yigin_grafik([f"{x:02d}" for x in saatler], kat, lambda v: sayi(v), w=380, h=220,
                                          ipucu_basi=[f"{x:02d}:00–{x:02d}:59" for x in saatler]),
                             lejant([(p, PLATFORM_RENK[p]) for p, _, _ in kat])))
    hg = d["haftagunu"]
    if not hg.empty:
        kat = [(p, list(hg[p]), PLATFORM_RENK[p]) for p in plat if p in hg]
        h.append(grafik_kutu("Haftagününe göre günlük ortalama sipariş", "O aydaki aynı haftagünlerinin ortalaması.",
                             yigin_grafik(KISA_GUN, kat, lambda v: sayi(v, 1), w=380, h=220, ipucu_basi=hesap.GUNLER),
                             lejant([(p, PLATFORM_RENK[p]) for p, _, _ in kat])))
    h.append("</div>")
    p = d["platform"].dropna(how="all")
    if not p.empty:
        satir = []
        for ad, r in p.iterrows():
            satir.append([ad, sayi(r.siparis), tl(r.brut), tl(oran(r.brut, r.siparis)), yuzde(oran(r.kampanya, r.brut)),
                          yuzde(oran(r.komisyon, r.brut)), yuzde(oran(r.reklam, r.brut)), yuzde(oran(r.kalan, r.brut)),
                          tl(oran(r.kalan, r.siparis))])
        h.append("<h4>Platformlar</h4>" + tablo(["Platform", "Sipariş", "Brüt", "Ort. sepet", "İndirim oranı", "Komisyon / brüt (KDV dahil)",
                                                 "Reklam / brüt", "Kalan / brüt", "Sipariş başı kalan"], satir, sag=list(range(1, 9))))
    u = d.get("urun")
    if u is not None and not u.empty:
        for pl in plat:
            x = u[u["platform"] == pl].sort_values("ciro", ascending=False)
            if x.empty:
                continue
            top = x["ciro"].sum()
            satir = [[r.urun, sayi(r.adet), tl(r.ciro), tl(oran(r.ciro, r.adet)), yuzde(oran(r.ciro, top))] for r in x.head(15).itertuples()]
            h.append(f"<h4>En çok ciro yapan ürünler: {e(pl)}</h4>" + tablo(["Ürün", "Adet", "Ciro", "Ort. fiyat", "Pay"], satir,
                                                                           sag=[1, 2, 3, 4]))
        if YS in plat:
            h.append("<p class='not'>Ciro menü fiyatıyla (indirimden önce). Yemeksepeti porsiyon seçeneklerini (ör. “1 Porsiyon”) ayrı satır "
                     "olarak veriyor; bu satırlar seçeneğin fiyatını gösterir.</p>")
    k = d.get("kampanya")
    if k is not None and not k.empty:
        k = k.sort_values(["platform", "maliyet"], ascending=[True, False])
        satir = [[r.platform, r.ad, sayi(r.siparis), tl(r.satis), tl(r.maliyet) if r.maliyet else "—",
                  yuzde(oran(r.maliyet, r.satis)) if r.maliyet else "—", tl(oran(r.maliyet, r.siparis)) if r.maliyet else "—",
                  f"{gun(r.ilk)} – {gun(r.son)}"] for r in k.itertuples()]
        h.append("<h4>Bu ayın kampanyaları</h4><p class='not'>Kampanyalı satış: kampanyanın uygulandığı siparişlerin brüt tutarı "
                 "(menü fiyatıyla, indirimden önce). Maliyet oranı: restoranın karşıladığı indirimin bu satışa oranı. Bir siparişte iki "
                 "kampanya varsa (ör. %15 indirim ve kupon) sipariş ikisinin satışına da girer.</p>"
                 + tablo(["Platform", "Kampanya", "Sipariş", "Kampanyalı satış", "Toplam indirim", "Maliyet oranı", "Sipariş başı", "Kullanım"],
                         satir, sag=[2, 3, 4, 5, 6]))
    return "".join(h)


def bolum_algi(a, m) -> str:
    d = hesap.algi_donem(a, m)
    if d.empty:
        return "<p>Veri yok.</p>"
    h = []
    satir = []
    for r in d.itertuples():
        satir.append([etiket(r.bas, r.bit), r.platform, sayi(r.adet), sayi(r.puan, 2) if r.adet else "—", sayi(r.dusuk),
                      sayi(r.yorum), sayi(r.cevap) if r.platform == TY else "—", yuzde(oran(r.adet, r.siparis), 0)])
    t = d.groupby("platform").agg(adet=("adet", "sum"), dusuk=("dusuk", "sum"), yorum=("yorum", "sum"), cevap=("cevap", "sum"),
                                  siparis=("siparis", "sum"))
    dg = hesap.degerlendirmeler(a, m)
    dg = dg[(dg["gun"] >= a.bas) & (dg["gun"] <= a.son)] if not dg.empty else dg
    ozet = []
    for p, r in t.iterrows():
        ort = dg[dg["platform"] == p]["puan"].mean() if not dg.empty else np.nan
        ozet.append(f"{p}: {sayi(r.adet)} değerlendirme, ortalama {sayi(ort, 2)}, {sayi(r.dusuk)} düşük puan")
    h.append(f"<p>{e('; '.join(ozet))}.</p>")
    h.append(f"<p class='not'>Değerlendirmeler sipariş tarihine göre döneme yazıldı. Düşük puan: {sayi(hesap.DUSUK_PUAN)} ve altı "
             "(5 üzerinden). Değerlendirme oranı: değerlendirme / sipariş.</p>")
    h.append(tablo(["Dönem", "Platform", "Değerlendirme", "Ort. puan", "Düşük puan", "Yorumlu", "Cevaplanan", "Değerlendirme oranı"],
                   satir, sag=[2, 3, 4, 5, 6, 7]))
    ty = d[(d["platform"] == TY) & (d["adet"] > 0)]
    if len(ty):
        satir = [[etiket(r.bas, r.bit), sayi(r.lezzet, 2), sayi(r.servis, 2), sayi(r.teslimat, 2)] for r in ty.itertuples()]
        h.append("<h4>Trendyol alt puanları</h4>" + tablo(["Dönem", "Lezzet", "Servis", "Teslimat"], satir, sag=[1, 2, 3]))
    ys = d[d["platform"] == YS]
    if len(ys) and "donen" in ys:
        satir = [[etiket(r.bas, r.bit), sayi(r.yeni), sayi(r.donen), yuzde(oran(r.donen, r.yeni + r.donen), 0), sayi(r.iptal),
                  sayi(r.sikayet), sayi(r.hazirlama, 1), yuzde(r.kapali_oran, 1)] for r in ys.itertuples()]
        h.append("<h4>Yemeksepeti müşteri davranışı</h4><p class='not'>Günlük performans raporundan. Dönen müşteri oranı sadakatin, "
                 "kapalı kalma oranı açık olunması planlanan sürede kapalı kalınan payın göstergesi.</p>")
        h.append(tablo(["Dönem", "Yeni müşteri siparişi", "Dönen müşteri siparişi", "Dönen oranı", "İşletme kaynaklı iptal", "Şikâyet",
                        "Ort. hazırlama (dk)", "Kapalı kalma"], satir, sag=list(range(1, 8))))
    if not dg.empty:
        tum = hesap.degerlendirmeler(a, m)
        dus = tum[tum["puan"] <= hesap.DUSUK_PUAN].sort_values("zaman", ascending=False)
        if len(dus):
            satir = [[zaman(r.zaman), r.platform, sayi(r.puan, 1), r.metin or "—", r.cevap or "—"] for r in dus.itertuples()]
            h.append(f"<h4>Düşük puanlı değerlendirmeler ({len(dus)}, en yenisi üstte)</h4>" + tablo(
                ["Sipariş", "Platform", "Puan", "Müşteri yorumu", "Restoran cevabı"], satir, sag=[2], sinif="metinli"))
        yor = tum[(tum["metin"] != "") & (tum["puan"] > hesap.DUSUK_PUAN)].sort_values("zaman", ascending=False).head(12)
        if len(yor):
            satir = [[zaman(r.zaman), r.platform, sayi(r.puan, 1), r.metin] for r in yor.itertuples()]
            h.append("<details><summary>Son olumlu yorumlar</summary>" + tablo(["Sipariş", "Platform", "Puan", "Yorum"], satir, sag=[2],
                                                                              sinif="metinli") + "</details>")
    return "".join(h)


def bolum_kampanya(a, m) -> str:
    k = hesap.kampanyalar(a, m)
    if k.empty:
        return "<p>Analiz döneminde restoranın karşıladığı indirim ya da kupon yok.</p>"
    h = ["<p class='not'>Kampanya: restoranın karşıladığı indirim ve kuponlar. Trendyol'da kampanya adı indirim satırından okunuyor. "
         "Yemeksepeti kampanya adı vermediği için indirim oranına ve kupon tutarına göre ayrılıp ilk kullanım sırasıyla numaralandı. "
         "Kampanyalı satış: kampanyanın uygulandığı siparişlerin brüt tutarı (menü fiyatıyla, indirimden önce); maliyet oranı: "
         "restoranın karşıladığı indirimin bu satışa oranı. "
         "“Günlük sipariş” sütunları o platformdaki bütün siparişlerin kampanyadan önce, kampanya süresince ve sonra günlük ortalaması "
         "(7 günden kısa aralık hesaplanmadı). Aynı dönemde başka kampanya ya da reklam değiştiyse fark yalnız bu kampanyaya ait değildir.</p>"]
    for p in (TY, YS):
        x = k[k["platform"] == p]
        if x.empty:
            continue
        satir = [[r.ad, f"{gun(r.ilk)} – {gun(r.son)}", sayi(r.aktif_gun), sayi(r.siparis), yuzde(r.pay, 0), tl(r.satis),
                  tl(r.maliyet) if r.maliyet else "—", yuzde(r.maliyet_orani) if r.maliyet else "—", tl(r.siparis_basi) if r.maliyet else "—",
                  tl(r.sepet_kamp), tl(r.sepet_diger), sayi(r.once, 1), sayi(r.sira, 1), sayi(r.sonra, 1)]
                 for r in x.sort_values("maliyet", ascending=False).itertuples()]
        h.append(f"<h3>{e(p)}</h3>")
        enb = x.sort_values("maliyet", ascending=False).iloc[0]
        if enb.maliyet > 0:
            toplam = x["maliyet"].sum()
            cumle = (f"En büyük kampanya {enb.ad}: {sayi(enb.siparis)} siparişte {tl(enb.maliyet)}; toplam kampanya maliyetindeki "
                     f"payı {yuzde(oran(enb.maliyet, toplam), 0)}.")
            if not _bos(enb.once) and not _bos(enb.sira):
                cumle += f" Platformdaki günlük sipariş kampanyadan önce {sayi(enb.once, 1)}, kampanya süresince {sayi(enb.sira, 1)}."
            h.append(f"<p>{e(cumle)}</p>")
        h.append(tablo(["Kampanya", "Kullanım", "Aktif gün", "Sipariş", "Kampanyalı pay", "Kampanyalı satış", "Maliyet", "Maliyet oranı",
                        "Sipariş başı", "Sepet (kampanyalı)", "Sepet (diğer)", "Günlük sipariş: önce", "sırasında", "sonra"], satir,
                       sag=list(range(2, 14)),
                       alt=["Toplam", "", "", "", "", "", tl(x["maliyet"].sum()), "", "", "", "", "", "", ""]))
        pm = x["platform_maliyet"].sum()
        if pm > 0:
            h.append(f"<p class='not'>Platformun kendi karşıladığı indirim ve kuponlar (restorana maliyeti yok): {tl(pm)}.</p>")
    d = hesap.kampanya_donem(a, m)
    if not d.empty:
        satir = [[etiket(r.bas, r.bit), r.platform, sayi(r.siparis), yuzde(oran(r.kampanyali, r.siparis), 0), tl(r.maliyet),
                  yuzde(oran(r.maliyet, r.brut), 1)] for r in d.itertuples() if r.siparis]
        h.append("<h4>Dönem dönem kampanya yükü</h4>" + tablo(["Dönem", "Platform", "Sipariş", "Kampanyalı sipariş", "Kampanya maliyeti",
                                                                 "Maliyet / brüt satış"], satir, sag=[2, 3, 4, 5]))
    return "".join(h)


def bolum_reklam(a, m) -> str:
    h = ["<p class='not'>Reklam: platformda öne çıkmak için ödenen bedel (kampanyadan ayrı). Trendyol reklam raporu reklamdan gelen "
         "satışı veriyor. Yemeksepeti'nde CPC bedeli fatura özetinden alınıp aynı dönemin görüntülenme ve sipariş sayılarıyla yan "
         "yana konuldu; CPC kampanya raporu yüklendiyse reklamdan gelen tıklama, sipariş ve ROAS ayrıca gösterilir.</p>"]
    plat = hesap.platformlar(a, m)
    r = hesap.ty_reklam_donem(a, m)
    if TY in plat and not r.empty and r["harcama"].sum() > 0:
        h.append("<h3>Trendyol Go</h3>")
        satir = [[etiket(x.bas, x.bit), f"{x.reklam_gun}/{x.gun}", tl(x.harcama), tl(x.maliyet), sayi(x.gosterim), sayi(x.tiklama),
                  yuzde(oran(x.tiklama, x.gosterim), 1), sayi(x.satis), tl(x.ciro), sayi(oran(x.ciro, x.harcama), 1), sayi(x.yeni),
                  sayi(x.ty_siparis), yuzde(oran(x.satis, x.ty_siparis), 0)] for x in r.itertuples()]
        t = r.sum(numeric_only=True)
        h.append("<p class='not'>Harcama: reklam raporundaki toplam harcama (ciro/harcama bununla hesaplandı). Restoranın payı: "
                 "kesilen Reklam Bedeli; harcamanın Trendyol'un karşıladığı kısmı hariç.</p>")
        h.append(tablo(["Dönem", "Reklamlı gün", "Harcama", "Restoranın payı", "Gösterim", "Tıklama", "Tıklama oranı", "Reklamdan satış",
                        "Reklam cirosu", "Ciro / harcama", "Yeni müşteri", "Tüm Trendyol siparişi", "Reklamın payı"], satir,
                       sag=list(range(1, 13)),
                       alt=["Toplam", f"{int(t.reklam_gun)}/{int(t.gun)}", tl(t.harcama), tl(t.maliyet), sayi(t.gosterim), sayi(t.tiklama),
                            yuzde(oran(t.tiklama, t.gosterim), 1), sayi(t.satis), tl(t.ciro), sayi(oran(t.ciro, t.harcama), 1),
                            sayi(t.yeni), sayi(t.ty_siparis), yuzde(oran(t.satis, t.ty_siparis), 0)]))
        g = hesap.ty_reklamli_gunler(a, m)
        if not g.empty and len(g) == 2:
            ev, ha = g.loc[True], g.loc[False]
            h.append(f"<p>Reklamlı {int(ev.gun)} günde Trendyol'da günlük ortalama <b>{e(sayi(ev.siparis, 1))}</b> sipariş "
                     f"({e(tl(ev.brut))} brüt), reklamsız {int(ha.gun)} günde <b>{e(sayi(ha.siparis, 1))}</b> sipariş ({e(tl(ha.brut))}). "
                     f"Reklamlı günlerde ortalama {e(tl(ev.harcama))} harcandı. Aradaki farkın bir kısmı aynı günlerdeki kampanyalardan "
                     f"ve mevsimden gelebilir; reklamın doğrudan payı için tablodaki “Reklamdan satış” sütununa bakın.</p>")
        h.append(gunluk_reklam_grafigi(a, m))
        h.append(tekil_reklam_html(a, m))
        h.append(surekli_reklam_html(a, m))
    if YS in plat:
        y = hesap.ys_reklam_donem(a, m)
        if not y.empty:
            h.append("<h3>Yemeksepeti</h3>")
            satir = [[etiket(x.bas, x.bit), tl(x.cpc), tl(x.joker) + (f" ({x.joker_siparis})" if x.joker_siparis else ""),
                      sayi(oran(x.goruntulenme, x.gun)), sayi(oran(x.menu, x.gun)), yuzde(oran(x.menu, x.goruntulenme), 1),
                      sayi(x.sepet), sayi(x.siparis), yuzde(oran(x.siparis, x.menu), 1), tl(oran(x.cpc, x.siparis), 1)]
                     for x in y.itertuples()]
            h.append(tablo(["Dönem", "CPC (KDV dahil)", "Joker reklam ücreti", "Görüntülenme/gün", "Menü görüntüleme/gün", "Menüye geçiş",
                            "Sepete eklenen", "Sipariş", "Menüden siparişe", "Sipariş başına CPC"], satir, sag=list(range(1, 10))))
            yy = y.dropna(subset=["cpc", "goruntulenme"])
            if len(yy) >= 3:
                yy = yy.assign(cpc_gun=yy["cpc"] / yy["gun"], gor_gun=yy["goruntulenme"] / yy["gun"])
                dus, yuk = yy.nsmallest(1, "cpc_gun").iloc[0], yy.drop(yy.nsmallest(1, "cpc_gun").index)
                h.append(f"<p>CPC'nin en düşük olduğu dönemde ({e(etiket(dus.bas, dus.bit))}, günde {e(tl(dus.cpc_gun))}) günlük görüntülenme "
                         f"{e(sayi(dus.gor_gun))}; diğer dönemlerin ortalaması günde {e(tl(yuk['cpc_gun'].mean()))} CPC ile "
                         f"{e(sayi(yuk['gor_gun'].mean()))} görüntülenme.</p>")
            elif y["cpc"].isna().all():
                h.append("<p class='not'>Bu mağazanın Yemeksepeti fatura özeti olmadığı için CPC bedeli bilinmiyor.</p>")
        cpc_r = hesap.ys_cpc_reklam_donem(a, m)
        if not cpc_r.empty:
            csatir = [[etiket(x.bas, x.bit), sayi(x.aktif_gun), sayi(x.tiklama), sayi(x.siparis),
                       yuzde(oran(x.siparis, x.tiklama), 1), tl(x.ciro), tl(x.maliyet, 2),
                       tl(x.fatura_cpc, 2) if not _bos(x.fatura_cpc) else "—",
                       f"{sayi(x.roas, 1)}x" if not _bos(x.roas) else "—",
                       tl(x.tik_basi, 2), tl(x.sip_basi, 2)] for x in cpc_r.itertuples()]
            h.append("<h4>Yemeksepeti CPC kampanya performansı (ayrıntılı rapor)</h4>"
                     "<p class='not'>Yemeksepeti Öne Çıkan (Premium Position) kampanyasından gelen tıklamalar, doğrudan reklam "
                     "atfedilen siparişler ve ROAS. Harcama tutarı fatura özetindeki KDV hariç CPC bedeliyle birebir aynıdır.</p>"
                     + tablo(["Dönem", "Aktif gün", "Menü tıklama", "Reklam siparişi", "Dönüşüm", "Reklam cirosu",
                              "Harcama (KDV hariç)", "Fatura CPC", "ROAS", "Tıklama başı", "Sipariş başı"],
                             csatir, sag=list(range(1, 11)),
                             alt=["Toplam", sayi(cpc_r["aktif_gun"].sum()), sayi(cpc_r["tiklama"].sum()),
                                  sayi(cpc_r["siparis"].sum()), yuzde(oran(cpc_r["siparis"].sum(), cpc_r["tiklama"].sum()), 1),
                                  tl(cpc_r["ciro"].sum()), tl(cpc_r["maliyet"].sum(), 2),
                                  tl(cpc_r["fatura_cpc"].sum(), 2),
                                  f"{sayi(oran(cpc_r['ciro'].sum(), cpc_r['maliyet'].sum()), 1)}x",
                                  tl(oran(cpc_r["maliyet"].sum(), cpc_r["tiklama"].sum()), 2),
                                  tl(oran(cpc_r["maliyet"].sum(), cpc_r["siparis"].sum()), 2)]))
    return "".join(h)


GEC_45 = 45  # dk: bu süreyi aşan teslimat "geç" sayılır
KANAL_ADI = {"TrendyolGo": "Trendyol Go uygulaması", "Trendyol": "Trendyol ana uygulama", "Galaxy": "Galaxy (Uber Eats / GetirYemek kanalı)",
             "GetirYemek by Uber Eats": "GetirYemek by Uber Eats"}


def _gecmis_magaza(a, m) -> tuple[pd.DataFrame, pd.DataFrame]:
    s, k = a.ty_gecmis, a.ty_gecmis_urun
    if s is None or s.empty:
        return pd.DataFrame(), pd.DataFrame()
    no = a.magaza_no.get(m, {}).get(TY, "")
    sec = (s["magaza_no"] == no) if no else (s["magaza"] == m)
    s = s[sec | (s["magaza"] == m)]
    if k is not None and not k.empty:
        k = k[k["siparis"].isin(s["siparis"])]
    return s, k


def _sure_ozet(x: pd.DataFrame) -> list:
    t = x["toplam_dk"].dropna()
    return [sayi(t.median(), 0), sayi(t.quantile(0.9), 0) if len(t) else "—",
            yuzde(oran((t > GEC_45).sum(), len(t)), 0) if len(t) else "—"]


def bolum_operasyon(a, m) -> str:
    s, k = _gecmis_magaza(a, m)
    if s.empty:
        return ("<p>Bu mağaza için Trendyol “Geçmiş Siparişler” dökümü yüklenmedi. Trendyol Go satıcı panelinde Siparişler › Geçmiş "
                "Siparişler ekranından 15 günlük parçalar hâlinde Excel indirilip yüklenirse teslim süreleri, satış kanalı, ödeme "
                "yöntemi, saat dağılımı ve ürün satışları burada görünür.</p>")
    teslim = s[s["kalem"] > 0]
    h = []
    ilk, son = s["gun"].min(), s["gun"].max()
    gun_sayisi = (son - ilk).days + 1 if ilk and son else 0
    t = teslim["toplam_dk"].dropna()
    h.append(f"<p>{e(gun(ilk))} {ilk.year} – {e(gun(son))} {son.year} arasında teslim edilen <b>{e(sayi(len(teslim)))}</b> sipariş "
             f"(günde {e(sayi(oran(len(teslim), gun_sayisi), 1))}), menü fiyatıyla {e(tl(teslim['tutar'].sum()))}, ortalama sepet "
             f"{e(tl(teslim['tutar'].mean()))}. Siparişten teslime medyan süre <b>{e(sayi(t.median(), 0))} dk</b>; "
             f"{GEC_45} dakikayı aşan siparişlerin payı <b>{e(yuzde(oran((t > GEC_45).sum(), len(t)), 0))}</b>.</p>")
    h.append("<p class='not'>Kaynak: Trendyol Go “Geçmiş Siparişler” Excel dökümü (ürün başına satır; sipariş tutarı = adet × birim fiyat, "
             "indirimden önce). Teslim süresi: siparişin verildiği andan teslim edildi işaretine kadar. Kuryeye teslim ve teslim "
             "işaretleri çoğu siparişte birkaç dakika arayla girildiği için hazırlık ile yol ayrı ölçülemiyor. Teslimat modeli restoran "
             "kuryesi olduğu için süre bütünüyle restoranın kontrolünde. 4 saati aşan ya da eksi süreler "
             "kayıt hatası sayılıp dışarıda bırakıldı. Bu döküm Trendyol'un 6 aylık sınırı nedeniyle analiz döneminin tamamını "
             "kapsamayabilir; fatura ve trend bölümleri ondan bağımsızdır.</p>")
    # aylık
    ay = teslim.assign(ay=teslim["zaman"].dt.to_period("M"))
    satir = []
    for p, x in ay.groupby("ay"):
        g0 = max(pd.Timestamp(p.start_time).date(), ilk)
        g1 = min(pd.Timestamp(p.end_time).date(), son)
        gs = (g1 - g0).days + 1
        satir.append([f"{AY_UZUN[p.month - 1]} {p.year}" + (f" ({gs} gün)" if gs < p.days_in_month else ""), sayi(len(x)),
                      sayi(oran(len(x), gs), 1), tl(x["tutar"].sum()), tl(x["tutar"].mean()), *_sure_ozet(x)])
    h.append("<h4>Ay ay sipariş ve teslim süresi</h4>" + tablo(
        ["Ay", "Sipariş", "Sipariş/gün", "Satış (menü fiyatı)", "Ort. sepet", "Medyan teslim (dk)", "En yavaş %10 (dk üstü)",
         f"{GEC_45} dk üstü"], satir, sag=list(range(1, 8)),
        alt=["Toplam", sayi(len(teslim)), sayi(oran(len(teslim), gun_sayisi), 1), tl(teslim["tutar"].sum()), tl(teslim["tutar"].mean()),
             *_sure_ozet(teslim)]))
    # kanal ve ödeme
    for sutun, baslik, ad_haritasi in (("platform", "Satış kanalı", KANAL_ADI), ("odeme", "Ödeme yöntemi", {})):
        satir = []
        for d, x in sorted(teslim.groupby(sutun), key=lambda kv: -len(kv[1])):
            satir.append([ad_haritasi.get(d, d) or "—", sayi(len(x)), yuzde(oran(len(x), len(teslim)), 0), tl(x["tutar"].sum()),
                          tl(x["tutar"].mean()), sayi(x["toplam_dk"].median(), 0)])
        h.append(f"<h4>{baslik}</h4>" + tablo([baslik, "Sipariş", "Pay", "Satış", "Ort. sepet", "Medyan teslim (dk)"], satir,
                                               sag=[1, 2, 3, 4, 5]))
    if (teslim["platform"] == "Galaxy").any():
        h.append("<p class='not'>“Galaxy”, Trendyol dökümünde Uber Eats / GetirYemek üzerinden gelen siparişlerin platform tipi olarak "
                 "görünüyor (Trendyol paneli bu kanalı “GetirYemek by Uber Eats” diye de adlandırıyor).</p>")
    # saat ve gün
    saat = teslim.assign(saat=teslim["zaman"].dt.hour)
    satir = []
    for hr, x in saat.groupby("saat"):
        satir.append([f"{int(hr):02d}:00–{int(hr) + 1:02d}:00", sayi(len(x)), yuzde(oran(len(x), len(teslim)), 0), tl(x["tutar"].mean()),
                      sayi(x["toplam_dk"].median(), 0),
                      yuzde(oran((x["toplam_dk"] > GEC_45).sum(), x["toplam_dk"].notna().sum()), 0)])
    hg = teslim.assign(hg=teslim["zaman"].dt.day_of_week)
    tum_gunler = pd.Series(pd.date_range(ilk, son)).dt.day_of_week.value_counts()
    gsatir = [[KISA_GUN[int(d)], sayi(len(x)), sayi(oran(len(x), tum_gunler.get(d, 0)), 1), tl(x["tutar"].mean()),
               sayi(x["toplam_dk"].median(), 0)] for d, x in hg.groupby("hg")]
    h.append("<div class='ikilik'><div><h4>Saat dağılımı</h4>" + tablo(
        ["Saat", "Sipariş", "Pay", "Ort. sepet", "Medyan teslim (dk)", f"{GEC_45} dk üstü"], satir,
        sag=[1, 2, 3, 4, 5]) + "</div><div><h4>Haftanın günleri</h4>" + tablo(
        ["Gün", "Sipariş", "Günlük ort.", "Ort. sepet", "Medyan teslim (dk)"], gsatir, sag=[1, 2, 3, 4]) + "</div></div>")
    # ürünler
    if k is not None and not k.empty:
        u = (k.groupby("urun").agg(adet=("adet", "sum"), ciro=("ciro", "sum"), siparis=("siparis", "nunique"))
             .sort_values("ciro", ascending=False))
        top = u.head(15)
        satir = [[ad, sayi(r.adet), sayi(r.siparis), yuzde(oran(r.siparis, len(teslim)), 0), tl(r.ciro), yuzde(oran(r.ciro, u["ciro"].sum()), 0)]
                 for ad, r in top.iterrows()]
        h.append(f"<h4>En çok satan ürünler (ilk {len(top)}, toplam {len(u)} çeşit)</h4>" + tablo(
            ["Ürün", "Adet", "Sipariş", "Siparişlerde görülme", "Satış", "Satıştaki pay"], satir, sag=[1, 2, 3, 4, 5]))
    # iptal ve iade
    ii = s[(s["durum"] != "") & (s["durum"] != "Teslim Edildi")]
    if not ii.empty:
        satir = [[zaman(r.zaman), r.siparis, KANAL_ADI.get(r.platform, r.platform) or "—", r.durum, tl(r.tutar, 2),
                  tl(r.iade_tutar, 2) if r.iade_tutar else "—", r.iade_neden or "—", r.kusur or "—"]
                 for r in ii.sort_values("zaman", ascending=False).itertuples()]
        iade = ii[ii["durum"].str.contains("İade Onay", na=False)]
        h.append(f"<h4>İptal ve iadeler ({len(ii)})</h4><p>{e(sayi((ii['durum'] == 'İptal Edildi').sum()))} iptal, "
                 f"{e(sayi(len(iade)))} onaylanan iade (toplam {e(tl(iade['iade_tutar'].sum(), 2))}); onaylanan iadelerin "
                 f"{e(sayi((iade['kusur'] == 'Satıcı kusurlu').sum()))} tanesi satıcı kusurlu sayıldı. Teslim edilen siparişlere göre "
                 f"iade oranı {e(yuzde(oran(len(iade), len(teslim)), 1))}.</p>" + tablo(
                     ["Sipariş zamanı", "Sipariş no", "Kanal", "Durum", "Sipariş tutarı", "İade tutarı", "Neden", "Kusur"], satir,
                     sag=[4, 5]))
    return "".join(h)


REKLAM_TURU = {"": ("Reklamsız gün", "--s1"), "tekil": ("Tek günlük reklam", "--s2"), "sürekli": ("Sürekli reklam günü", "--s3")}


def gunluk_reklam_grafigi(a, m) -> str:
    d = hesap.gunluk(a, m)
    if d.empty:
        return ""
    toplam = list(d["ty_siparis"] + d["ys_siparis"])
    et = [f"{g_.day} {AY[g_.month - 1]}" for g_ in d.index]
    goster = [g_.day == 1 or i == 0 for i, g_ in enumerate(d.index)]
    renk = [REKLAM_TURU[t][1] for t in d["tur"]]
    ip = []
    for g_, r in d.iterrows():
        tur = REKLAM_TURU[r.tur][0].lower()
        ek = f" · {tur}, {tl(r.harcama)}" if r.tur else ""
        ip.append(f"{g_.day} {AY[g_.month - 1]} {hesap.GUNLER[g_.weekday()]}: {int(r.ty_siparis + r.ys_siparis)} sipariş "
                  f"(Trendyol {int(r.ty_siparis)}, Yemeksepeti {int(r.ys_siparis)}){ek}")
    turler = [t for t in ("", "tekil", "sürekli") if (d["tur"] == t).any()]
    return grafik_kutu("Günlük sipariş ve reklam günleri", "İki platformun toplam siparişi. Renk o gün Trendyol reklamı olup olmadığını "
                       "gösterir; tek günlük reklam: yalnız bir gün harcama yapan reklam kampanyası. Yemeksepeti CPC reklamı her gün açık.",
                       cubuk_grafik(et, toplam, renk, lambda v: sayi(v), ip, goster=goster, zirve=True),
                       lejant([REKLAM_TURU[t] for t in turler]))


def tekil_reklam_html(a, m) -> str:
    t = hesap.tekil_reklam(a, m)
    h = ["<h4>Tek günlük reklamlar</h4>"]
    if t.empty:
        return h[0] + "<p class='not'>Analiz döneminde tek günlük Trendyol reklamı yok.</p>"
    kutular = []
    for r in t.itertuples():
        deger = (f"{'+' if r.fark >= 0 else '−'}{sayi(abs(r.fark), 1)} sipariş · net {'+' if r.net >= 0 else '−'}{tl(abs(r.net))}"
                 if r.guvenilir else "karşılaştırma güvenilir değil")
        kutular.append(f'<div class="kutu"><span class="etiket">{e(gun(r.gun))} {e(r.haftagunu)}</span>'
                       f'<span class="deger kucuk">{e(deger)}</span></div>')
    h.append(f'<div class="kutular">{"".join(kutular)}</div>')
    h.append("<p class='not'>Reklam günü, aynı haftagününün ±4 hafta içindeki reklamsız günleriyle (baz) karşılaştırıldı. İndirim oranı "
             "reklam haftasından 5 puandan fazla farklı haftalardaki günler baza alınmadı. Yalnız Trendyol siparişleri. Net = restorana "
             "kalan farkı − restoranın ödediği reklam bedeli (Trendyol'un karşıladığı kısım hariç); yemek maliyeti düşülmediği için "
             "kârın üst sınırıdır. Başa baş: reklam bedelini çıkarmak için gereken ek sipariş.</p>")
    satir = [[f"{gun(r.gun)} {r.haftagunu}", r.saat.strftime("%H:%M") if r.saat else "—",
              tl(r.maliyet) + (f" (harcama {tl(r.harcama)})" if abs(r.maliyet - r.harcama) >= 1 else ""), sayi(r.siparis),
              f"{sayi(r.baz, 1)} ({sayi(r.baz_min)}–{sayi(r.baz_max)})" if not _bos(r.baz) else "—", sayi(r.fark, 1), sayi(r.basabas, 1),
              tl(r.kalan_fark), tl(r.net), sayi(r.saat_sonra), sayi(r.baz_saat_sonra, 1), r.karsilastirma or "—", r.not_ or "—"]
             for r in t.rename(columns={"not": "not_"}).itertuples()]
    h.append(tablo(["Gün", "Başlangıç", "Reklam bedeli", "Sipariş", "Baz (aralık)", "Fark", "Başa baş (ek sipariş)", "Kalan farkı", "Net",
                    "Başlangıçtan sonra", "Baz (başlangıçtan sonra)", "Karşılaştırılan günler", "Not"], satir, sag=list(range(2, 11)),
                   sinif="metinli2"))
    return "".join(h)


def surekli_reklam_html(a, m) -> str:
    t = hesap.surekli_reklam(a, m)
    if t.empty:
        return ""
    h = ["<h4>Sürekli reklam dönemleri</h4><p class='not'>Art arda en az 3 gün reklamlı dönemler, başlamadan önceki 28 gün içindeki "
         "reklamsız günlerle karşılaştırıldı (yalnız Trendyol siparişleri). Net etki/gün = (restorana kalan/gün farkı) − restoranın "
         "ödediği reklam bedeli/gün.</p>"]
    for r in t.itertuples():
        o, s = r.once, r.sira
        pay = (f", restoranın payı {tl(s['maliyet'])}" if abs(s["maliyet"] - s["harcama"]) >= 1 else "")
        baslik = f"{gun(r.bas)} – {gun(r.bit)} ({s['gun']} gün, günde ortalama {tl(s['harcama'])} harcama{pay}; kampanya {r.kampanya})"
        satir = [["Önce (reklamsız günler)", sayi(o["gun"]), yuzde(o["indirim"] / 100 if not _bos(o["indirim"]) else np.nan),
                  sayi(o["siparis"], 1), tl(o["kalan"]), "—"],
                 ["Reklam süresince", sayi(s["gun"]), yuzde(s["indirim"] / 100 if not _bos(s["indirim"]) else np.nan),
                  sayi(s["siparis"], 1), tl(s["kalan"]), tl(r.net) if not _bos(r.net) else "—"]]
        h.append(f"<p><b>{e(baslik)}</b></p>" + tablo(["", "Gün", "İndirim oranı", "Sipariş/gün", "Restorana kalan/gün",
                                                       "Reklam sonrası net etki/gün"], satir, sag=[1, 2, 3, 4, 5]))
        notlar = []
        if t.loc[r.Index, "not"]:
            notlar.append(t.loc[r.Index, "not"])
        if not _bos(o["indirim"]) and not _bos(s["indirim"]) and abs(o["indirim"] - s["indirim"]) > hesap.INDIRIM_TOLERANSI:
            notlar.append(f"Dikkat: indirim oranı reklamdan önce {yuzde(o['indirim'] / 100)}, reklam süresince {yuzde(s['indirim'] / 100)}; "
                          "siparişteki değişimin bir kısmı kampanyadan gelebilir.")
        if notlar:
            h.append(f"<p class='not'>{e(' '.join(notlar))}</p>")
    return "".join(h)


def karsilastirma_paneli(a) -> str:
    satir, seriler, ham_seriler = [], [], []
    aylar = {}
    tum_donemler: set = set()
    for i, m in enumerate(a.magazalar):
        y = hesap.aylar(a, m)
        for _, r in y.iterrows():
            aylar.setdefault(r["ay"], []).append((m, r))
        tt = hesap.toplam_trend(hesap.trend(a, m))
        if not tt.empty:
            donem_deger = {(r.bas, r.bit): r.siparis / r.gun if r.gun else np.nan for r in tt.itertuples()}
            tum_donemler.update(donem_deger.keys())
            ham_seriler.append((m, donem_deger, ["--s1", "--s2", "--s3", "--s4"][i % 4]))
    sirali = sorted(tum_donemler)
    et = [etiket(b, s) for b, s in sirali]
    for m, dmap, renk in ham_seriler:
        seriler.append((m, [dmap.get(k, np.nan) for k in sirali], renk))
    for ay in sorted(aylar):
        top = {k: 0.0 for k in ("gun", "siparis", "brut", "kampanya", "komisyon", "reklam", "kalan")}
        for m, r in aylar[ay]:
            tam = r["tam"]
            et_ay = _ay_adi(ay) + ("" if tam else f" ({gun(r['bas'])}–{gun(r['bit'])})")
            satir.append([et_ay, m, sayi(r["gun"]), sayi(r["siparis"]), sayi(oran(r["siparis"], r["gun"]), 1), tl(r["brut"]),
                          tl(r["kampanya"]), tl(r["komisyon"]), tl(r["reklam"]), tl(r["kalan"]), tl(oran(r["kalan"], r["gun"])),
                          yuzde(oran(r["kalan"], r["brut"]))])
            for k in top:
                top[k] = r[k] if k == "gun" else top[k] + r[k]
        if len(aylar[ay]) > 1:
            satir.append([Ham(f"<b>{e(c)}</b>") for c in [et_ay, f"{len(aylar[ay])} mağaza toplam", sayi(top["gun"]), sayi(top["siparis"]),
                          sayi(oran(top["siparis"], top["gun"]), 1), tl(top["brut"]), tl(top["kampanya"]), tl(top["komisyon"]),
                          tl(top["reklam"]), tl(top["kalan"]), tl(oran(top["kalan"], top["gun"])), yuzde(oran(top["kalan"], top["brut"]))]])
    h = []
    if seriler:
        h.append(grafik_kutu("Mağazalara göre günlük sipariş", "İki platform birlikte, fatura dönemi başına günlük ortalama.",
                             cizgi_grafik(et, seriler, lambda v: sayi(v, 0), lambda v: sayi(v, 1)), lejant([(s[0], s[2]) for s in seriler])))
    h.append(tablo(["Ay", "Mağaza", "Gün", "Sipariş", "Sipariş/gün", "Brüt", "İndirim ve kupon", "Komisyon", "Reklam", "Restorana kalan",
                    "Günlük kalan", "Kalan %"], satir, sag=list(range(2, 12))))
    return "".join(h)


def bolum_veri(a, g) -> str:
    uc = a.kapsam["uclar"]
    h = [f"<p>Analiz aralığı: <b>{e(gun(a.bas))} {a.bas.year} – {e(gun(a.son))} {a.son.year}</b>. Aralık, iki platformun da tam verisinin "
         "bulunduğu son fatura dönemiyle bitiyor. Eldeki son tam gün: "
         + ", ".join(f"{e(p)} {e(gun(d))}" for p, d in uc.items())
         + ". Trendyol siparişleri haftalık komisyon faturasıyla geldiği için bir sonraki fatura kesilince sonraki dönem eklenecek.</p>"]
    h.append("<h4>Tanımlar</h4><ul class='tanimlar'>"
             "<li><b>Dönem:</b> platformların fatura dönemi — ayın 1–7, 8–14, 15–21, 22–28 ve 29–son günleri.</li>"
             "<li><b>Brüt satış:</b> menü fiyatıyla sipariş tutarı (indirimlerden önce).</li>"
             "<li><b>Kampanya:</b> restoranın karşıladığı indirim ve kuponlar. Platformun karşıladıkları ayrıca belirtildi.</li>"
             "<li><b>Komisyon:</b> KDV dahil. Trendyol'un %13,8'i KDV dahil oran; Yemeksepeti komisyonuna %20 KDV eklendi.</li>"
             "<li><b>Reklam:</b> öne çıkma bedelinin restorana düşen kısmı. Trendyol'da bazı kampanyalarda bedelin bir bölümünü ya da "
             "tamamını Trendyol karşılıyor; restoranın payı kampanyaya kesilen Reklam Bedeli faturasıdır ve kampanyanın günlerine "
             "harcamayla orantılı dağıtılır. Yemeksepeti'nde CPC bedeli ve Joker reklam ücreti, KDV dahil.</li>"
             "<li><b>Restorana kalan:</b> brüt satıştan kampanya, komisyon, reklam, vergi kesintileri ve iadeler düşüldükten sonra kalan.</li>"
             "</ul>")
    satir = [[k.ad, k.tur or "—", sayi(k.satir) if k.satir else "—", k.durum] for k in g.kayitlar]
    h.append(f"<h4>Okunan dosyalar ({len(g.kayitlar)})</h4>" + tablo(["Dosya", "Tür", "Satır", "Durum"], satir, sag=[2], sinif="metinli"))
    return "".join(h)


# ---------------------------------------------------------------- etkileşimli sekmeler (Özet, Reklam ve kampanya)
# Bu iki sekmenin grafik ve tabloları tarayıcıda, sayfaya gömülü veriden çizilir; tarih filtresi değişince yeniden hesaplanır.

def _j(x, nd=2):
    """JSON'a güvenli sayı: NaN/boş → None."""
    if x is None or x is pd.NaT:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if math.isnan(v) or math.isinf(v):
        return None
    return round(v, nd)


def _etkilesim_verisi(a) -> tuple[dict, list[str]]:
    kod = {TY: "ty", YS: "ys"}
    tur_kod = {"": 0, "tekil": 1, "sürekli": 2}
    magazalar, sablonlar = [], []
    for i, m in enumerate(a.magazalar):
        no = a.magaza_no.get(m, {})
        kimlik = " · ".join(f"{'Trendyol mağaza no' if p == TY else 'Yemeksepeti şube'} {no[p]}" for p in (TY, YS) if p in no)
        t = hesap.trend(a, m)
        if t.empty:
            magazalar.append({"ad": m, "kimlik": kimlik, "kod_ys": no.get(YS, ""), "d": None})
            continue
        donem: dict = {}

        def kayit(b, s, _d=donem):
            k = (b, s)
            if k not in _d:
                _d[k] = {"b": b.isoformat(), "s": s.isoformat(), "g": (s - b).days + 1}
            return _d[k]

        for r in t.itertuples():
            kayit(r.bas, r.bit)[kod[r.platform]] = {
                "sip": int(r.siparis), "brut": _j(r.brut), "kamp": _j(r.kampanya), "kom": _j(r.komisyon), "rek": _j(r.reklam),
                "dig": _j(r.diger + r.iade), "kal": _j(r.kalan), "rekx": bool(r.reklam_eksik)}
        for r in hesap.algi_donem(a, m).itertuples():
            x = kayit(r.bas, r.bit).setdefault(kod[r.platform], {})
            x.update({"ad": int(r.adet), "pt": _j((r.puan or 0) * r.adet if r.adet else 0), "dus": int(r.dusuk), "yor": int(r.yorum),
                      "yeni": _j(getattr(r, "yeni", None), 0), "don": _j(getattr(r, "donen", None), 0)})
        for r in hesap.kampanya_donem(a, m).itertuples():
            x = kayit(r.bas, r.bit).setdefault(kod[r.platform], {})
            x.update({"kli": int(r.kampanyali), "kmal": _j(r.maliyet)})
        for r in hesap.ty_reklam_donem(a, m).itertuples():
            kayit(r.bas, r.bit)["tyr"] = {"har": _j(r.harcama), "mal": _j(r.maliyet), "gos": _j(r.gosterim, 0), "tik": _j(r.tiklama, 0),
                                          "sat": _j(r.satis, 0), "ciro": _j(r.ciro), "yeni": _j(r.yeni, 0), "rg": int(r.reklam_gun),
                                          "tys": _j(r.ty_siparis, 0)}
        for r in hesap.ys_reklam_donem(a, m).itertuples():
            kayit(r.bas, r.bit)["ysr"] = {"cpc": _j(r.cpc), "jok": _j(r.joker), "gor": _j(r.goruntulenme, 0), "menu": _j(r.menu, 0),
                                          "sepet": _j(r.sepet, 0), "sip": _j(r.siparis, 0)}
        for r in hesap.ys_cpc_reklam_donem(a, m).itertuples():
            kayit(r.bas, r.bit)["cpc"] = {"akt": _j(r.aktif_gun, 0), "tik": _j(r.tiklama, 0), "sip": _j(r.siparis, 0), "ciro": _j(r.ciro),
                                          "mal": _j(r.maliyet)}
        gunler = []
        gd = hesap.gunluk(a, m)
        for g_, r in gd.iterrows():
            gunler.append([g_.isoformat(), int(r.ty_siparis), int(r.ys_siparis), _j(r.ty_kalan, 0), _j(r.ys_kalan, 0),
                           _j(r.harcama, 0), _j(r.maliyet, 0), tur_kod.get(r.tur, 0)])
        kamp = []
        k = hesap.kampanyalar(a, m)
        for r in k.itertuples():
            kamp.append({"p": kod[r.platform], "ad": r.ad, "ilk": r.ilk.isoformat(), "son": r.son.isoformat(), "akt": int(r.aktif_gun),
                         "sip": int(r.siparis), "pay": _j(r.pay, 4), "mal": _j(r.maliyet), "sat": _j(r.satis), "mo": _j(r.maliyet_orani, 4),
                         "sb": _j(r.siparis_basi), "sk": _j(r.sepet_kamp), "sd": _j(r.sepet_diger), "once": _j(r.once),
                         "sira": _j(r.sira), "sonra": _j(r.sonra), "pm": _j(r.platform_maliyet)})
        ana, _, _, _ = ana_ay(a, m)
        plat = hesap.platformlar(a, m)
        statik = {"ay": (f"{_ay_adi(ana['ay'])} ayrıntısı (aralıktan bağımsız)", ay_ayrintisi_html(a, m)) if ana is not None else None}
        if TY in plat:
            statik["tekil"] = ("Tek günlük reklamlar (tüm aralık)", tekil_reklam_html(a, m))
            statik["surekli"] = ("Sürekli reklam dönemleri (tüm aralık)", surekli_reklam_html(a, m))
        anahtarlar = []
        for ad_, deger in statik.items():
            if deger and deger[1]:
                sablonlar.append(f'<template data-statik="{ad_}-{i}" data-baslik="{e(deger[0])}">{deger[1]}</template>')
                anahtarlar.append(ad_)
        magazalar.append({"ad": m, "kimlik": kimlik, "kod_ys": no.get(YS, ""), "statik": anahtarlar,
                          "d": {"donem": [donem[k_] for k_ in sorted(donem)], "gun": gunler, "kamp": kamp}})
    return {"bas": a.bas.isoformat(), "son": a.son.isoformat(), "magazalar": magazalar}, sablonlar


def etkilesim_html(a) -> tuple[list[str], list[str], str]:
    """Özet ve Reklam-kampanya sekmeleri: (sekme düğmeleri, paneller, gövde sonuna eklenecek veri ve şablonlar)."""
    veri, sablonlar = _etkilesim_verisi(a)
    if not any(x["d"] for x in veri["magazalar"]):
        return [], [], ""
    js_veri = json.dumps(veri, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    sekmeler = ['<button type="button" data-sekme="ozet" aria-selected="false">Özet</button>',
                '<button type="button" data-sekme="pazarlama" aria-selected="false">Reklam ve kampanya</button>']
    paneller = ['<section data-panel="ozet"><h2 class="magaza-basligi">Özet</h2><div class="filtre" data-filtre></div>'
                '<div data-etk="ozet"></div></section>',
                '<section data-panel="pazarlama"><h2 class="magaza-basligi">Reklam ve kampanya</h2><div class="filtre" data-filtre></div>'
                '<div data-etk="pazarlama"></div></section>']
    son = (f'<script type="application/json" id="etk-veri">{js_veri}</script>{"".join(sablonlar)}<script>{ETK_JS}</script>')
    return sekmeler, paneller, son


# ---------------------------------------------------------------- sayfa

CSS = """
:root{color-scheme:light;--page:#f9f9f7;--yuzey:#fcfcfb;--kart:#ffffff;--murekkep:#0b0b0b;--ikincil:#52514e;--soluk:#898781;
--izgara:#e1e0d9;--taban:#c3c2b7;--cizgi:rgba(11,11,11,.10);--s1:#2a78d6;--s2:#eb6834;--s3:#1baf7a;--s4:#eda100;--s5:#e87ba4;--ty:#06c167;--ys:#fa0050;--ty2:#7fdfab;--ys2:#fd80a8;
--notr:#c3c2b7;--iyi:#006300;--iyi-z:#e5f3e5;--kotu:#d03b3b;--kotu-z:#fbe9e9;--dikkat:#8a5a00;--dikkat-z:#fdf3dc;--notr-z:#f0efec}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--page:#0d0d0d;--yuzey:#1a1a19;--kart:#161615;
--murekkep:#f0efec;--ikincil:#c3c2b7;--soluk:#898781;--izgara:#2c2c2a;--taban:#383835;--cizgi:rgba(255,255,255,.10);--s1:#3987e5;
--s2:#d95926;--s3:#199e70;--s4:#c98500;--s5:#d55181;--ty:#06c167;--ys:#fa0050;--ty2:#0a7a45;--ys2:#a8003a;--notr:#4a4a47;--iyi:#0ca30c;--iyi-z:#14270f;--kotu:#e66767;--kotu-z:#2e1616;
--dikkat:#fab219;--dikkat-z:#2b2410;--notr-z:#232321}}
:root[data-theme="dark"]{color-scheme:dark;--page:#0d0d0d;--yuzey:#1a1a19;--kart:#161615;--murekkep:#f0efec;--ikincil:#c3c2b7;
--soluk:#898781;--izgara:#2c2c2a;--taban:#383835;--cizgi:rgba(255,255,255,.10);--s1:#3987e5;--s2:#d95926;--s3:#199e70;--s4:#c98500;
--s5:#d55181;--ty:#06c167;--ys:#fa0050;--ty2:#0a7a45;--ys2:#a8003a;--notr:#4a4a47;--iyi:#0ca30c;--iyi-z:#14270f;--kotu:#e66767;--kotu-z:#2e1616;--dikkat:#fab219;--dikkat-z:#2b2410;--notr-z:#232321}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--murekkep);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
.sayfa{max-width:1180px;margin:0 auto;padding:24px 16px 64px}
header h1{font-size:24px;margin:0 0 4px}
header p{margin:0;color:var(--ikincil)}
h2{font-size:20px;margin:36px 0 10px;padding-top:8px;border-top:1px solid var(--cizgi)}
h3{font-size:17px;margin:24px 0 8px}
h4{font-size:15px;margin:20px 0 6px}
p{margin:8px 0;max-width:80ch}
.not{color:var(--ikincil);font-size:13.5px}
.alt-baslik{color:var(--ikincil);font-size:14px}
nav.sekmeler{display:flex;flex-wrap:wrap;gap:6px;margin:20px 0 8px;position:sticky;top:0;background:var(--page);padding:8px 0;z-index:2}
nav.sekmeler button{font:inherit;padding:7px 14px;border-radius:8px;border:1px solid var(--cizgi);background:var(--kart);color:var(--murekkep);cursor:pointer}
nav.sekmeler button[aria-selected="true"]{background:var(--murekkep);color:var(--page);border-color:var(--murekkep)}
.icindekiler{display:flex;flex-wrap:wrap;gap:4px 14px;font-size:14px;margin:6px 0 0}
.icindekiler a{color:var(--ikincil)}
.kutular{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin:10px 0}
.kutu{background:var(--kart);border:1px solid var(--cizgi);border-radius:10px;padding:12px 14px;display:flex;flex-direction:column;gap:2px}
.kutu .etiket{font-size:13px;color:var(--ikincil)}
.kutu .deger{font-size:24px;font-weight:600}
.kutu .degisim{font-size:12.5px;color:var(--ikincil)}
.tablo-kap{overflow-x:auto;margin:8px 0 12px;border:1px solid var(--cizgi);border-radius:10px;background:var(--kart)}
table{border-collapse:collapse;width:100%;font-size:13.5px;font-variant-numeric:tabular-nums}
th,td{padding:6px 10px;text-align:left;border-bottom:1px solid var(--cizgi);white-space:nowrap;vertical-align:top}
th{font-weight:600;color:var(--ikincil);background:var(--yuzey);position:sticky;top:0}
td.r,th.r{text-align:right}
tfoot td{font-weight:600;background:var(--yuzey)}
tbody tr:last-child td{border-bottom:none}
table.metinli td{white-space:normal;min-width:90px}
table.metinli td:nth-child(4),table.metinli td:nth-child(5){min-width:260px}
.rozet{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12.5px;font-weight:500}
.rozet.iyi{background:var(--iyi-z);color:var(--iyi)}.rozet.kotu{background:var(--kotu-z);color:var(--kotu)}
.rozet.dikkat{background:var(--dikkat-z);color:var(--dikkat)}.rozet.notr{background:var(--notr-z);color:var(--ikincil)}
ul.uyarilar{list-style:none;padding:0;margin:8px 0;display:flex;flex-direction:column;gap:6px}
ul.uyarilar li{padding:8px 12px 8px 38px;border-radius:8px;position:relative;font-size:14px;max-width:110ch}
ul.uyarilar li .ikon{position:absolute;left:12px;top:8px;width:18px;height:18px;border-radius:50%;display:inline-flex;align-items:center;
justify-content:center;font-size:11px;font-weight:700;color:#fff}
li.kotu{background:var(--kotu-z)}li.kotu .ikon{background:var(--kotu)}
li.dikkat{background:var(--dikkat-z)}li.dikkat .ikon{background:#fab219;color:#0b0b0b}
li.notr{background:var(--notr-z)}li.notr .ikon{background:var(--soluk)}
.tamam{color:var(--iyi)}
figure.kart{margin:12px 0;background:var(--yuzey);border:1px solid var(--cizgi);border-radius:10px;padding:12px 14px}
figcaption{display:flex;flex-direction:column;gap:2px;margin-bottom:6px}
figcaption span{color:var(--ikincil);font-size:13px}
.lejant{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:13px;color:var(--ikincil);margin:4px 0 2px}
.lejant i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px}
svg.grafik{width:100%;height:auto;display:block;overflow:visible}
svg .izgara{stroke:var(--izgara);stroke-width:1}
svg .taban{stroke:var(--taban);stroke-width:1}
svg .eksen{fill:var(--soluk);font-size:11px;font-variant-numeric:tabular-nums}
svg .dogrudan{fill:var(--ikincil);font-size:12px}
svg .cizgi{fill:none;stroke-width:2;stroke-linejoin:round;stroke-linecap:round}
svg .nokta{stroke:var(--yuzey);stroke-width:2}
svg .isabet{fill:transparent;cursor:default}
svg .dilim:hover,svg .isabet:hover{opacity:.85}
details{margin:6px 0 12px}
summary{cursor:pointer;color:var(--ikincil);font-size:14px}
ul.tanimlar{padding-left:20px;max-width:90ch}
#ipucu{position:fixed;pointer-events:none;background:var(--murekkep);color:var(--page);padding:5px 9px;border-radius:6px;font-size:12.5px;
z-index:10;max-width:320px;box-shadow:0 2px 8px rgba(0,0,0,.18)}
nav.sekmeler button{border-radius:999px;padding:7px 16px}
.magaza-basligi{border:none!important;margin-top:8px;font-size:24px}
h3.ay-basligi{margin:18px 0 6px}
.kutular.alti{grid-template-columns:repeat(auto-fit,minmax(165px,1fr))}
.kutu .deger.kucuk{font-size:16px;font-weight:600}
.degisim.iyi{color:var(--iyi)}.degisim.kotu{color:var(--kotu)}
.yuzde-cubuk{display:flex;gap:2px;height:36px;margin:10px 0 6px}
.yuzde-cubuk span{display:flex;align-items:center;padding-left:10px;font-weight:600;font-size:14px;color:#fff;min-width:0;overflow:hidden;white-space:nowrap}
.yuzde-cubuk span:first-child{border-radius:8px 0 0 8px}.yuzde-cubuk span:last-child{border-radius:0 8px 8px 0}
.ucluk{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:12px}
.ikilik{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:12px}
.ucluk figure.kart,.ikilik figure.kart{margin:0}
svg .zirve{fill:var(--murekkep);font-size:12px;font-weight:600}
table.dar{width:auto;min-width:50%}
table.metinli2 td:first-child{white-space:normal;min-width:180px}
details.genel-ozet{margin:4px 0 8px}
.filtre{display:flex;flex-wrap:wrap;gap:8px 14px;align-items:flex-end;background:var(--yuzey);border:1px solid var(--cizgi);
border-radius:10px;padding:10px 12px;margin:8px 0 6px}
.filtre label{display:flex;flex-direction:column;gap:2px;font-size:12.5px;color:var(--ikincil)}
.filtre select,.filtre input{font:inherit;font-size:14px;padding:5px 8px;border-radius:8px;border:1px solid var(--cizgi);background:var(--kart);
color:var(--murekkep)}
.filtre .hizli{display:flex;flex-wrap:wrap;gap:6px}
.filtre .hizli button{font:inherit;font-size:13.5px;padding:5px 12px;border-radius:999px;border:1px solid var(--cizgi);background:var(--kart);
color:var(--murekkep);cursor:pointer}
.filtre .hizli button[aria-pressed="true"]{background:var(--murekkep);color:var(--page);border-color:var(--murekkep)}
p.aralik{margin:0 0 4px}
details.akordiyon{border:1px solid var(--cizgi);border-radius:10px;background:var(--kart);padding:0 12px;margin:10px 0}
details.akordiyon>summary{padding:10px 0;font-weight:600;color:var(--murekkep);font-size:14.5px}
details.akordiyon[open]{padding-bottom:8px}
details.akordiyon[open]>summary{border-bottom:1px solid var(--cizgi);margin-bottom:6px}
details.akordiyon .tablo-kap{border-radius:8px}
@media (max-width:420px){.ikilik,.ucluk{grid-template-columns:1fr}}
@media print{nav.sekmeler{display:none}section[data-panel]{display:block!important}}
"""

JS = """
(function(){
var b=[].slice.call(document.querySelectorAll('[data-sekme]')),p=[].slice.call(document.querySelectorAll('[data-panel]'));
function g(id){b.forEach(function(x){x.setAttribute('aria-selected',x.dataset.sekme===id?'true':'false')});
p.forEach(function(x){x.hidden=x.dataset.panel!==id});try{localStorage.setItem('paketrapor-sekme',id)}catch(e){}}
b.forEach(function(x){x.addEventListener('click',function(){g(x.dataset.sekme)})});
var s=null;try{s=localStorage.getItem('paketrapor-sekme')}catch(e){}
g(b.some(function(x){return x.dataset.sekme===s})?s:(b[0]&&b[0].dataset.sekme));
var t=document.getElementById('ipucu');
function k(ev){var h=ev.target.closest&&ev.target.closest('[data-t]');if(!h){t.hidden=true;return}
t.textContent=h.getAttribute('data-t');t.hidden=false;var x=ev.clientX+14,y=ev.clientY+14,w=t.offsetWidth,hh=t.offsetHeight;
if(x+w>innerWidth-8)x=ev.clientX-w-14;if(y+hh>innerHeight-8)y=ev.clientY-hh-14;t.style.left=x+'px';t.style.top=y+'px'}
document.addEventListener('mousemove',k);document.addEventListener('click',k);
})();
"""


ETK_JS = r"""
(function(){
var kaynak=document.getElementById('etk-veri');if(!kaynak)return;
var V=JSON.parse(kaynak.textContent);
var AY=['Oca','Şub','Mar','Nis','May','Haz','Tem','Ağu','Eyl','Eki','Kas','Ara'];
var AYU=['Ocak','Şubat','Mart','Nisan','Mayıs','Haziran','Temmuz','Ağustos','Eylül','Ekim','Kasım','Aralık'];
var AYY=["Ocak'a","Şubat'a","Mart'a","Nisan'a","Mayıs'a","Haziran'a","Temmuz'a","Ağustos'a","Eylül'e","Ekim'e","Kasım'a","Aralık'a"];
var PL=[{k:'ty',ad:'Trendyol Go',r:'--ty'},{k:'ys',ad:'Yemeksepeti',r:'--ys'}];
var M=V.magazalar.map(function(x,i){x.i=i;return x}).filter(function(x){return x.d});
if(!M.length)return;
// ------------------------------------------------ biçim
function ok_(x){return x!=null&&isFinite(x)}
function nf(x,d){if(!ok_(x))return '—';d=d||0;return Number(x).toLocaleString('tr-TR',{minimumFractionDigits:d,maximumFractionDigits:d})}
function tl(x,d){var s=nf(x,d);return s==='—'?s:s+' TL'}
function yz(x,d){return ok_(x)?'%'+nf(x*100,d==null?1:d):'—'}
function kat(x){return ok_(x)?nf(x,1)+'x':'—'}
function or(a,b){return b?a/b:NaN}
function esc(s){return String(s).replace(/[&<>"']/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]})}
function pad(n){return(n<10?'0':'')+n}
function dt(s){var p=s.split('-');return new Date(+p[0],p[1]-1,+p[2])}
function iso(D){return D.getFullYear()+'-'+pad(D.getMonth()+1)+'-'+pad(D.getDate())}
function aySonu(y,m){return new Date(y,m+1,0)}
function et(b,s){var B=dt(b),S=dt(s);if(B.getMonth()===S.getMonth())return b===s?B.getDate()+' '+AY[B.getMonth()]:B.getDate()+'–'+S.getDate()+' '+AY[B.getMonth()];
return B.getDate()+' '+AY[B.getMonth()]+' – '+S.getDate()+' '+AY[S.getMonth()]}
function gunMetni(s){var D=dt(s);return D.getDate()+' '+AY[D.getMonth()]+' '+D.getFullYear()}
function kisalt(s,n){return s.length>n?s.slice(0,n-1)+'…':s}
// ------------------------------------------------ durum
var st={m:M[0].i,bas:V.bas,bit:V.son,grup:'oto'};
(function(){var en=-1;M.forEach(function(x){var t=0;x.d.donem.forEach(function(p){PL.forEach(function(pl){if(p[pl.k]&&p[pl.k].sip)t+=p[pl.k].sip})});if(t>en){en=t;st.m=x.i}})})();
try{var kay=JSON.parse(localStorage.getItem('paketrapor-filtre')||'null');
if(kay){if(M.some(function(x){return x.i===kay.m}))st.m=kay.m;if(kay.bas>=V.bas&&kay.bas<=V.son)st.bas=kay.bas;if(kay.bit>=V.bas&&kay.bit<=V.son)st.bit=kay.bit;
if(['oto','donem','ay'].indexOf(kay.grup)>=0)st.grup=kay.grup}}catch(e){}
var acik={};
function mag(){return V.magazalar[st.m]}
// ------------------------------------------------ veri yardımcıları
function sec(d){return d.donem.filter(function(p){return p.b>=st.bas&&p.s<=st.bit})}
function gunSay(ps){return ps.reduce(function(t,p){return t+p.g},0)}
function v(p,pl,k){var x=p[pl];return x&&x[k]!=null?x[k]:0}
function top(ps,pl,k){var t=0;ps.forEach(function(p){if(pl)t+=v(p,pl,k);else PL.forEach(function(q){t+=v(p,q.k,k)})});return t}
function var_(ps,pl){return ps.some(function(p){return p[pl]&&p[pl].sip!=null})}
function ek(ps,g,k){var t=0;ps.forEach(function(p){if(p[g]&&p[g][k]!=null)t+=p[g][k]});return t}
function ekVar(ps,g,k){return ps.some(function(p){return p[g]&&p[g][k]!=null})}
function topla(ps,pl){var q={g:gunSay(ps),rekx:false};['sip','brut','kamp','kom','rek','dig','kal','ad','pt','dus','yor','kli','kmal','yeni','don'].forEach(function(k){q[k]=top(ps,pl,k)});
ps.forEach(function(p){PL.forEach(function(x){if((!pl||pl===x.k)&&p[x.k]&&p[x.k].rekx)q.rekx=true})});return q}
function kovala(ps){var ay=st.grup==='ay'||(st.grup==='oto'&&gunSay(ps)>100);
if(!ay)return ps.map(function(p){return{et:et(p.b,p.s),ps:[p],b:p.b,s:p.s}});
var yillar={};ps.forEach(function(p){yillar[p.b.slice(0,4)]=1});var cokYil=Object.keys(yillar).length>1;
var out=[],son=null;ps.forEach(function(p){var k=p.b.slice(0,7);if(!son||son.k!==k){var D=dt(p.b);son={k:k,et:AY[D.getMonth()]+(cokYil?' '+String(D.getFullYear()).slice(2):''),ps:[],b:p.b,s:p.s};out.push(son)}
son.ps.push(p);son.s=p.s});return out}
function aralikMetni(ps){if(!ps.length)return 'seçilen aralıkta tam dönem yok';var g=gunSay(ps);return gunMetni(ps[0].b)+' – '+gunMetni(ps[ps.length-1].s)+' ('+g+' gün)'}
function onceki(d,ps){if(!ps.length)return[];var g=gunSay(ps),o=d.donem.filter(function(p){return p.s<ps[0].b}),r=[],t=0;
for(var i=o.length-1;i>=0&&t<g;i--){r.unshift(o[i]);t+=o[i].g}return t>=g*0.8?r:[]}
function tamAylar(ps){if(!ps.length)return 0;var B=dt(ps[0].b),S=dt(ps[ps.length-1].s);if(B.getDate()!==1||S.getDate()!==aySonu(S.getFullYear(),S.getMonth()).getDate())return 0;
return (S.getFullYear()-B.getFullYear())*12+S.getMonth()-B.getMonth()+1}
function sonek(ps,pv){if(!pv.length)return '';var n=tamAylar(ps);if(n===1){var B=dt(pv[0].b);if(tamAylar(pv)===1)return AYY[B.getMonth()]+' göre'}
return 'önceki '+gunSay(pv)+' güne göre'}
// ------------------------------------------------ SVG grafikler
var W=720,H=250,SOL=64,UST=14,ALT=34,DAR=16;
function guzel(maks){if(!(maks>0))return[1,[0,1]];var us=Math.pow(10,Math.floor(Math.log(maks)/Math.LN10)),adim=us,cs=[1,2,2.5,5,10];
for(var i=0;i<cs.length;i++){adim=cs[i]*us;if(maks/adim<=5)break}var tepe=Math.ceil(maks/adim-1e-9)*adim,t=[];
for(var k=0;k<=Math.round(tepe/adim);k++)t.push(k*adim);return[tepe,t]}
function seyrek(n,adim){var r=[];for(var i=0;i<n;i++)r.push(i===0||i===n-1||(i%adim===0&&n-1-i>=adim/2));return r}
function iskelet(ets,a0,tepe,ticks,yfmt,w,h,goster){var ph=h-UST-ALT,n=ets.length,gw=(w-SOL-DAR)/Math.max(n,1);
var o=['<svg viewBox="0 0 '+w+' '+h+'" class="grafik" role="img">'];
ticks.forEach(function(t){var y=UST+ph*(1-(t-a0)/(tepe-a0));o.push('<line class="'+(t===a0?'taban':'izgara')+'" x1="'+SOL+'" x2="'+(w-DAR)+'" y1="'+y.toFixed(1)+'" y2="'+y.toFixed(1)+'"/>');
o.push('<text class="eksen" x="'+(SOL-8)+'" y="'+(y+4).toFixed(1)+'" text-anchor="end">'+esc(yfmt(t))+'</text>')});
var gos=goster||seyrek(n,Math.max(1,Math.ceil(n*62/(w-SOL-DAR))));
ets.forEach(function(e,i){if(e&&gos[i])o.push('<text class="eksen" x="'+(SOL+gw*(i+.5)).toFixed(1)+'" y="'+(h-12)+'" text-anchor="middle">'+esc(e)+'</text>')});return o}
function cubukYolu(x,y,w,h){if(h<=0)return '';var r=Math.min(4,w/2,h),a=y+h;if(r<=0)return 'M'+x+','+a+'V'+y+'H'+(x+w)+'V'+a+'Z';
return 'M'+x.toFixed(1)+','+a.toFixed(1)+'V'+(y+r).toFixed(1)+'Q'+x.toFixed(1)+','+y.toFixed(1)+' '+(x+r).toFixed(1)+','+y.toFixed(1)+'H'+(x+w-r).toFixed(1)+
'Q'+(x+w).toFixed(1)+','+y.toFixed(1)+' '+(x+w).toFixed(1)+','+(y+r).toFixed(1)+'V'+a.toFixed(1)+'Z'}
function hepsi(ser){var h=[];ser.forEach(function(s){s.d.forEach(function(x){if(ok_(x))h.push(x)})});return h}
function cizgi(ets,ser,yfmt,ifmt,opt){opt=opt||{};ifmt=ifmt||yfmt;var w=opt.w||W,h=opt.h||H,hs=hepsi(ser);if(!hs.length)return '';
var a0=opt.alt||0,g=guzel(Math.max.apply(null,hs)-a0),tepe=a0+g[0],ticks=g[1].map(function(t){return t+a0});
if(opt.ust&&opt.adim){tepe=opt.ust;ticks=[];for(var q=a0;q<=opt.ust+1e-9;q+=opt.adim)ticks.push(Math.round(q*100)/100)}
var ph=h-UST-ALT,gw=(w-SOL-DAR)/ets.length,X=function(i){return SOL+gw*(i+.5)},Y=function(x){return UST+ph*(1-(x-a0)/(tepe-a0))};
var o=iskelet(ets,a0,tepe,ticks,yfmt,w,h,opt.goster);
ser.forEach(function(s){var parca=[],yol=[];s.d.forEach(function(x,i){if(!ok_(x)){if(parca.length)yol.push(parca);parca=[]}else parca.push(X(i).toFixed(1)+','+Y(x).toFixed(1))});
if(parca.length)yol.push(parca);yol.forEach(function(p){o.push('<polyline class="cizgi" style="stroke:var('+s.r+')" points="'+p.join(' ')+'"/>')});
s.d.forEach(function(x,i){if(ok_(x)){o.push('<circle class="nokta" style="fill:var('+s.r+')" cx="'+X(i).toFixed(1)+'" cy="'+Y(x).toFixed(1)+'" r="3.5"/>');
o.push('<circle class="isabet" cx="'+X(i).toFixed(1)+'" cy="'+Y(x).toFixed(1)+'" r="12" data-t="'+esc(ets[i]+' · '+s.ad+': '+ifmt(x))+'"/>')}})});
o.push('</svg>');return o.join('')}
function gruplu(ets,ser,yfmt,ifmt,opt){opt=opt||{};ifmt=ifmt||yfmt;var w=opt.w||W,h=opt.h||H,hs=hepsi(ser);if(!hs.length)return '';
var g=guzel(Math.max.apply(null,hs)),tepe=g[0],ph=h-UST-ALT,n=ets.length,gw=(w-SOL-DAR)/Math.max(n,1),k=ser.length;
var genis=Math.min(gw*0.8,k*24),bw=Math.max(1.2,genis/k-(k>1?1:0)),o=iskelet(ets,0,tepe,g[1],yfmt,w,h,opt.goster);
for(var i=0;i<n;i++){var x0=SOL+gw*(i+.5)-genis/2;ser.forEach(function(s,j){var x=s.d[i];if(!ok_(x)||x<=0)return;var yh=ph*x/tepe;
o.push('<path class="dilim" style="fill:var('+s.r+')" d="'+cubukYolu(x0+j*genis/k,UST+ph-yh,bw,yh)+'" data-t="'+esc(ets[i]+' · '+s.ad+': '+ifmt(x))+'"/>')})}
o.push('</svg>');return o.join('')}
function yigin(ets,kat_,yfmt,opt){opt=opt||{};var w=opt.w||W,h=opt.h||H,n=ets.length;
var toplam=ets.map(function(_,i){return kat_.reduce(function(t,k){return t+Math.max(0,k.d[i]||0)},0)});
if(!toplam.some(function(x){return x>0}))return '';var g=guzel(Math.max.apply(null,toplam)),tepe=g[0],ph=h-UST-ALT,gw=(w-SOL-DAR)/Math.max(n,1),bw=Math.min(44,gw*0.62);
var o=iskelet(ets,0,tepe,g[1],yfmt,w,h,opt.goster);
for(var i=0;i<n;i++){var x0=SOL+gw*(i+.5)-bw/2,taban=UST+ph,dolu=kat_.filter(function(k){return(k.d[i]||0)>0});
dolu.forEach(function(k,j){var x=k.d[i],yh=ph*x/tepe,ust=taban-yh,bos=j<dolu.length-1?1.5:0;
var yol=j===dolu.length-1?cubukYolu(x0,ust,bw,yh):'M'+x0.toFixed(1)+','+taban.toFixed(1)+'V'+(ust+bos).toFixed(1)+'H'+(x0+bw).toFixed(1)+'V'+taban.toFixed(1)+'Z';
o.push('<path class="dilim" style="fill:var('+k.r+')" d="'+yol+'" data-t="'+esc(ets[i]+' · '+k.ad+': '+yfmt(x)+(toplam[i]?' ('+yz(x/toplam[i],0)+')':''))+'"/>');taban=ust})}
o.push('</svg>');return o.join('')}
function tekCubuk(ets,deg,renk,yfmt,ipuc,opt){opt=opt||{};var w=opt.w||W,h=opt.h||H,n=ets.length,hs=deg.filter(ok_);if(!hs.length)return '';
var g=guzel(Math.max.apply(null,hs)),tepe=g[0],ph=h-UST-ALT,gw=(w-SOL-DAR)/Math.max(n,1),bw=Math.max(1.5,Math.min(60,gw-2)),o=iskelet(ets,0,tepe,g[1],yfmt,w,h,opt.goster);
var en=-1,ei=-1;deg.forEach(function(x,i){if(ok_(x)&&x>en){en=x;ei=i}});
deg.forEach(function(x,i){if(!ok_(x)||x<=0)return;var yh=ph*x/tepe,x0=SOL+gw*i+(gw-bw)/2;
o.push('<path class="dilim" style="fill:var('+renk[i]+')" d="'+cubukYolu(x0,UST+ph-yh,bw,yh)+'" data-t="'+esc(ipuc[i])+'"/>');
if(opt.zirve&&i===ei)o.push('<text class="zirve" x="'+(x0+bw/2).toFixed(1)+'" y="'+(UST+ph-yh-6).toFixed(1)+'" text-anchor="middle">'+esc(yfmt(x))+'</text>')});
o.push('</svg>');return o.join('')}
function yatay(ogeler,fmt){var n=ogeler.length;if(!n)return '';var w=W,sol=250,sag=110,sat=26,h=n*sat+6,mx=Math.max.apply(null,ogeler.map(function(x){return x.v}));
var o=['<svg viewBox="0 0 '+w+' '+h+'" class="grafik" role="img">'];
ogeler.forEach(function(it,i){var y=3+i*sat,bw=mx>0?(w-sol-sag)*Math.max(0,it.v)/mx:0;
o.push('<text class="dogrudan" x="'+(sol-8)+'" y="'+(y+sat/2+4)+'" text-anchor="end">'+esc(kisalt(it.ad,36))+'</text>');
if(bw>0)o.push('<rect class="dilim" x="'+sol+'" y="'+(y+4)+'" width="'+bw.toFixed(1)+'" height="'+(sat-8)+'" rx="3" style="fill:var('+it.r+')" data-t="'+esc(it.t)+'"/>');
o.push('<text class="eksen" x="'+(sol+bw+6).toFixed(1)+'" y="'+(y+sat/2+4)+'">'+esc(fmt(it.v))+'</text>')});
o.push('</svg>');return o.join('')}
function lejant(ogeler){return '<div class="lejant">'+ogeler.map(function(x){return '<span><i style="background:var('+x.r+')"></i>'+esc(x.ad)+'</span>'}).join('')+'</div>'}
function fig(baslik,acik_,govde,lej){if(!govde)return '';return '<figure class="kart"><figcaption><b>'+esc(baslik)+'</b>'+(acik_?'<span>'+esc(acik_)+'</span>':'')+'</figcaption>'+(lej||'')+govde+'</figure>'}
function ham(s){return{h:s}}
function hucre(c){return c&&c.h!=null?c.h:esc(c==null?'—':c)}
function tablo(bas,sat,sag){sag=sag||[];var h=['<div class="tablo-kap"><table><thead><tr>'];
bas.forEach(function(b,i){h.push('<th class="'+(sag.indexOf(i)>=0?'r':'')+'">'+esc(b)+'</th>')});h.push('</tr></thead><tbody>');
sat.forEach(function(s){var kalin=s.kalin,c=s.c||s;h.push('<tr>'+c.map(function(x,i){var y=hucre(x);return '<td class="'+(sag.indexOf(i)>=0?'r':'')+'">'+(kalin?'<b>'+y+'</b>':y)+'</td>'}).join('')+'</tr>')});
h.push('</tbody></table></div>');return h.join('')}
function akordiyon(k,baslik,govde){if(!govde)return '';return '<details class="akordiyon" data-k="'+esc(k)+'"'+(acik[k]?' open':'')+'><summary>'+esc(baslik)+'</summary>'+govde+'</details>'}
function statik(ad){var mg=mag(),t=document.querySelector('template[data-statik="'+ad+'-'+mg.i+'"]');return t?akordiyon('s-'+ad,t.getAttribute('data-baslik'),t.innerHTML):''}
function kutu(baslik,deger,alt){return '<div class="kutu"><span class="etiket">'+esc(baslik)+'</span><span class="deger">'+esc(deger)+'</span>'+(alt||'')+'</div>'}
function okIsareti(f,iyi,metin,son){if(!ok_(f)||!son)return '';if(Math.abs(f)<1e-9)return '<span class="degisim">■ değişmedi '+esc(son)+'</span>';
var g=(f>0)===(iyi>0);return '<span class="degisim '+(g?'iyi':'kotu')+'">'+(f>0?'▲':'▼')+' '+esc(metin)+' '+esc(son)+'</span>'}
function notAlt(s){return '<span class="degisim">'+esc(s)+'</span>'}
function yuzdeFark(n,o,iyi,son){if(!ok_(n)||!ok_(o)||!o)return '';var f=n/o-1;return okIsareti(f,iyi,(f>0?'+':'−')+yz(Math.abs(f)),son)}
function puanFark(n,o,iyi,son){if(!ok_(n)||!ok_(o))return '';var f=(n-o)*100;return okIsareti(f,iyi,(f>0?'+':'−')+nf(Math.abs(f),1)+' puan',son)}
function tlFark(n,o,iyi,son){if(!ok_(n)||!ok_(o))return '';var f=n-o;return okIsareti(f,iyi,(f>0?'+':'−')+tl(Math.abs(f)),son)}
// ------------------------------------------------ filtre
function hizliAralik(t){var S=dt(V.son),y=S.getFullYear(),m=S.getMonth();if(S.getDate()!==aySonu(y,m).getDate()){m--;if(m<0){m=11;y--}}
var bit=iso(aySonu(y,m));if(bit>V.son)bit=V.son;var n={ay:1,'3ay':3,'6ay':6}[t];
if(t==='tum')return[V.bas,V.son];if(t==='yil'){var b=iso(new Date(dt(V.son).getFullYear(),0,1));return[b<V.bas?V.bas:b,V.son]}
var B=new Date(y,m-n+1,1),b2=iso(B);return[b2<V.bas?V.bas:b2,bit]}
function filtreHtml(){var h=['<label>Mağaza<select data-f="m">'];
M.forEach(function(x){h.push('<option value="'+x.i+'"'+(x.i===st.m?' selected':'')+'>'+esc(x.ad)+'</option>')});
h.push('</select></label><label>Başlangıç<input type="date" data-f="bas" min="'+V.bas+'" max="'+V.son+'" value="'+st.bas+'"></label>');
h.push('<label>Bitiş<input type="date" data-f="bit" min="'+V.bas+'" max="'+V.son+'" value="'+st.bit+'"></label><span class="hizli">');
[['ay','Son ay'],['3ay','Son 3 ay'],['6ay','Son 6 ay'],['yil','Yıl başından'],['tum','Tümü']].forEach(function(x){var r=hizliAralik(x[0]);
h.push('<button type="button" data-h="'+x[0]+'" aria-pressed="'+(r[0]===st.bas&&r[1]===st.bit?'true':'false')+'">'+x[1]+'</button>')});
h.push('</span><label>Grafiklerde<select data-f="grup">');[['oto','Otomatik'],['donem','Fatura dönemi'],['ay','Ay']].forEach(function(x){
h.push('<option value="'+x[0]+'"'+(st.grup===x[0]?' selected':'')+'>'+x[1]+'</option>')});h.push('</select></label>');return h.join('')}
// ------------------------------------------------ Özet sekmesi
var DAG=[['kal','Restorana kalan','--s1'],['kamp','İndirim ve kupon','--s2'],['kom','Komisyon (KDV dahil)','--s3'],['rek','Reklam','--s4'],['dig','Vergi, iade ve diğer','--s5']];
var TREND_B=['Dönem','Platform','Sipariş','Sipariş/gün','Brüt satış','Ort. sepet','Kampanya','Komisyon','Reklam','Vergi ve diğer','Restorana kalan','Kalan %'];
function trendSatir(e_,pad_,q){return[e_,pad_,nf(q.sip),nf(or(q.sip,q.g),1),tl(q.brut),tl(or(q.brut,q.sip)),tl(q.kamp),tl(q.kom),tl(q.rek)+(q.rekx?' *':''),tl(q.dig),tl(q.kal),yz(or(q.kal,q.brut))]}
function grupTablo(kov,ilk){var sat=[];kov.forEach(function(b){var n=0;PL.forEach(function(pl){if(var_(b.ps,pl.k)){sat.push(trendSatir(b.et,pl.ad,topla(b.ps,pl.k)));n++}});
if(n>1)sat.push({kalin:true,c:trendSatir(b.et,'Toplam',topla(b.ps,null))})});return tablo([ilk].concat(TREND_B.slice(1)),sat,[2,3,4,5,6,7,8,9,10,11])}
function aylik(ps){var out=[],son=null;ps.forEach(function(p){var k=p.b.slice(0,7);if(!son||son.k!==k){var D=dt(p.b);son={k:k,et:AYU[D.getMonth()]+' '+D.getFullYear(),ps:[]};out.push(son)}son.ps.push(p)});
out.forEach(function(x){var B=dt(x.ps[0].b),S=dt(x.ps[x.ps.length-1].s);if(B.getDate()!==1||S.getDate()!==aySonu(S.getFullYear(),S.getMonth()).getDate())x.et+=' ('+et(x.ps[0].b,x.ps[x.ps.length-1].s)+')'});return out}
function magazaTablosu(){var sat=V.magazalar.map(function(x){if(!x.d)return[x.ad,x.kod_ys?'Yemeksepeti ('+x.kod_ys+')':'—','0','0 TL','0 TL','0 TL','0 TL','0 TL','—'];
var q=sec(x.d),t=topla(q,null),pl=PL.filter(function(p){return var_(x.d.donem,p.k)}).map(function(p){return p.ad}).join(', ');
return[x.ad,pl,nf(t.sip),tl(t.brut),tl(t.kamp),tl(t.kom),tl(t.rek),tl(t.kal),yz(or(t.kal,t.brut))]});
return tablo(['Mağaza','Platform','Sipariş','Brüt satış','İndirim ve kupon','Komisyon','Reklam','Restorana kalan','Kalan %'],sat,[2,3,4,5,6,7,8])}
function metrik(ps){var t=topla(ps,null);return{sip:or(t.sip,t.g),brut:or(t.brut,t.g),ind:or(t.kamp,t.brut),kom:or(t.kom,t.brut),rek:t.rek,kal:or(t.kal,t.g)}}
function kpiOzet(d,ps){var pv=onceki(d,ps),n=metrik(ps),o=pv.length?metrik(pv):null,s=sonek(ps,pv),O=o||{};
return '<div class="kutular alti">'+[kutu('Günlük sipariş',nf(n.sip,1),yuzdeFark(n.sip,O.sip,1,s)),kutu('Günlük brüt satış',tl(n.brut),yuzdeFark(n.brut,O.brut,1,s)),
kutu('İndirim oranı',yz(n.ind),puanFark(n.ind,O.ind,-1,s)),kutu('Komisyon / brüt',yz(n.kom),puanFark(n.kom,O.kom,-1,s)),
kutu('Reklam',tl(n.rek),tlFark(n.rek,O.rek,-1,s)),kutu('Günlük restorana kalan',tl(n.kal),yuzdeFark(n.kal,O.kal,1,s))].join('')+'</div>'+
'<p class="not">İndirim oranı: restoranın karşıladığı indirim ve kuponların brüt satışa oranı. Reklam: aralıktaki reklam bedelinden restorana düşen kısım '+
'(Trendyol\'un karşıladığı kısım hariç). Restorana kalan: komisyon, indirim, reklam ve vergi kesintilerinden sonra.'+(s?' Karşılaştırma, seçilen aralıktan hemen önceki eşit uzunluktaki dönemlerle yapıldı.':'')+'</p>'}
function dagilim(mg,ps){var t=topla(ps,null);if(!(t.brut>0))return '';var kat_=DAG.map(function(x){return{ad:x[1],v:t[x[0]],r:x[2]}}),tp=0;kat_.forEach(function(k){tp+=Math.max(0,k.v)});
var h=['<div class="yuzde-cubuk">'];kat_.forEach(function(k){if(k.v<=0)return;var p=k.v/tp;h.push('<span style="flex:'+p.toFixed(5)+' 1 0;background:var('+k.r+');color:'+(k.r==='--s4'?'#0b0b0b':'#fff')+
'" data-t="'+esc(k.ad+': '+tl(k.v)+' ('+yz(p)+')')+'">'+(p>=0.05?esc(yz(p,0)):'')+'</span>')});h.push('</div>');
return fig(mg.ad+' · brüt satışın ('+tl(t.brut)+') dağılımı','İki platform birlikte, '+nf(t.g)+' günün toplamı: '+nf(t.sip)+' sipariş; günde ortalama '+nf(or(t.sip,t.g),1)+
' sipariş ve '+tl(or(t.brut,t.g))+' brüt satış. Çubuğun tamamı brüt satış (menü fiyatıyla, indirimden önce).',h.join('')+lejant(kat_))}
function trendBolumu(d,ps){var K=kovala(ps),E=K.map(function(b){return b.et}),h=[],birim=K.length&&K[0].ps.length>1||st.grup==='ay'?'ay':'fatura dönemi';
h.push('<h3>Eğilim</h3><p class="not">İki platform birlikte, '+birim+' başına günlük ortalama.</p><div class="ucluk">');
var Q=K.map(function(b){return topla(b.ps,null)});
h.push(fig('Sipariş / gün','',cizgi(E,[{ad:'Sipariş / gün',d:Q.map(function(q){return or(q.sip,q.g)}),r:'--s1'}],function(x){return nf(x)},function(x){return nf(x,1)},{w:380,h:210})));
h.push(fig('Restorana kalan / gün','',cizgi(E,[{ad:'Restorana kalan / gün',d:Q.map(function(q){return or(q.kal,q.g)}),r:'--s1'}],function(x){return tl(x)},null,{w:380,h:210})));
h.push(fig('İndirim oranı','',cizgi(E,[{ad:'İndirim oranı',d:Q.map(function(q){return q.brut?q.kamp/q.brut*100:NaN}),r:'--s1'}],function(x){return '%'+nf(x)},function(x){return '%'+nf(x,1)},{w:380,h:210})));
h.push('</div>');
var ser=PL.filter(function(pl){return var_(ps,pl.k)}).map(function(pl){return{ad:pl.ad,r:pl.r,d:K.map(function(b){return var_(b.ps,pl.k)?or(top(b.ps,pl.k,'sip'),gunSay(b.ps)):NaN})}});
h.push(fig('Platforma göre günlük sipariş',birim+' başına günlük ortalama.',cizgi(E,ser,function(x){return nf(x)},function(x){return nf(x,1)}),lejant(ser)));
var kat_=DAG.map(function(x){return{ad:x[1],r:x[2],d:Q.map(function(q){return or(q[x[0]],q.g)})}});
h.push(fig('Günlük brüt satış nereye gidiyor','İki platform birlikte, '+birim+' başına günlük ortalama TL. Çubuğun tamamı brüt satış.',yigin(E,kat_,function(x){return tl(x)}),lejant(kat_)));
var donemK=ps.map(function(p){return{et:et(p.b,p.s),ps:[p]}});
h.push(akordiyon('donem','Dönem dönem ('+ps.length+' fatura dönemi)',grupTablo(donemK,'Dönem')));
h.push(akordiyon('ayay','Ay ay',grupTablo(aylik(ps),'Ay')));
if(ps.some(function(p){return PL.some(function(pl){return p[pl.k]&&p[pl.k].rekx})}))h.push('<p class="not">* Yemeksepeti fatura özeti olmayan dönemlerde CPC reklam bedeli bilinmiyor.</p>');
h.push(statik('ay'));return h.join('')}
function musteriBolumu(ps){var K=kovala(ps),E=K.map(function(b){return b.et}),h=[];var pls=PL.filter(function(pl){return ps.some(function(p){return p[pl.k]&&p[pl.k].ad>0})});
if(!pls.length)return '<p class="not">Seçilen aralıkta değerlendirme verisi yok.</p>';
var oz=pls.map(function(pl){var q=topla(ps,pl.k);return pl.ad+': '+nf(q.ad)+' değerlendirme, ortalama '+(q.ad?nf(q.pt/q.ad,2):'—')+', '+nf(q.dus)+' düşük puan, değerlendirme oranı '+yz(or(q.ad,q.sip),0)});
h.push('<p>'+esc(oz.join('; '))+'.</p>');
function s(f){return pls.map(function(pl){return{ad:pl.ad,r:pl.r,d:K.map(function(b){var q=topla(b.ps,pl.k);return var_(b.ps,pl.k)?f(q):NaN})}})}
var puan=s(function(q){return q.ad?q.pt/q.ad:NaN}),mn=Math.min.apply(null,hepsi(puan).concat([5]));
h.push('<div class="ikilik">');
h.push(fig('Ortalama puan (5 üzerinden)','',cizgi(E,puan,function(x){return nf(x,1)},function(x){return nf(x,2)},{w:380,h:220,alt:Math.max(0,Math.min(4,Math.floor(mn*2-1)/2)),ust:5,adim:0.5}),lejant(puan)));
h.push(fig('Değerlendirme sayısı','',gruplu(E,s(function(q){return q.ad}),function(x){return nf(x)},null,{w:380,h:220}),lejant(puan)));
h.push(fig('Düşük puanlı değerlendirme (3 ve altı)','',gruplu(E,s(function(q){return q.dus}),function(x){return nf(x)},null,{w:380,h:220}),lejant(puan)));
h.push(fig('Değerlendirme oranı (değerlendirme / sipariş)','',cizgi(E,s(function(q){return q.sip&&q.ad?q.ad/q.sip*100:NaN}),function(x){return '%'+nf(x)},function(x){return '%'+nf(x,1)},{w:380,h:220}),lejant(puan)));
h.push('</div>');
var ysv=ps.some(function(p){return p.ys&&(p.ys.yeni||p.ys.don)});
if(ysv){var yeni=K.map(function(b){return top(b.ps,'ys','yeni')}),don=K.map(function(b){return top(b.ps,'ys','don')});
var kk=[{ad:'Yeni müşteri siparişi',r:'--s3',d:yeni},{ad:'Dönen müşteri siparişi',r:'--s2',d:don}];
h.push('<div class="ikilik">'+fig('Yemeksepeti: yeni ve dönen müşteri siparişleri','',yigin(E,kk,function(x){return nf(x)},{w:380,h:220}),lejant(kk))+
fig('Yemeksepeti: dönen müşteri oranı','',cizgi(E,[{ad:'Dönen oranı',r:'--s2',d:K.map(function(_,i){var t=yeni[i]+don[i];return t?don[i]/t*100:NaN})}],function(x){return '%'+nf(x)},function(x){return '%'+nf(x,1)},{w:380,h:220}))+'</div>')}
var sat=[];ps.forEach(function(p){pls.forEach(function(pl){if(!p[pl.k]||!p[pl.k].ad)return;var q=p[pl.k];
sat.push([et(p.b,p.s),pl.ad,nf(q.ad),q.ad?nf(q.pt/q.ad,2):'—',nf(q.dus),nf(q.yor),yz(or(q.ad,q.sip),0)])})});
h.push(akordiyon('algi','Dönem dönem değerlendirmeler',tablo(['Dönem','Platform','Değerlendirme','Ort. puan','Düşük puan','Yorumlu','Değerlendirme oranı'],sat,[2,3,4,5,6])));
return h.join('')}
function kampanyaYuku(ps){var K=kovala(ps),E=K.map(function(b){return b.et}),h=[],pls=PL.filter(function(pl){return var_(ps,pl.k)});
function s(f){return pls.map(function(pl){return{ad:pl.ad,r:pl.r,d:K.map(function(b){return var_(b.ps,pl.k)?f(topla(b.ps,pl.k)):NaN})}})}
var oran_=s(function(q){return q.brut?q.kmal/q.brut*100:NaN});var T=K.map(function(b){var q=topla(b.ps,null);return q.brut?q.kmal/q.brut*100:NaN});
var oranT=oran_.concat([{ad:'İki platform',r:'--s1',d:T}]);
h.push(fig('Kampanya maliyeti / brüt satış','Restoranın karşıladığı indirim ve kuponların aynı platformdaki brüt satışa oranı.',cizgi(E,oranT,function(x){return '%'+nf(x)},function(x){return '%'+nf(x,1)}),lejant(oranT)));
h.push('<div class="ikilik">');
h.push(fig('Kampanya maliyeti (TL)','',gruplu(E,s(function(q){return q.kmal}),function(x){return tl(x)},null,{w:380,h:220}),lejant(oran_)));
h.push(fig('Kampanyalı sipariş payı','',cizgi(E,s(function(q){return q.sip?q.kli/q.sip*100:NaN}),function(x){return '%'+nf(x)},function(x){return '%'+nf(x,1)},{w:380,h:220}),lejant(oran_)));
h.push('</div>');
var sat=[];ps.forEach(function(p){pls.forEach(function(pl){var q=p[pl.k];if(!q||!q.sip)return;sat.push([et(p.b,p.s),pl.ad,nf(q.sip),yz(or(q.kli,q.sip),0),tl(q.kmal),yz(or(q.kmal,q.brut),1)])})});
h.push(akordiyon('kyuk','Dönem dönem kampanya yükü tablosu',tablo(['Dönem','Platform','Sipariş','Kampanyalı sipariş','Kampanya maliyeti','Maliyet / brüt satış'],sat,[2,3,4,5])));
return h.join('')}
function ozetHtml(){var mg=mag(),d=mg.d,ps=sec(d),h=[];
h.push('<p class="aralik not">Seçilen aralığa tamamen giren fatura dönemleri: <b>'+esc(aralikMetni(ps))+'</b></p>');
h.push('<h3>Mağazalar</h3>'+magazaTablosu());
if(!ps.length)return h.join('');
h.push('<h3 class="ay-basligi">'+esc(mg.ad)+'</h3><p class="alt-baslik">'+esc(mg.kimlik)+'</p>');
h.push(kpiOzet(d,ps));h.push(dagilim(mg,ps));h.push(trendBolumu(d,ps));
h.push('<h2>Müşteri</h2>'+musteriBolumu(ps));h.push('<h2>Dönem dönem kampanya yükü</h2>'+kampanyaYuku(ps));return h.join('')}
// ------------------------------------------------ Reklam ve kampanya sekmesi
function pazarlamaHtml(){var mg=mag(),d=mg.d,ps=sec(d),h=[];
h.push('<p class="aralik not">'+esc(mg.ad)+' · seçilen aralığa tamamen giren fatura dönemleri: <b>'+esc(aralikMetni(ps))+'</b></p>');
if(!ps.length)return h.join('');
var K=kovala(ps),E=K.map(function(b){return b.et}),birim=K[0].ps.length>1||st.grup==='ay'?'ay':'fatura dönemi';
var t=topla(ps,null),pv=onceki(d,ps),o=pv.length?topla(pv,null):null,son=sonek(ps,pv);
var tyHar=ek(ps,'tyr','har'),tyCiro=ek(ps,'tyr','ciro'),tySat=ek(ps,'tyr','sat'),tySip=top(ps,'ty','sip'),ysCpc=ek(ps,'ysr','cpc'),ysJok=ek(ps,'ysr','jok'),ysSip=top(ps,'ys','sip');
var k=[kutu('Kampanya maliyeti',tl(t.kamp),notAlt('brütün '+yz(or(t.kamp,t.brut)))+(o?puanFark(or(t.kamp,t.brut),or(o.kamp,o.brut),-1,son):'')),
kutu('Reklam maliyeti',tl(t.rek),notAlt('brütün '+yz(or(t.rek,t.brut),2))+(o?puanFark(or(t.rek,t.brut),or(o.rek,o.brut),-1,son):'')),
kutu('Kampanya + reklam / brüt',yz(or(t.kamp+t.rek,t.brut)),notAlt('toplam '+tl(t.kamp+t.rek))+(o?puanFark(or(t.kamp+t.rek,t.brut),or(o.kamp+o.rek,o.brut),-1,son):''))];
if(tyHar>0)k.push(kutu('Trendyol reklam: ciro / harcama',kat(or(tyCiro,tyHar)),notAlt(tl(tyHar)+' harcama, '+tl(tyCiro)+' reklam cirosu')));
if(tyHar>0)k.push(kutu('Reklamdan gelen Trendyol siparişi',yz(or(tySat,tySip),0),notAlt(nf(tySat)+' / '+nf(tySip)+' sipariş')));
if(ysCpc>0)k.push(kutu('Yemeksepeti sipariş başına reklam',tl(or(ysCpc+ysJok,ysSip),1),notAlt('CPC '+tl(ysCpc)+(ysJok?' + Joker '+tl(ysJok):''))));
h.push('<div class="kutular alti">'+k.join('')+'</div>');
h.push('<p class="not">Kampanya: restoranın karşıladığı indirim ve kuponlar. Reklam: restorana düşen reklam bedeli (Trendyol\'da kesilen Reklam Bedeli, '+
'Yemeksepeti\'nde CPC + Joker, KDV dahil).</p>');
var kat_=[{ad:'Trendyol kampanya',r:'--ty',k:'ty',f:'kamp'},{ad:'Yemeksepeti kampanya',r:'--ys',k:'ys',f:'kamp'},{ad:'Trendyol reklam',r:'--ty2',k:'ty',f:'rek'},{ad:'Yemeksepeti reklam',r:'--ys2',k:'ys',f:'rek'}]
.filter(function(x){return top(ps,x.k,x.f)>0}).map(function(x){x.d=K.map(function(b){return top(b.ps,x.k,x.f)});return x});
h.push(fig('Kampanya ve reklam maliyeti',birim+' toplamı, TL.',yigin(E,kat_,function(x){return tl(x)}),lejant(kat_)));
var Q=K.map(function(b){return topla(b.ps,null)});
var or_=[{ad:'Kampanya + reklam',r:'--s1',d:Q.map(function(q){return q.brut?(q.kamp+q.rek)/q.brut*100:NaN})},{ad:'Kampanya',r:'--s2',d:Q.map(function(q){return q.brut?q.kamp/q.brut*100:NaN})},
{ad:'Reklam',r:'--s4',d:Q.map(function(q){return q.brut?q.rek/q.brut*100:NaN})}];
h.push(fig('Brüt satışa oranı','İki platform birlikte.',cizgi(E,or_,function(x){return '%'+nf(x)},function(x){return '%'+nf(x,1)}),lejant(or_)));
// reklam etkisi
h.push('<h2>Reklamların etkisi</h2>');
if(tyHar>0){h.push('<h3>Trendyol Go</h3><div class="ikilik">');
var hr=[{ad:'Reklam harcaması',r:'--s1',d:K.map(function(b){return ek(b.ps,'tyr','har')})},{ad:'Restoranın payı',r:'--s4',d:K.map(function(b){return ek(b.ps,'tyr','mal')})}];
h.push(fig('Reklam harcaması ve restoranın payı','Harcamanın Trendyol\'un karşıladığı kısmı restorana faturalanmaz.',gruplu(E,hr,function(x){return tl(x)},null,{w:380,h:220}),lejant(hr)));
var rs=[{ad:'Reklamdan gelen',r:'--s4',d:K.map(function(b){return ek(b.ps,'tyr','sat')})},{ad:'Diğer Trendyol siparişi',r:'--ty',d:K.map(function(b){return Math.max(0,top(b.ps,'ty','sip')-ek(b.ps,'tyr','sat'))})}];
h.push(fig('Trendyol siparişleri: reklamdan gelen ve diğer','Reklamdan satış: reklam raporunun reklama atfettiği siparişler.',yigin(E,rs,function(x){return nf(x)},{w:380,h:220}),lejant(rs)));
h.push(fig('Reklam cirosu / harcama','Harcanan her 1 TL\'nin getirdiği reklam cirosu.',cizgi(E,[{ad:'Ciro / harcama',r:'--s4',d:K.map(function(b){var x=ek(b.ps,'tyr','har');return x?ek(b.ps,'tyr','ciro')/x:NaN})}],function(x){return nf(x)+'x'},function(x){return nf(x,1)+'x'},{w:380,h:220})));
h.push(fig('Tıklama oranı','Tıklama / gösterim.',cizgi(E,[{ad:'Tıklama oranı',r:'--s1',d:K.map(function(b){var g=ek(b.ps,'tyr','gos');return g?ek(b.ps,'tyr','tik')/g*100:NaN})}],function(x){return '%'+nf(x,1)},function(x){return '%'+nf(x,2)},{w:380,h:220})));
h.push('</div>');
var gl=d.gun.filter(function(g){return g[0]>=ps[0].b&&g[0]<=ps[ps.length-1].s});
var rk=gl.filter(function(g){return g[5]>0}),rz=gl.filter(function(g){return !(g[5]>0)});
function ort(a,i){return a.length?a.reduce(function(t,g){return t+(g[i]||0)},0)/a.length:NaN}
if(rk.length&&rz.length){var et2=['Reklamsız ('+rz.length+' gün)','Reklamlı ('+rk.length+' gün)'],rn=['--s1','--s4'];
h.push('<div class="ikilik">'+fig('Günlük Trendyol siparişi','Reklamlı ve reklamsız günlerin ortalaması.',tekCubuk(et2,[ort(rz,1),ort(rk,1)],rn,function(x){return nf(x,1)},[et2[0]+': '+nf(ort(rz,1),1)+' sipariş',et2[1]+': '+nf(ort(rk,1),1)+' sipariş'],{w:380,h:220,zirve:true}))+
fig('Günlük restorana kalan (Trendyol)','Reklam bedeli düşülmeden önce; reklamlı günlerde ortalama harcama '+tl(ort(rk,5))+'.',tekCubuk(et2,[ort(rz,3),ort(rk,3)],rn,function(x){return tl(x)},[et2[0]+': '+tl(ort(rz,3)),et2[1]+': '+tl(ort(rk,3))],{w:380,h:220,zirve:true}))+'</div>'+
'<p class="not">Aradaki farkın bir kısmı aynı günlerdeki kampanyalardan ve mevsimden gelebilir.</p>')}
if(gl.length){var TUR=[['Reklamsız gün','--s1'],['Tek günlük reklam','--s2'],['Sürekli reklam günü','--s3']],GN=['Paz','Pzt','Sal','Çar','Per','Cum','Cmt'];
var ets=gl.map(function(g){var D=dt(g[0]);return D.getDate()+' '+AY[D.getMonth()]}),gos=gl.map(function(g,i){return i===0||dt(g[0]).getDate()===1});
var turVar={};gl.forEach(function(g){turVar[g[7]]=1});
h.push(fig('Günlük sipariş ve reklam günleri','İki platformun toplam siparişi; renk o gün Trendyol reklamı olup olmadığını gösterir.',
tekCubuk(ets,gl.map(function(g){return g[1]+g[2]}),gl.map(function(g){return TUR[g[7]][1]}),function(x){return nf(x)},
gl.map(function(g){var D=dt(g[0]);return D.getDate()+' '+AY[D.getMonth()]+' '+GN[D.getDay()]+': '+(g[1]+g[2])+' sipariş (Trendyol '+g[1]+', Yemeksepeti '+g[2]+')'+(g[5]>0?' · '+TUR[g[7]][0].toLowerCase()+', '+tl(g[5]):'')}),{goster:gos,zirve:true}),
lejant(Object.keys(turVar).map(function(x){return{ad:TUR[x][0],r:TUR[x][1]}}))))}
var sat=[];ps.forEach(function(p){var x=p.tyr;if(!x)return;sat.push([et(p.b,p.s),x.rg+'/'+p.g,tl(x.har),tl(x.mal),nf(x.gos),nf(x.tik),yz(or(x.tik,x.gos),1),nf(x.sat),tl(x.ciro),kat(or(x.ciro,x.har)),nf(x.yeni),nf(x.tys),yz(or(x.sat,x.tys),0)])});
h.push(akordiyon('tyrek','Trendyol reklam tablosu (dönem dönem)',tablo(['Dönem','Reklamlı gün','Harcama','Restoranın payı','Gösterim','Tıklama','Tıklama oranı','Reklamdan satış','Reklam cirosu','Ciro / harcama','Yeni müşteri','Tüm Trendyol siparişi','Reklamın payı'],sat,[1,2,3,4,5,6,7,8,9,10,11,12])));
h.push(statik('tekil'));h.push(statik('surekli'))}
if(ekVar(ps,'ysr','cpc')){h.push('<h3>Yemeksepeti</h3><div class="ikilik">');
var yk=[{ad:'CPC bedeli',r:'--s2',d:K.map(function(b){return ek(b.ps,'ysr','cpc')})},{ad:'Joker reklam',r:'--s5',d:K.map(function(b){return ek(b.ps,'ysr','jok')})}].filter(function(x){return x.d.some(function(y){return y>0})});
h.push(fig('Yemeksepeti reklam bedeli','KDV dahil, '+birim+' toplamı.',yigin(E,yk,function(x){return tl(x)},{w:380,h:220}),lejant(yk)));
h.push(fig('Sipariş başına reklam bedeli','(CPC + Joker) / Yemeksepeti siparişi.',cizgi(E,[{ad:'Sipariş başına',r:'--s2',d:K.map(function(b){var s_=top(b.ps,'ys','sip');return s_?(ek(b.ps,'ysr','cpc')+ek(b.ps,'ysr','jok'))/s_:NaN})}],function(x){return tl(x)},function(x){return tl(x,1)},{w:380,h:220})));
if(ekVar(ps,'ysr','gor'))h.push(fig('Günlük görüntülenme ve menüye geçiş','',gruplu(E,[{ad:'Görüntülenme / gün',r:'--s1',d:K.map(function(b){var x=b.ps.filter(function(p){return p.ysr&&p.ysr.gor!=null});return x.length?ek(x,'ysr','gor')/gunSay(x):NaN})},
{ad:'Menü görüntüleme / gün',r:'--s2',d:K.map(function(b){var x=b.ps.filter(function(p){return p.ysr&&p.ysr.menu!=null});return x.length?ek(x,'ysr','menu')/gunSay(x):NaN})}],function(x){return nf(x)},null,{w:380,h:220}),
lejant([{ad:'Görüntülenme / gün',r:'--s1'},{ad:'Menü görüntüleme / gün',r:'--s2'}])));
if(ekVar(ps,'cpc','sip')){var cs=[{ad:'Reklamdan gelen',r:'--s4',d:K.map(function(b){return ekVar(b.ps,'cpc','sip')?ek(b.ps,'cpc','sip'):NaN})},
{ad:'Diğer Yemeksepeti siparişi',r:'--ys',d:K.map(function(b){var x=b.ps.filter(function(p){return p.cpc});return x.length?Math.max(0,top(x,'ys','sip')-ek(x,'cpc','sip')):NaN})}];
h.push(fig('CPC kampanyası: reklamdan gelen sipariş','CPC kampanya raporunun bulunduğu dönemler.',yigin(E,cs,function(x){return nf(x)},{w:380,h:220}),lejant(cs)))}
h.push('</div>');
var sat2=[];ps.forEach(function(p){var x=p.ysr;if(!x)return;sat2.push([et(p.b,p.s),tl(x.cpc),tl(x.jok),nf(or(x.gor,p.g)),nf(or(x.menu,p.g)),yz(or(x.menu,x.gor),1),nf(x.sepet),nf(x.sip),yz(or(x.sip,x.menu),1),tl(or(x.cpc,x.sip),1)])});
h.push(akordiyon('ysrek','Yemeksepeti reklam tablosu (dönem dönem)',tablo(['Dönem','CPC (KDV dahil)','Joker','Görüntülenme/gün','Menü görüntüleme/gün','Menüye geçiş','Sepete eklenen','Sipariş','Menüden siparişe','Sipariş başına CPC'],sat2,[1,2,3,4,5,6,7,8,9])));
var sat3=[];ps.forEach(function(p){var x=p.cpc;if(!x)return;sat3.push([et(p.b,p.s),nf(x.akt),nf(x.tik),nf(x.sip),yz(or(x.sip,x.tik),1),tl(x.ciro),tl(x.mal,2),kat(or(x.ciro,x.mal)),tl(or(x.mal,x.tik),2),tl(or(x.mal,x.sip),2)])});
if(sat3.length)h.push(akordiyon('cpc','Yemeksepeti CPC kampanya performansı',tablo(['Dönem','Aktif gün','Menü tıklama','Reklam siparişi','Dönüşüm','Reklam cirosu','Harcama (KDV hariç)','ROAS','Tıklama başı','Sipariş başı'],sat3,[1,2,3,4,5,6,7,8,9])))}
// kampanya katkısı
h.push('<h2>Kampanyaların katkısı</h2>');
var b0=ps[0].b,s0=ps[ps.length-1].s,kk=d.kamp.filter(function(x){return x.son>=b0&&x.ilk<=s0}).sort(function(a,b){return (b.mal||0)-(a.mal||0)});
if(!kk.length){h.push('<p class="not">Seçilen aralıkta restoranın karşıladığı kampanya yok.</p>');return h.join('')}
h.push('<p class="not">Aralıkla kesişen kampanyalar; değerler kampanyanın bütün süresine aittir. Günlük sipariş: o platformdaki bütün siparişlerin '+
'kampanyadan önce, süresince ve sonra günlük ortalaması (7 günden kısa aralık hesaplanmadı). Aynı dönemde başka kampanya ya da reklam değiştiyse fark yalnız bu kampanyaya ait değildir.</p>');
var pad2={ty:'Trendyol',ys:'Yemeksepeti'},renk={ty:'--ty',ys:'--ys'},ilk15=kk.filter(function(x){return x.mal>0}).slice(0,15);
h.push(fig('Kampanya maliyeti (restoranın karşıladığı)','En yüksek '+ilk15.length+' kampanya; renk platformu gösterir.',yatay(ilk15.map(function(x){return{ad:x.ad,v:x.mal,r:renk[x.p],
t:x.ad+' ('+pad2[x.p]+', '+gunMetni(x.ilk)+' – '+gunMetni(x.son)+'): '+nf(x.sip)+' sipariş, kampanyalı satış '+tl(x.sat)+', maliyet '+tl(x.mal)+' ('+yz(x.mo)+'), sipariş başı '+tl(x.sb)}}),function(x){return tl(x)}),
lejant(PL.filter(function(pl){return ilk15.some(function(x){return x.p===pl.k})}))));
var etk=kk.filter(function(x){return ok_(x.once)&&ok_(x.sira)}).slice(0,8);
if(etk.length){var ad=etk.map(function(x){return kisalt(x.ad,13)}),ser=[{ad:'Önce',r:'--s5',d:etk.map(function(x){return x.once})},{ad:'Süresince',r:'--s3',d:etk.map(function(x){return x.sira})},{ad:'Sonra',r:'--s4',d:etk.map(function(x){return x.sonra})}];
h.push(fig('Kampanyadan önce, süresince ve sonra günlük sipariş','Maliyeti en yüksek '+etk.length+' kampanya; aynı platformun bütün siparişleri.',gruplu(ad.map(function(x,i){return x}),ser,function(x){return nf(x)},function(x){return nf(x,1)},{goster:ad.map(function(){return true})}),lejant(ser)))}
var pay=[{ad:'Kampanyalı sipariş payı',r:'--s3',d:etk.map(function(x){return x.pay*100})}];
var sat4=kk.map(function(x){return[x.ad,pad2[x.p],gunMetni(x.ilk)+' – '+gunMetni(x.son),nf(x.akt),nf(x.sip),yz(x.pay,0),tl(x.sat),x.mal?tl(x.mal):'—',x.mal?yz(x.mo):'—',x.mal?tl(x.sb):'—',tl(x.sk),tl(x.sd),nf(x.once,1),nf(x.sira,1),nf(x.sonra,1)]});
h.push(akordiyon('kamptab','Kampanya tablosu ('+kk.length+')',tablo(['Kampanya','Platform','Tarih','Aktif gün','Sipariş','Kampanyalı pay','Kampanyalı satış','Maliyet','Maliyet oranı','Sipariş başı','Sepet (kampanyalı)','Sepet (diğer)','Günlük sipariş: önce','sırasında','sonra'],sat4,[3,4,5,6,7,8,9,10,11,12,13,14])));
var pm=kk.reduce(function(t,x){return t+(x.pm||0)},0);if(pm>0)h.push('<p class="not">Platformun kendi karşıladığı indirim ve kuponlar (restorana maliyeti yok): '+esc(tl(pm))+'.</p>');
return h.join('')}
// ------------------------------------------------ çizim
var oz=document.querySelector('[data-etk="ozet"]'),pz=document.querySelector('[data-etk="pazarlama"]');
function ciz(){try{localStorage.setItem('paketrapor-filtre',JSON.stringify(st))}catch(e){}
var f=filtreHtml();[].forEach.call(document.querySelectorAll('[data-filtre]'),function(x){x.innerHTML=f});
if(oz)oz.innerHTML=ozetHtml();if(pz)pz.innerHTML=pazarlamaHtml()}
document.addEventListener('change',function(ev){var t=ev.target;if(!t.dataset||!t.dataset.f)return;var k=t.dataset.f;
if(k==='m')st.m=+t.value;else if(k==='grup')st.grup=t.value;else if(t.value){st[k]=t.value<V.bas?V.bas:t.value>V.son?V.son:t.value;if(st.bas>st.bit){var x=st.bas;st.bas=st.bit;st.bit=x}}ciz()});
document.addEventListener('click',function(ev){var b=ev.target.closest&&ev.target.closest('[data-h]');if(!b)return;var r=hizliAralik(b.dataset.h);st.bas=r[0];st.bit=r[1];ciz()});
document.addEventListener('toggle',function(ev){var t=ev.target;if(t.classList&&t.classList.contains('akordiyon'))acik[t.dataset.k]=t.open},true);
ciz()})();
"""


def uret(a, g, olusturma: datetime | None = None) -> str:
    # Sunucu UTC çalışır; Türkiye 2016'dan beri sabit UTC+3 (tzdata gerektirmez).
    olusturma = olusturma or datetime.now(timezone(timedelta(hours=3)))
    sekmeler, paneller, etk_son = etkilesim_html(a)
    genel = []
    for i, m in enumerate(a.magazalar):
        sid = f"m{i}"
        t = hesap.trend(a, m)
        tt = hesap.toplam_trend(t)
        uy = [u for u in a.uyarilar if u.magaza == m]
        plat = hesap.platformlar(a, m)
        if not tt.empty:
            genel.append([m, ", ".join(plat), sayi(tt["siparis"].sum()), tl(tt["brut"].sum()), tl(tt["kampanya"].sum()),
                          tl(tt["komisyon"].sum()), tl(tt["reklam"].sum()), tl(tt["kalan"].sum()), yuzde(oran(tt["kalan"].sum(), tt["brut"].sum())),
                          Ham(f'<span class="rozet {"kotu" if any(u.seviye == "hata" for u in uy) else "iyi"}">'
                              f'{sum(u.seviye == "hata" for u in uy)} hata, {sum(u.seviye == "uyari" for u in uy)} uyarı</span>')])
        else:
            no_ys = a.magaza_no.get(m, {}).get(YS, "")
            etiket_plat = f"Yemeksepeti ({no_ys})" if no_ys else "Hazır"
            genel.append([m, etiket_plat, "0", "0 TL", "0 TL", "0 TL", "0 TL", "0 TL", "—",
                          Ham('<span class="rozet">Veri bekleniyor</span>')])
        bolumler = [("fatura", "1. Fatura ve ödeme kontrolü", bolum_fatura(a, m)), ("trend", "2. Trend", bolum_trend(a, m, t, tt)),
                    ("algi", "3. Müşteri algısı", bolum_algi(a, m)), ("kampanya", "4. Kampanyaların etkisi", bolum_kampanya(a, m)),
                    ("reklam", "5. Reklamların etkisi", bolum_reklam(a, m))]
        if TY in a.magaza_no.get(m, {}) or (not a.ty_gecmis.empty and (a.ty_gecmis["magaza"] == m).any()):
            bolumler.append(("operasyon", "6. Trendyol sipariş operasyonu", bolum_operasyon(a, m)))
        ic = '<div class="icindekiler">' + "".join(f'<a href="#{sid}-{k}">{e(b)}</a>' for k, b, _ in bolumler) + "</div>"
        govde = "".join(f'<h2 id="{sid}-{k}">{e(b)}</h2>{h}' for k, b, h in bolumler)
        no = a.magaza_no.get(m, {})
        kimlik = [f"{'Trendyol mağaza no' if p == TY else 'Yemeksepeti şube'} {no[p]}" for p in (TY, YS) if p in no]
        alt = " · ".join(kimlik + [f"veri aralığı {gun(a.bas)} – {gun(a.son)} {a.son.year}"])
        sekmeler.append(f'<button type="button" data-sekme="{sid}" aria-selected="false">{e(m)}</button>')
        paneller.append(f'<section data-panel="{sid}"><h2 class="magaza-basligi">{e(m)}</h2>'
                        f'<p class="alt-baslik">{e(alt)}</p>{ay_kutulari(a, m)}'
                        f'<h4>Kontrol sonuçları</h4>{uyari_listesi(uy)}{ic}{govde}</section>')
    if len(a.magazalar) > 1:
        sekmeler.append('<button type="button" data-sekme="kars" aria-selected="false">Karşılaştırma</button>')
        paneller.append(f'<section data-panel="kars"><h2 class="magaza-basligi">Mağaza karşılaştırması</h2>{karsilastirma_paneli(a)}</section>')
    sekmeler.append('<button type="button" data-sekme="veri" aria-selected="false">Yöntem ve notlar</button>')
    paneller.append(f'<section data-panel="veri"><h2 class="magaza-basligi">Yöntem ve notlar</h2>{bolum_veri(a, g)}</section>')
    ortak = [u for u in a.uyarilar if not u.magaza]
    ozet = tablo(["Mağaza", "Platform", "Sipariş", "Brüt satış", "İndirim ve kupon", "Komisyon", "Reklam", "Restorana kalan", "Kalan %",
                  "Kontroller"], genel, sag=[2, 3, 4, 5, 6, 7, 8]) if genel else ""
    aralik = f"{a.bas.day} {AY_UZUN[a.bas.month - 1]} – {a.son.day} {AY_UZUN[a.son.month - 1]} {a.son.year}"
    platform_adlari = " ve ".join(p for p in (TY, YS) if not a.siparis.empty and (a.siparis["platform"] == p).any())
    return ("<!doctype html><html lang='tr'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>Paket servis raporu</title><style>{CSS}</style></head><body><div class='sayfa'>"
            f"<header><h1>Paket servis raporu</h1><p>{e(platform_adlari)} · {e(', '.join(a.magazalar))} · {e(aralik)} · "
            f"güncellendi {e(olusturma.strftime('%d.%m.%Y %H:%M'))}</p></header>"
            f"<nav class='sekmeler' aria-label='Mağazalar'>{''.join(sekmeler)}</nav>"
            f"{uyari_listesi(ortak) if ortak else ''}<details class='genel-ozet'><summary>Mağazalar, analiz aralığının tamamı</summary>{ozet}</details>"
            f"{''.join(paneller)}"
            f"</div><div id='ipucu' hidden></div>{etk_son}<script>{JS}</script></body></html>")
