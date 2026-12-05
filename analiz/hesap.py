"""Paket servis analizinin hesapları.

Beş amaç: fatura kontrolü, trend, müşteri algısı, kampanya etkisi, reklam etkisi.
Reklam (platformda öne çıkmak için ödenen bedel) ile kampanya (indirim/kupon) ayrı tutulur.

Dönemler platformların fatura dönemleridir: ayın 1–7, 8–14, 15–21, 22–28 ve 29–son günü.
İki platform da bu dönemlerle faturalıyor; dönemler aylara tam oturur.

Tutarlar KDV dahil karşılaştırılır: Trendyol hakedişi zaten KDV dahil; Yemeksepeti komisyonu ve
reklam ücretleri KDV hariç geldiği için %20 eklenir.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

from okuma import Girdi, sayilar, tarih_iso, tarih_tr

TY, YS = "Trendyol Go", "Yemeksepeti"
KDV = 0.20
AY = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
AY_UZUN = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
DUSUK_PUAN = 3.0  # bu puan ve altı "düşük" sayılır
YS_SUBE_ADLARI = {"pjz7": "Yerinde Pide", "ithr": "Yerinde Tandır", "qic4": "Kıymalı"}
TY_MAGAZA_ADLARI = {"479288": "Yerinde Tandır", "3046": "Yerinde Pide"}
BILINEN_MAGAZALAR = {
    "Kıymalı": {YS: "qic4"},
    "Yerinde Pide": {YS: "pjz7"},
    "Yerinde Tandır": {YS: "ithr", TY: "479288"},
}


# ---------------------------------------------------------------- dönemler

def donem_bas(d: date) -> date:
    return d.replace(day=1 if d.day <= 7 else 8 if d.day <= 14 else 15 if d.day <= 21 else 22 if d.day <= 28 else 29)


def donem_bit(b: date) -> date:
    if b.day == 29:
        return (b.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    return b + timedelta(days=6)


def donemler(bas: date, son: date) -> list[tuple[date, date]]:
    out, d = [], donem_bas(bas)
    while d <= son:
        b = donem_bit(d)
        out.append((max(d, bas), min(b, son)))
        d = b + timedelta(days=1)
    return out


def etiket(b: date, s: date) -> str:
    if b.month == s.month:
        return f"{b.day}–{s.day} {AY[b.month - 1]}" if b != s else f"{b.day} {AY[b.month - 1]}"
    return f"{b.day} {AY[b.month - 1]} – {s.day} {AY[s.month - 1]}"


def _ad(x) -> str:
    return re.sub(r"\s+", " ", str(x)).strip()


def _no(seri: pd.Series) -> pd.Series:
    return seri.astype(str).str.strip().str.replace(r"\.0$", "", regex=True)


def _tirnak(x: str) -> str:
    return re.sub(r"\s+", " ", x.replace("’", "'").replace("‘", "'")).strip()


KAMPANYA_RE = re.compile(r" - \((.+) - [\d.,]+\s*₺\)\s*$")


def ty_kampanya_adi(urun: str) -> str:
    m = KAMPANYA_RE.search(str(urun))
    return _tirnak(m.group(1)) if m else "(adı yok)"


def reklam_kodu_zamani(kod: str, ilk_gun: date) -> datetime | None:
    """'12091428' → 12.09 14:28. Yıl, kampanyanın ilk raporlanan gününden alınır."""
    m = re.match(r"(\d{2})(\d{2})(\d{2})(\d{2})", kod)
    if not m:
        return None
    gun, ay, sa, dk = map(int, m.groups())
    try:
        t = datetime(ilk_gun.year, ay, gun, sa, dk)
        if t.date() > ilk_gun + timedelta(days=1):
            t = t.replace(year=ilk_gun.year - 1)
        return t
    except ValueError:
        return None


def _mod(seri: pd.Series):
    s = seri.dropna()
    return s.mode().iloc[0] if len(s) else np.nan


# ---------------------------------------------------------------- Trendyol menü indirimi
# Trendyol'da "Tüm Ürünlerde %X İndirim" (Ürün › Kategoriler) ürün fiyatını düşürür: raporlara ve Excel dökümlerine
# indirimli fiyat satış fiyatı olarak girer, ayrı indirim satırı yoktur; panel de tarihçe tutmaz (yalnız güncel ve bir
# önceki oran). Bu yüzden indirim dönemleri uygulamada kaydedilir (menu-indirimleri.json) ve bu dönemlerdeki satış
# satırları liste fiyatına çevrilir: 85 TL'lik satır %15 indirimle 100 TL'lik ürün sayılır, 15 TL'si kampanya maliyetidir.

MENU_INDIRIM_DOSYASI = "menu-indirimleri.json"


def menu_indirimlerini_oku(yol: str | None) -> list[dict]:
    """menu-indirimleri.json → [{magaza_no, oran, bas, bit}] (yalnız Trendyol). Dosya yoksa boş liste."""
    import json
    import os
    if not yol or not os.path.exists(yol):
        return []
    with open(yol, encoding="utf-8-sig") as f:  # elle düzenlenen dosyada BOM olabilir
        v = json.load(f)
    out = []
    for k in v.get("indirimler", []):
        if k.get("platform", TY) != TY:
            continue
        oran = float(k.get("oran") or 0)
        if not 0 < oran < 100 or not k.get("bas"):
            continue
        out.append({"magaza_no": str(k.get("magaza_no", "")).strip(), "oran": oran,
                    "bas": pd.Timestamp(k["bas"]), "bit": pd.Timestamp(k["bit"]) if k.get("bit") else None})
    return out


def menu_orani(magaza_no: pd.Series, zaman: pd.Series, indirimler: list[dict]) -> pd.Series:
    """Her satır için siparişin verildiği anda geçerli menü indirimi oranı (yüzde; yoksa 0)."""
    r = pd.Series(0.0, index=zaman.index)
    for d in indirimler:
        m = (magaza_no.astype(str).str.strip() == d["magaza_no"]) & (zaman >= d["bas"])
        if d["bit"] is not None:
            m &= zaman < d["bit"]
        r[m.fillna(False)] = d["oran"]
    return r


def _ceyrek_kati(x: pd.Series) -> pd.Series:
    return ((x * 4).round() / 4 - x).abs() <= 0.015


def liste_fiyati(tutar: pd.Series, oran: pd.Series) -> pd.Series:
    """İndirimli tutardan liste fiyatı. Menü fiyatları 0,25 TL katıdır (1,5 porsiyon = 1,5 × fiyat), bu yüzden sonuç en
    yakın 0,25 katına oturtulur. Tutarın kendisi 0,25 katı olup liste fiyatı olamıyorsa satır indirimsiz sayılır
    (indirime girmeyen özel menüler)."""
    tutar, oran = tutar.astype(float), oran.astype(float)
    ham = tutar / (1 - oran / 100)
    ceyrek = (ham * 4).round() / 4
    liste = np.where((ham - ceyrek).abs() <= 0.03, ceyrek, ham.round(2))
    indirimsiz = (oran <= 0) | (_ceyrek_kati(tutar) & ~_ceyrek_kati(ham))
    return pd.Series(np.where(indirimsiz, tutar, liste), index=tutar.index)


# ---------------------------------------------------------------- model

@dataclass
class Uyari:
    magaza: str
    seviye: str  # "hata" | "uyari" | "bilgi"
    metin: str


@dataclass
class Analiz:
    bas: date
    son: date
    donemler: list
    magazalar: list
    siparis: pd.DataFrame
    kampanya: pd.DataFrame
    ty_dosya: pd.DataFrame
    ty_satir_sapma: pd.DataFrame
    ty_fatura: pd.DataFrame
    ty_reklam: pd.DataFrame
    ty_reklam_kampanya: pd.DataFrame
    ty_deg: pd.DataFrame
    ys_fatura: pd.DataFrame
    ys_sapma: pd.DataFrame
    ys_perf: pd.DataFrame
    ys_deg: pd.DataFrame
    kapsam: dict
    uyarilar: list = field(default_factory=list)
    urun: pd.DataFrame = field(default_factory=pd.DataFrame)  # platform, magaza, gun, urun, adet, ciro
    magaza_no: dict = field(default_factory=dict)  # mağaza adı -> {platform: numara}
    ty_ekstre: pd.DataFrame = field(default_factory=pd.DataFrame)
    ty_stopaj: pd.DataFrame = field(default_factory=pd.DataFrame)
    ys_odeme: pd.DataFrame = field(default_factory=pd.DataFrame)
    ys_reklam: pd.DataFrame = field(default_factory=pd.DataFrame)
    ty_gecmis: pd.DataFrame = field(default_factory=pd.DataFrame)  # sipariş düzeyi: teslim süreleri, platform, ödeme, iade
    ty_gecmis_urun: pd.DataFrame = field(default_factory=pd.DataFrame)
    platform_aralik: dict = field(default_factory=dict)  # (magaza, platform) -> (ilk_gun, son_gun)
    menu_indirimleri: list = field(default_factory=list)  # Trendyol menü indirimi dönemleri (menu_indirimlerini_oku)


BOS = pd.DataFrame()


def _en_yeni(df: pd.DataFrame, anahtar: list) -> pd.DataFrame:
    return df.sort_values("_zaman", kind="stable").drop_duplicates(anahtar, keep="last")


# ---- Trendyol sipariş satırları

def _ty_satirlar(g: Girdi) -> pd.DataFrame:
    parcalar = []
    for tur in ("ty_online", "ty_kapida"):
        df = g.tablolar.get(tur)
        if df is None:
            continue
        d = pd.DataFrame({
            "tur": tur,
            "kayit": _no(df["Kayıt No"]),
            "tip": df["İşlem Tipi"].astype(str).str.strip(),
            "siparis": _no(df["Sipariş No"]),
            "zaman": tarih_tr(df["Sipariş Tarihi"]),
            "islem": tarih_tr(df["İşlem Tarihi"]),
            "urun": df["Ürün Adı"].astype(str),
            "oran": sayilar(df["Komisyon Oranı"]),
            "tutar": sayilar(df["Toplam Tutar"]),
            "ty_hak": sayilar(df["Trendyol Hakediş"]),
            "satici_hak": sayilar(df["Satıcı Hakediş"]),
            "uygulama": df["Uygulama Adı"].astype(str).str.strip(),
            "magaza_no": _no(df["Mağaza No'su"]),
            "magaza": df["Mağaza Adı"].map(_ad),
            "_dosya": df["_dosya"], "_zaman": df["_zaman"], "_sha": df["_sha"],
        })
        if tur == "ty_kapida":
            d["s_ind"] = sayilar(df["Satıcı İndirim"])
            d["s_kup"] = sayilar(df["Satici Kupon"])
            d["p_ind"] = sayilar(df["TGO İndirim"]) + sayilar(df["TGO Kupon"])
            d["odeme"] = "Kapıda"
        else:
            d["s_ind"] = d["s_kup"] = d["p_ind"] = 0.0
            d["odeme"] = "Online"
        parcalar.append(d)
    if not parcalar:
        return BOS
    return pd.concat(parcalar, ignore_index=True)


def _ty_dosya_ozeti(s: pd.DataFrame) -> pd.DataFrame:
    """Her detay dosyası bir faturaya karşılık gelir: dosya toplamı = fatura tutarı."""
    if s.empty:
        return BOS
    s = s.assign(donem=s["islem"].fillna(s["zaman"]).dt.date.map(donem_bas))
    g = s.groupby("_sha").agg(dosya=("_dosya", "first"), tur=("tur", "first"), magaza=("magaza", "first"),
                              donem=("donem", _mod), ilk=("zaman", "min"), son=("zaman", "max"),
                              tutar=("ty_hak", "sum"), satir=("kayit", "size"), dosya_zamani=("_zaman", "max"),
                              anahtar=("kayit", lambda x: "|".join(sorted(x)))).reset_index()
    # Aynı fatura yeniden indirilince bayt bayt farklı ama kayıtları aynı bir dosya gelebilir: en yenisi kalır
    g = g.sort_values("dosya_zamani").drop_duplicates(["tur", "anahtar"], keep="last").drop(columns=["anahtar"])
    g["tutar"] = g["tutar"].round(2)
    return g.reset_index(drop=True)


def _ty_satir_sapmalari(s: pd.DataFrame) -> pd.DataFrame:
    """Komisyon formülü: online satırda hakediş = tutar × oran; kapıda satırda indirim/kupon düşülmüş tutar × oran."""
    if s.empty:
        return BOS
    taban = s["tutar"] + np.where(s["tur"] == "ty_kapida", s["s_ind"] + s["s_kup"], 0.0)
    beklenen = (taban * s["oran"] / 100).round(2)
    s = s.assign(beklenen=beklenen, fark=(s["ty_hak"] - beklenen).round(2))
    baskin = s.groupby("magaza")["oran"].agg(_mod)
    s["baskin_oran"] = s["magaza"].map(baskin)
    return s[(s["fark"].abs() > 0.02) | (s["oran"] != s["baskin_oran"])]


def _menu_indirimi_uygula(s: pd.DataFrame, indirimler: list[dict]) -> pd.DataFrame:
    """Satış satırlarına menu_oran, liste (liste fiyatı) ve menu_ind (liste − tutar) ekler."""
    satis = s["tip"] == "Satış"
    oran = menu_orani(s["magaza_no"], s["zaman"], indirimler).where(satis, 0.0)
    liste = liste_fiyati(s["tutar"], oran)
    return s.assign(menu_oran=oran.where(liste != s["tutar"], 0.0), liste=liste, menu_ind=(liste - s["tutar"]).round(2))


def _ty_siparisler(s: pd.DataFrame):
    if s.empty:
        return BOS, BOS
    s = _en_yeni(s, ["tur", "kayit"])
    if "menu_ind" not in s:
        s = s.assign(menu_oran=0.0, liste=s["tutar"], menu_ind=0.0)
    indirim_tipi = s["tip"].isin(["İndirim", "Kupon"])
    iade_tipi = s["tip"].isin(["İade", "Kısmi İade"])
    s = s.assign(
        brut=np.where(s["tip"] == "Satış", s["liste"], 0.0),
        iade=np.where(iade_tipi, -s["tutar"], 0.0),
        kampanya_tl=np.where(indirim_tipi, -s["tutar"], 0.0) - s["s_ind"] - s["s_kup"] + s["menu_ind"],
        bilinmeyen=np.where(~(indirim_tipi | iade_tipi | (s["tip"] == "Satış")), s["tutar"], 0.0),
    )
    o = s.groupby(["magaza", "siparis"]).agg(
        zaman=("zaman", "min"), uygulama=("uygulama", "first"), odeme=("odeme", "first"),
        brut=("brut", "sum"), iade=("iade", "sum"), kampanya=("kampanya_tl", "sum"), bilinmeyen=("bilinmeyen", "sum"),
        platform_ind=("p_ind", "sum"), komisyon=("ty_hak", "sum"), kalan=("satici_hak", "sum")).reset_index()
    o["platform"], o["reklam"], o["joker"] = TY, 0.0, False
    o["platform_ind"] = -o["platform_ind"]
    o["uygulama"] = o["uygulama"].str.replace("Uber Eats TrendyolGo", "TrendyolGo").str.replace("GetirYemek by Uber Eats", "GetirYemek")

    # kampanya kullanımları (sipariş × kampanya)
    k1 = s[indirim_tipi].assign(kampanya=lambda x: x["urun"].map(ty_kampanya_adi), maliyet=lambda x: -x["tutar"])
    k2 = s[s["s_ind"] != 0].assign(kampanya="Kapıda ödeme indirimi (adı yok)", maliyet=lambda x: -x["s_ind"])
    k3 = s[s["s_kup"] != 0].assign(kampanya="Kapıda ödeme kuponu (adı yok)", maliyet=lambda x: -x["s_kup"])
    k4 = s[s["menu_ind"] > 0].assign(kampanya=lambda x: x["menu_oran"].map(lambda r: f"Menü indirimi %{r:g} (tüm ürünlerde)"),
                                     maliyet=lambda x: x["menu_ind"])
    k = pd.concat([k1, k2, k3, k4])
    if len(k):
        k = k.groupby(["magaza", "siparis", "kampanya"], as_index=False)["maliyet"].sum()
        k["platform"], k["platform_maliyet"] = TY, 0.0
    return o, k


# ---- Yemeksepeti

def _ys_siparisler(g: Girdi):
    df = g.tablolar.get("ys_siparis")
    if df is None:
        return BOS, BOS, BOS
    df = _en_yeni(df, ["Sipariş No"])
    fat = df["Faturalandırılabilir"].astype(str).str.strip().str.lower()
    e = df[fat.isin(["evet", "yes", "y", "true", "1"])].copy()
    e = e[e["Siparişin Alındığı Zaman"].fillna("").astype(str).str.strip() != ""]

    def n(c):
        return sayilar(e[c]) if c in e.columns else pd.Series(0.0, index=e.index)

    ara, ind, kup = n("Ara Toplam"), n("İndirim (İşletme tarafından karşılandı)"), n("Kupon (İşletme tarafından karşılandı)")
    kom, vergi, rek = n("Komisyon"), n("Vergi ücreti"), n("Reklam ücreti")
    joker = e.get("Pazarlama ücretlerinin nedenleri", pd.Series("", index=e.index)).astype(str).str.contains("Joker", case=False)
    sube_no = e["Şube No"].astype(str).str.strip()
    restoran_ad = e["Restoran Adı"].map(_ad)
    magaza_ad = sube_no.map(YS_SUBE_ADLARI).fillna(restoran_ad)
    o = pd.DataFrame({
        "magaza": np.where(restoran_ad != "", restoran_ad, magaza_ad), "magaza_no": sube_no,
        "siparis": e["Sipariş No"].astype(str).str.strip(), "zaman": tarih_iso(e["Siparişin Alındığı Zaman"]),
        "uygulama": "Yemeksepeti",
        "odeme": np.where(e["Ödeme Türü"].astype(str).str.strip() == "Online", "Online", "Kapıda"),
        "brut": ara, "iade": n("Restoran para iadeleri"), "kampanya": ind + kup,
        "platform_ind": n("Yemeksepeti tarafından finanse edilen indirim") + n("Yemeksepeti tarafından finanse edilen kupon"),
        "komisyon": kom * (1 + KDV), "reklam": rek * (1 + KDV), "kalan": n("Tahmini Kazanç"),
        "nakit": n("İşletme tarafından tahsil edilmiş nakit tutar"), "ys_kupon": n("Yemeksepeti tarafından finanse edilen kupon"),
        "ham_kom": kom, "vergi": vergi, "joker": joker, "bilinmeyen": 0.0,
    })
    o["platform"] = YS
    # Beklenen vergi: komisyon ve reklam ücretinin KDV'si; online siparişte ayrıca KDV hariç tabanın %1'i (stopaj)
    taban = o["brut"] - o["kampanya"]
    o["stopaj_bekl"] = np.where(o["odeme"] == "Online", 0.01 * taban / 1.1, 0.0)
    o["vergi_bekl"] = KDV * (kom + rek) + o["stopaj_bekl"]
    o["kom_oran"] = np.where(o["joker"], kom / ara.replace(0, np.nan), kom / taban.replace(0, np.nan)) * 100

    # kampanya kullanımları
    rows = []
    for i, r in o.iterrows():
        if ind[i] > 0:
            oran = ind[i] / ara[i] * 100 if ara[i] else 0
            rows.append((r.magaza, r.siparis, f"%{oran:.0f} indirim", ind[i], 0.0))
        if kup[i] > 0:
            ad = f"Joker kuponu ({kup[i]:.0f} TL)" if r.joker else f"{kup[i]:.0f} TL kupon"
            rows.append((r.magaza, r.siparis, ad, kup[i], 0.0))
        if r.platform_ind > 0:
            rows.append((r.magaza, r.siparis, "Yemeksepeti'nin karşıladığı kupon/indirim", 0.0, r.platform_ind))
    k = pd.DataFrame(rows, columns=["magaza", "siparis", "kampanya", "maliyet", "platform_maliyet"])
    k["platform"] = YS
    return o, k, df


def _ys_fatura(g: Girdi, ys: pd.DataFrame) -> pd.DataFrame:
    df = g.tablolar.get("ys_fatura")
    if df is None:
        return BOS
    df = _en_yeni(df, ["Fatura No"])
    n = lambda c: sayilar(df[c]) if c in df.columns else pd.Series(0.0, index=df.index)  # noqa: E731
    nedenler = df.get("Ek Ücret Nedenleri", pd.Series("", index=df.index)).astype(str)
    f = pd.DataFrame({
        "fatura_no": df["Fatura No"].astype(str).str.strip(),
        "bas": tarih_iso(df["Başlangıç Tarihi"]).dt.date, "bit": tarih_iso(df["Bitiş Tarihi"]).dt.date,
        "toplam_kazanc": n("Toplam Kazanç"), "siparis": n("Sipariş Sayısı").astype(int), "nakit": -n("Tahsil Edilen Nakit Tutarı"),
        "toplam_odeme": n("Toplam Ödeme"), "brut": n("Brüt Satışlar"), "komisyon": -n("Komisyon Bedeli"),
        "ek_ucret": -n("Toplam Ek Ücretler"), "ek_neden": nedenler,
        "ind": -n("İşletme Tarafından Karşılanan İndirimler"), "kup": -n("İşletme Tarafından Karşılanan Kuponlar"),
        "pazarlama": -n("Pazarlama Ücretleri"), "_dosya": df["_dosya"],
    })
    reklam_mi = f["ek_neden"].str.contains("CPC|Reklam", case=False, regex=True)
    f["cpc"] = np.where(reklam_mi, f["ek_ucret"], 0.0)
    f["diger_ek"] = np.where(reklam_mi, 0.0, f["ek_ucret"])
    # mağaza: dönemin sipariş sayısı ve brüt satışı hangi mağazanınkiyle tutuyorsa
    f["magaza"] = ""
    if not ys.empty:
        for i, r in f.iterrows():
            aday = []
            w = ys[(ys["zaman"].dt.date >= r.bas) & (ys["zaman"].dt.date <= r.bit)]
            for m, x in w.groupby("magaza"):
                brut = (x["brut"] - x["ys_kupon"]).sum()
                if len(x) == r.siparis and abs(brut - r.brut) < 1:
                    aday.append(m)
            if len(aday) == 1:
                f.at[i, "magaza"] = aday[0]
        for dosya, grp in f.groupby("_dosya"):
            es = grp.loc[grp["magaza"] != "", "magaza"]
            if len(es):
                f.loc[(f["_dosya"] == dosya) & (f["magaza"] == ""), "magaza"] = es.mode().iloc[0]
        if ys["magaza"].nunique() == 1:
            f.loc[f["magaza"] == "", "magaza"] = ys["magaza"].iloc[0]
    return f


# ---- Trendyol fatura listesi ve reklam

def _ty_fatura(g: Girdi, dosyalar: pd.DataFrame) -> pd.DataFrame:
    df = g.tablolar.get("ty_fatura")
    if df is None:
        return BOS
    f = pd.DataFrame({
        "fatura_no": df["Fatura No"].astype(str).str.strip(), "tutar": -sayilar(df["Tutar"]),
        "tip": df["Fatura Tipi"].astype(str).str.strip(), "zaman": tarih_tr(df["Fatura Tarihi"]),
        "statu": df.get("Statü", pd.Series("", index=df.index)).astype(str), "_dosya": df["_dosya"], "_zaman": df["_zaman"],
    })
    f["tutar_r"] = f["tutar"].round(2)
    # Liste dosyası tek satıcı hesabına aittir: komisyon/kapıda faturalarının tutarları hangi mağazanın detaylarıyla tutuyorsa
    f["magaza"] = ""
    if not dosyalar.empty:
        harita = dosyalar.groupby("tutar")["magaza"].agg(lambda x: x.iloc[0] if x.nunique() == 1 else "")
        for dosya, x in f.groupby("_dosya"):
            m = x["tutar_r"].map(harita).dropna()
            m = m[m != ""]
            if len(m):
                f.loc[f["_dosya"] == dosya, "magaza"] = m.mode().iloc[0]
    f["liste_ilk"] = f.groupby("magaza")["zaman"].transform("min")
    return _en_yeni(f, ["fatura_no"])


def _ty_reklam(g: Girdi, magaza_adlari: dict) -> pd.DataFrame:
    df = g.tablolar.get("ty_reklam")
    if df is None:
        return BOS
    r = pd.DataFrame({
        "magaza_no": _no(df["Şube No"]),
        "magaza": df.get("Şube Adı", pd.Series("", index=df.index)).map(_ad),
        "gun": pd.to_datetime(df["Gün"], errors="coerce").dt.date,
        "kampanya": df["_kampanya"], "bolge": df.get("Bölge Adı", pd.Series("", index=df.index)).fillna("").astype(str),
        "harcama": sayilar(df["Reklam Harcaması"]), "gosterim": sayilar(df["Gösterim Sayısı"]),
        "tiklama": sayilar(df["Tıklanma Sayısı"]), "satis": sayilar(df["Satış Adedi"]),
        "yeni": sayilar(df["Yeni Müşteri Sayısı"]), "ciro": sayilar(df["Ciro"]), "_zaman": df["_zaman"],
    })
    r["magaza"] = np.where(r["magaza"] == "", r["magaza_no"].map(magaza_adlari).fillna(r["magaza_no"]), r["magaza"])
    return _en_yeni(r.dropna(subset=["gun"]), ["magaza_no", "kampanya", "gun", "bolge"])


def _reklam_kampanyalari(r: pd.DataFrame, f: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reklam Bedeli faturalarını kampanyalara bağlar; kampanya başına harcama ile faturayı karşılaştırır."""
    if r.empty:
        return BOS, BOS
    k = r.groupby(["magaza", "kampanya"]).agg(ilk=("gun", "min"), son=("gun", "max"), harcama=("harcama", "sum"),
                                              gun=("gun", lambda x: x[r.loc[x.index, "harcama"] > 0].nunique())).reset_index()
    k["baslangic"] = [reklam_kodu_zamani(c, i) for c, i in zip(k["kampanya"], k["ilk"])]
    rf = f[f["tip"] == "Reklam Bedeli"].copy() if not f.empty else pd.DataFrame(columns=["magaza", "zaman", "tutar"])
    rf["kampanya"] = ""
    gunluk = r[r["harcama"] > 0].groupby(["magaza", "gun"])["kampanya"].apply(list)
    for i, x in rf.iterrows():
        km = k[k["magaza"] == x.magaza]
        if km.empty or pd.isna(x.zaman):
            continue
        t = x.zaman.to_pydatetime()
        tam = km[km["baslangic"].map(lambda b: b is not None and abs((b - t).total_seconds()) <= 180)]
        if len(tam):
            rf.at[i, "kampanya"] = tam["kampanya"].iloc[0]
            continue
        if t.hour == 0 and t.minute <= 40:  # günlük bütçe: o günün başında o gün için kesilir
            aday = gunluk.get((x.magaza, t.date()), [])
            if aday:
                rf.at[i, "kampanya"] = aday[0]
                continue
        acik = km[km["baslangic"].map(lambda b: b is not None and b <= t) & (km["son"] >= t.date())]
        if len(acik):
            rf.at[i, "kampanya"] = acik["kampanya"].iloc[0]
            continue
        sonraki = km[km["baslangic"].map(lambda b: b is not None and t < b <= t + timedelta(days=7))]
        if len(sonraki):
            rf.at[i, "kampanya"] = sonraki.sort_values("baslangic")["kampanya"].iloc[0]
    fat = rf[rf["kampanya"] != ""].groupby(["magaza", "kampanya"]).agg(fatura=("tutar", "sum"), fatura_adet=("tutar", "size"))
    k = k.merge(fat, on=["magaza", "kampanya"], how="left").fillna({"fatura": 0.0, "fatura_adet": 0})
    tum_ilk = f.groupby("magaza")["zaman"].min() if not f.empty else pd.Series(dtype="datetime64[ns]")
    k["fark"] = (k["fatura"] - k["harcama"]).round(2)

    def durum(x):
        ilk = tum_ilk.get(x.magaza)
        if ilk is None or pd.isna(ilk):
            return "Fatura listesi yok"
        if x.fatura == 0:
            if x.baslangic is not None and x.baslangic < ilk.to_pydatetime() - timedelta(minutes=5):
                return "Fatura listesi bu tarihi kapsamıyor"
            # Bazı kampanyalarda reklam bedelinin bir bölümünü ya da tamamını Trendyol karşılıyor (kullanıcı doğruladı)
            return "Tamamını Trendyol karşıladı" if x.harcama > 0 else "Harcama yok"
        if abs(x.fark) < 1:
            return "Tutuyor"
        return "Fatura harcamadan fazla" if x.fark > 0 else "Bir bölümünü Trendyol karşıladı"
    k["durum"] = k.apply(durum, axis=1)
    kapsar = ~k["durum"].isin(["Fatura listesi yok", "Fatura listesi bu tarihi kapsamıyor"])
    k["trendyol_payi"] = np.where(kapsar, (k["harcama"] - k["fatura"]).clip(lower=0), 0.0).round(2)
    # Restoranın payı: kesilen fatura; fatura listesi kampanyayı kapsamıyorsa harcamanın tamamı varsayılır
    k["restoran_payi"] = np.where(kapsar, k["fatura"], k["harcama"])
    return k.sort_values(["magaza", "ilk"]), rf


# ---- değerlendirmeler ve performans

def _ty_deg(g: Girdi, magaza_adlari: dict) -> pd.DataFrame:
    df = g.tablolar.get("ty_degerlendirme")
    if df is None:
        return BOS
    d = pd.DataFrame({
        "magaza": df["_magaza_no"].map(magaza_adlari).fillna(df["_magaza_no"]),
        "zaman": tarih_tr(df["Sipariş Tarihi"]), "deg_zaman": tarih_tr(df["Değerlendirme Tarihi"]),
        "lezzet": sayilar(df["Lezzet Puanı"]), "servis": sayilar(df["Servis Puanı"]),
        "teslimat": sayilar(df["Teslimat Puanı"]), "puan": sayilar(df["Ortalama Puan"]),
        "metin": df["Müşteri Mesajı"].fillna("").astype(str).str.strip(),
        "cevap": df["Restoran Cevabı"].fillna("").astype(str).str.strip(),
        "urunler": df.get("Beğenilen Ürünler", pd.Series("", index=df.index)).fillna("").astype(str),
        "_zaman": df["_zaman"],
    })
    d["metin"] = d["metin"].replace("nan", "")
    d["cevap"] = d["cevap"].replace("nan", "")
    d["platform"] = TY
    return _en_yeni(d, ["magaza", "zaman", "deg_zaman", "puan", "metin"])


def _ys_deg(g: Girdi, ys: pd.DataFrame, ys_adlar: dict) -> pd.DataFrame:
    df = g.tablolar.get("ys_degerlendirme")
    if df is None:
        return BOS
    df = _en_yeni(df, ["Sipariş kimliği"])
    d = pd.DataFrame({
        "magaza": df["Restoran adı"].map(_ad) if "Restoran adı" in df else df["Satıcı Kimliği"].map(ys_adlar),
        "siparis": df["Sipariş kimliği"].astype(str).str.strip(), "deg_zaman": tarih_iso(df["Tarih"]),
        "puan": sayilar(df["Puan"]), "metin": df["İnceleme metni"].fillna("").astype(str).str.strip(),
    })
    zaman = ys.set_index("siparis")["zaman"] if not ys.empty else pd.Series(dtype="datetime64[ns]")
    d["zaman"] = d["siparis"].map(zaman).fillna(d["deg_zaman"])
    d["cevap"], d["platform"], d["lezzet"], d["servis"], d["teslimat"], d["urunler"] = "", YS, np.nan, np.nan, np.nan, ""
    return d


PERF_SAYISAL = {
    "Başarılı siparişler": "basarili", "Brüt satışlar": "brut", "İptal edilen siparişler": "iptal",
    "İşletme Kaynaklı İptal Edilen Siparişler": "isletme_iptal", "Müsait olmama süresi (Dakika)": "kapali_dk",
    "Planlanan açılma zamanı (dakika)": "planli_dk", "Ortalama hazırlama süresi (dakika)": "hazirlama",
    "Alınan Toplam Müşteri Şikayeti": "sikayet", "Yeni müşteri siparişleri": "yeni", "Dönen müşteri siparişleri": "donen",
    "Görüntülenme Sayısı": "goruntulenme", "Menü Görüntüleme Sayısı": "menu", "Sepete eklenen ürünler": "sepet",
    "Sipariş Veren Müşteri Sayısı": "musteri",
}


def _ys_perf(g: Girdi) -> pd.DataFrame:
    df = g.tablolar.get("ys_performans")
    if df is None:
        return BOS
    df = _en_yeni(df, ["Restoran No", "Tarih"])
    sube_no = _no(df["Restoran No"])
    ad = df["Şube Adı"].map(_ad) if "Şube Adı" in df.columns else pd.Series("", index=df.index)
    p = pd.DataFrame({
        "magaza_no": sube_no,
        "magaza": np.where(ad != "", ad, sube_no.map(YS_SUBE_ADLARI).fillna(sube_no)),
        "gun": tarih_iso(df["Tarih"]).dt.date,
    })
    for c, k in PERF_SAYISAL.items():
        p[k] = sayilar(df[c]).fillna(0.0) if c in df.columns else 0.0
    return p.dropna(subset=["gun"])


def _ty_ekstre(g: Girdi, magaza_adlari: dict) -> pd.DataFrame:
    df = g.tablolar.get("ty_ekstre")
    if df is None or df.empty:
        return BOS
    no = _no(df["Mağaza No'su"]).replace({"nan": "", "-": ""}) if "Mağaza No'su" in df.columns else pd.Series("", index=df.index)
    ad = df["Mağaza Adı"].fillna("").map(_ad).replace({"nan": "", "-": ""}) if "Mağaza Adı" in df.columns else pd.Series("", index=df.index)
    e = pd.DataFrame({
        "zaman": tarih_tr(df["İşlem Tarihi"]),
        "vade": tarih_tr(df["Vade Tarihi"]) if "Vade Tarihi" in df.columns else pd.NaT,
        "sip_zaman": tarih_tr(df["Sipariş Tarihi"]) if "Sipariş Tarihi" in df.columns else pd.NaT,
        "fis": df["Fiş Türü"].fillna("").astype(str).str.strip(),
        "kalem": df["Kalem NO"].fillna("").astype(str).str.strip(),
        "dekont": df["Dekont NO"].fillna("").astype(str).str.strip() if "Dekont NO" in df.columns else "",
        "odeme_no": _no(df["Ödeme Numarası"]).replace({"nan": "", "-": ""}) if "Ödeme Numarası" in df.columns else "",
        "siparis": _no(df["Sipariş No"]).replace({"nan": "", "-": ""}) if "Sipariş No" in df.columns else "",
        "fatura_no": df["Komisyon Faturası No"].fillna("").astype(str).str.strip().replace({"nan": "", "-": ""})
        if "Komisyon Faturası No" in df.columns else "",
        "borc": sayilar(df["Borç"]).fillna(0.0),
        "alacak": sayilar(df["Alacak"]).fillna(0.0),
        "aciklama": df["Açıklama"].fillna("").astype(str).str.strip() if "Açıklama" in df.columns else "",
        "magaza_no": no,
        "magaza": ad,
        "_dosya": df["_dosya"],
        "_zaman": df["_zaman"],
    })
    e["gun"] = e["zaman"].dt.date
    # Dosya bazında hesap seviyesi satırları (Ödeme, Stopaj, Reklam Bedeli) o dosyadaki mağazaya bağlanır
    for dosya, grp in e.groupby("_dosya"):
        nolar = [x for x in grp["magaza_no"] if x]
        adlar = [x for x in grp["magaza"] if x]
        d_no = pd.Series(nolar).mode().iloc[0] if nolar else ""
        d_ad = pd.Series(adlar).mode().iloc[0] if adlar else ""
        if not d_ad and d_no:
            d_ad = magaza_adlari.get(d_no) or TY_MAGAZA_ADLARI.get(d_no, d_no)
        mask = e["_dosya"] == dosya
        e.loc[mask & (e["magaza_no"] == ""), "magaza_no"] = d_no
        e.loc[mask & (e["magaza"] == ""), "magaza"] = d_ad
    e["magaza"] = np.where(e["magaza"] != "", e["magaza"], e["magaza_no"].map(magaza_adlari).fillna(e["magaza_no"]))
    return _en_yeni(e, ["magaza", "zaman", "fis", "kalem", "dekont", "odeme_no", "borc", "alacak"]).reset_index(drop=True)


def _ty_stopaj(g: Girdi, magaza_adlari: dict) -> pd.DataFrame:
    df = g.tablolar.get("ty_stopaj")
    if df is None or df.empty:
        return BOS
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    stopaj_col = next((c for c in df.columns if "Toplam E-ticaret Stopaj" in c or "Bidirilen" in c or "Bildirilen" in c),
                      "Hesaplanan Stopaj Tutarı")
    no = _no(df["Mağaza No'su"]) if "Mağaza No'su" in df.columns else pd.Series("", index=df.index)
    s = pd.DataFrame({
        "magaza_no": no,
        "magaza": no.map(lambda x: magaza_adlari.get(x) or TY_MAGAZA_ADLARI.get(x, x)),
        "beyan": df["Stopaj Beyan Dönemi"].fillna("").astype(str).str.strip(),
        "tip": df["İşlem Tipi"].fillna("").astype(str).str.strip(),
        "siparis": _no(df["Sipariş Numarası"]),
        "kayit": _no(df["Kayıt Numarası"]),
        "zaman": tarih_tr(df["Sipariş Tarihi"]),
        "kdv_dahil": sayilar(df["Ürün Tutarı (KDV Dahil)"]).fillna(0.0),
        "matrah": sayilar(df["E-ticaret Stopaj Matrahı (KDV Hariç Ürün Bedeli)"]).fillna(0.0),
        "stopaj": sayilar(df[stopaj_col]).fillna(0.0),
        "_zaman": df["_zaman"],
    })
    return _en_yeni(s, ["magaza_no", "kayit"]).reset_index(drop=True)


def _ys_odeme(g: Girdi, ys_f: pd.DataFrame) -> pd.DataFrame:
    df = g.tablolar.get("ys_odeme")
    if df is None or df.empty:
        return BOS
    df = _en_yeni(df, ["Ödeme No"])
    o = pd.DataFrame({
        "odeme_no": _no(df["Ödeme No"]),
        "sozlesme": df.get("Sözleşme No", pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
        "gun": tarih_iso(df["Ödeme Tarihi"]).dt.date,
        "tutar": sayilar(df["Toplam Ödeme"]).fillna(0.0),
        "siparis": sayilar(df["Sipariş Sayısı"]).fillna(0).astype(int),
        "faturalar": df["Ekli Faturaların ID'leri"].fillna("").astype(str).str.strip(),
        "_dosya": df["_dosya"],
    })
    fat_magaza = ys_f[ys_f["magaza"] != ""].set_index("fatura_no")["magaza"].to_dict() if not ys_f.empty else {}
    ys_tek = ys_f[ys_f["magaza"] != ""]["magaza"].unique() if not ys_f.empty else []

    def bul(fstr: str) -> str:
        ids = [x.strip() for x in fstr.split(",") if x.strip()]
        es = [fat_magaza[i] for i in ids if i in fat_magaza]
        if es:
            return pd.Series(es).mode().iloc[0]
        return ys_tek[0] if len(ys_tek) == 1 else ""

    o["magaza"] = o["faturalar"].map(bul)
    return o.dropna(subset=["gun"]).sort_values("gun").reset_index(drop=True)


def _ys_reklam(g: Girdi, ys_adlar: dict) -> pd.DataFrame:
    df = g.tablolar.get("ys_reklam")
    if df is None or df.empty:
        return BOS
    no = df["Şube ID"].fillna("").astype(str).str.strip()
    ad = df["Şube Adı"].fillna("").map(_ad) if "Şube Adı" in df.columns else pd.Series("", index=df.index)
    mag = np.where(ad != "", ad, no.map(lambda x: ys_adlar.get(x) or YS_SUBE_ADLARI.get(x, x)))
    r = pd.DataFrame({
        "magaza_no": no,
        "magaza": mag,
        "gun": tarih_iso(df["Tarih"]).dt.date,
        "urun": df.get("Reklam ürünü", pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
        "durum": df.get("Durum", pd.Series("", index=df.index)).fillna("").astype(str).str.strip(),
        "kampanya": df["Kampanya ID"].fillna("").astype(str).str.strip(),
        "tiklama": sayilar(df["Menü görüntülenmesi (tıklama)"]).fillna(0.0),
        "siparis": sayilar(df["Siparişler"]).fillna(0.0),
        "ciro": sayilar(df["Satış cirosu"]).fillna(0.0),
        "maliyet": sayilar(df["Maliyet"]).fillna(0.0),
        "roas": sayilar(df.get("Reklam yatırımının getirisi", pd.Series(np.nan, index=df.index))),
        "_zaman": df["_zaman"],
    })
    return _en_yeni(r.dropna(subset=["gun"]), ["magaza_no", "kampanya", "gun"]).reset_index(drop=True)


def _metin(df: pd.DataFrame, sutun: str) -> pd.Series:
    if sutun not in df.columns:
        return pd.Series("", index=df.index)
    return df[sutun].fillna("").astype(str).str.strip().replace({"nan": "", "NaT": ""})


def _zaman_sutun(df: pd.DataFrame, sutun: str) -> pd.Series:
    if sutun not in df.columns:
        return pd.Series(pd.NaT, index=df.index, dtype="datetime64[ns]")
    s = df[sutun]
    if not pd.api.types.is_datetime64_any_dtype(s):
        dolu = s.notna() & (s.astype(str).str.strip() != "")
        s = s.where(dolu)
    return tarih_tr(s)


GECMIS_SUTUNLAR = ["magaza_no", "magaza", "siparis", "platform", "odeme", "zaman", "kurye", "teslim", "tutar", "adet",
                   "kalem", "durum", "iade_tutar", "iade_neden", "kusur", "_zaman"]


def _ty_gecmis(g: Girdi, magaza_adlari: dict, indirimler: list | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Trendyol 'Geçmiş Siparişler' dökümü: (sipariş düzeyi, ürün kalemi düzeyi).

    Excel dökümü ürün başına bir satırdır ve sipariş tutarı içermez: tutar = Σ adet × birim fiyat.
    Elle derlenen iptal/iade listesi (CSV) sipariş başına bir satırdır, 'Sipariş Tutarı' ve iade alanları taşır;
    aynı sipariş Excel'de de varsa iade bilgisi o siparişe eklenir.
    """
    df = g.tablolar.get("ty_gecmis")
    if df is None or df.empty:
        return BOS, BOS
    no_sutun = "Restoran Id" if "Restoran Id" in df.columns else "Şube Id"
    no = _no(df[no_sutun]) if no_sutun in df.columns else pd.Series("", index=df.index)
    adlar = no.map(lambda x: magaza_adlari.get(x) or TY_MAGAZA_ADLARI.get(x, x))
    if "Restoran Adı" in df.columns:
        adlar = adlar.where(no.isin(list(magaza_adlari) + list(TY_MAGAZA_ADLARI)), _metin(df, "Restoran Adı"))
    t = pd.DataFrame({
        "magaza_no": no, "magaza": adlar,
        "siparis": _no(df["Sipariş Numarası"]),
        "platform": _metin(df, "Platform tipi"),
        "odeme": _metin(df, "Ödeme Yöntemi"),
        "zaman": _zaman_sutun(df, "Sipariş Tarihi"),
        "kurye": _zaman_sutun(df, "Kuryeye Teslim Tarihi"),
        "teslim": _zaman_sutun(df, "Teslim Tarihi"),
        "urun": _metin(df, "Ürün Adı"),
        "adet": sayilar(df["Adet"]) if "Adet" in df.columns else 0.0,
        "fiyat": sayilar(df["Birim Fiyatı"]) if "Birim Fiyatı" in df.columns else 0.0,
        "siparis_tutari": sayilar(df["Sipariş Tutarı"]) if "Sipariş Tutarı" in df.columns else 0.0,
        "durum": _metin(df, "Sipariş Statüsü"),
        "iade_tutar": sayilar(df["İade Tutarı"]) if "İade Tutarı" in df.columns else 0.0,
        "iade_neden": _metin(df, "İade Nedeni"),
        "kusur": _metin(df, "Kusur"),
        "_dosya": df["_dosya"], "_zaman": df["_zaman"],
    })
    t = t[t["siparis"] != ""]
    kalem_mi = t["urun"] != ""
    k = t[kalem_mi].copy()
    if indirimler and not k.empty:  # Excel'deki birim fiyat menü indirimi düşülmüş fiyattır: liste fiyatına çevrilir
        k["fiyat"] = liste_fiyati(k["fiyat"], menu_orani(k["magaza_no"], pd.to_datetime(k["zaman"], errors="coerce"), indirimler))
    k["ciro"] = k["adet"] * k["fiyat"]
    # aynı sipariş farklı dökümlerde tekrar edebilir: her siparişin kalemleri en yeni dosyadan alınır
    if not k.empty:
        son_dosya = k.sort_values("_zaman", kind="stable").groupby(["magaza_no", "siparis"])["_dosya"].last()
        k = k.merge(son_dosya.rename("_son").reset_index(), on=["magaza_no", "siparis"])
        k = k[k["_dosya"] == k["_son"]].drop(columns="_son")
    ilk = {c: "first" for c in ("magaza", "platform", "odeme", "zaman", "kurye", "teslim", "durum", "_zaman")}
    s = (k.groupby(["magaza_no", "siparis"], as_index=False)
         .agg(**{c: (c, f) for c, f in ilk.items()}, tutar=("ciro", "sum"), adet=("adet", "sum"), kalem=("urun", "size"))
         if not k.empty else pd.DataFrame(columns=GECMIS_SUTUNLAR))
    s["iade_tutar"], s["iade_neden"], s["kusur"] = 0.0, "", ""
    ozet = _en_yeni(t[~kalem_mi], ["magaza_no", "siparis"])
    if not ozet.empty:
        ozet = ozet.assign(tutar=ozet["siparis_tutari"], adet=0.0, kalem=0)
        anahtar = s.set_index(["magaza_no", "siparis"]).index
        oz_idx = ozet.set_index(["magaza_no", "siparis"]).index
        ortak = oz_idx.isin(anahtar)
        if ortak.any():  # Excel'deki siparişe iptal/iade bilgisini ekle
            ek = ozet[ortak].set_index(["magaza_no", "siparis"])
            s = s.set_index(["magaza_no", "siparis"])
            for c in ("iade_tutar", "iade_neden", "kusur"):
                s.loc[ek.index, c] = ek[c]
            s.loc[ek.index, "durum"] = ek["durum"].where(ek["durum"] != "", s.loc[ek.index, "durum"])
            s = s.reset_index()
        s = pd.concat([s, ozet[~ortak][GECMIS_SUTUNLAR]], ignore_index=True)
    s = s[GECMIS_SUTUNLAR].copy()
    for c in ("zaman", "kurye", "teslim"):
        s[c] = pd.to_datetime(s[c], errors="coerce").astype("datetime64[ns]")
    s["gun"] = s["zaman"].dt.date
    s["hazirlik_dk"] = (s["kurye"] - s["zaman"]).dt.total_seconds() / 60
    s["yol_dk"] = (s["teslim"] - s["kurye"]).dt.total_seconds() / 60
    s["toplam_dk"] = (s["teslim"] - s["zaman"]).dt.total_seconds() / 60
    for c in ("hazirlik_dk", "yol_dk", "toplam_dk"):  # saat kayması ya da eksik kayıt kaynaklı uç değerleri at
        s.loc[(s[c] < 0) | (s[c] > 240), c] = np.nan
    k = k.assign(gun=k["zaman"].dt.date)[["magaza_no", "magaza", "siparis", "gun", "urun", "adet", "ciro"]] if not k.empty else BOS
    return s.sort_values(["magaza", "zaman"]).reset_index(drop=True), k.reset_index(drop=True) if not k.empty else BOS


# ---------------------------------------------------------------- ana kurulum

def _menu_indirimi_notlari(a: Analiz, ty_s: pd.DataFrame) -> None:
    """Kayıtlı her menü indirimi dönemi için rapora bilgi notu: kaç satış satırı liste fiyatına çevrildi."""
    ad = {no: m for m, d in a.magaza_no.items() for p, no in d.items() if p == TY}
    for d in a.menu_indirimleri:
        m = ad.get(d["magaza_no"]) or TY_MAGAZA_ADLARI.get(d["magaza_no"], d["magaza_no"])
        sure = f"{d['bas']:%d.%m.%Y %H:%M} – " + (f"{d['bit']:%d.%m.%Y %H:%M}" if d["bit"] is not None else "sürüyor")
        if ty_s.empty:
            x = ty_s
        else:
            x = _en_yeni(ty_s, ["tur", "kayit"])
            x = x[(x["tip"] == "Satış") & (menu_orani(x["magaza_no"], x["zaman"], [d]) > 0)]
        if x.empty:
            a.uyarilar.append(Uyari(m, "bilgi", f"Trendyol menü indirimi %{d['oran']:g} ({sure}) kayıtlı; bu döneme ait "
                                                f"Trendyol satış satırı henüz yüklenmedi."))
            continue
        cevrilen = x[x["menu_ind"] > 0]
        metin = (f"Trendyol menü indirimi %{d['oran']:g} ({sure}): Trendyol bu indirimi raporlarına ayrı satır olarak "
                 f"yazmıyor; {len(cevrilen)} satış satırı liste fiyatına çevrildi, {_tl(cevrilen['menu_ind'].sum())} indirim "
                 f"kampanya maliyetine eklendi.")
        if len(x) > len(cevrilen):
            metin += f" {len(x) - len(cevrilen)} satır fiyatı indirimsiz göründüğü için olduğu gibi bırakıldı."
        a.uyarilar.append(Uyari(m, "bilgi", metin))


def kur(g: Girdi, baslangic: date, menu_indirimleri: list | None = None) -> Analiz:
    uyarilar: list[Uyari] = []
    menu_indirimleri = menu_indirimleri or []
    ty_s = _ty_satirlar(g)
    ty_dosya = _ty_dosya_ozeti(ty_s)
    ty_sapma = _ty_satir_sapmalari(ty_s)
    if not ty_s.empty:
        ty_s = _menu_indirimi_uygula(ty_s, menu_indirimleri)
    ty_o, ty_k = _ty_siparisler(ty_s)
    ys_o, ys_k, _ = _ys_siparisler(g)

    magaza_adlari = {}
    if not ty_s.empty:
        for no, ad in zip(ty_s["magaza_no"], ty_s["magaza"]):
            if pd.notna(no) and str(no).strip().lower() not in ("", "nan") and ad:
                magaza_adlari.setdefault(str(no).strip(), ad)
    if "ty_reklam" in g.tablolar:
        r0 = g.tablolar["ty_reklam"]
        if "Şube Adı" in r0:
            for no, ad in zip(_no(r0["Şube No"]), r0["Şube Adı"].map(_ad)):
                if no and no.lower() != "nan" and ad:
                    magaza_adlari.setdefault(no, ad)
    ys_adlar = ys_o.drop_duplicates("magaza_no").set_index("magaza_no")["magaza"].to_dict() if not ys_o.empty else {}

    ty_f = _ty_fatura(g, ty_dosya)
    ty_r = _ty_reklam(g, magaza_adlari)
    ty_rk, ty_rf = _reklam_kampanyalari(ty_r, ty_f)
    if not ty_f.empty and len(ty_rf):
        ty_f = ty_f.merge(ty_rf[["fatura_no", "kampanya"]], on="fatura_no", how="left")
    ty_ek = _ty_ekstre(g, magaza_adlari)
    if not ty_ek.empty:
        for no, ad in zip(ty_ek["magaza_no"], ty_ek["magaza"]):
            if pd.notna(no) and str(no).strip().lower() not in ("", "nan") and ad:
                magaza_adlari.setdefault(str(no).strip(), ad)
    ty_st = _ty_stopaj(g, magaza_adlari)
    ty_gec, ty_gec_urun = _ty_gecmis(g, magaza_adlari, menu_indirimleri)
    ys_f = _ys_fatura(g, ys_o)
    ys_od = _ys_odeme(g, ys_f)
    ys_rk = _ys_reklam(g, ys_adlar)
    for no, ad in (zip(ys_rk["magaza_no"], ys_rk["magaza"]) if not ys_rk.empty else []):
        if no and ad:
            ys_adlar.setdefault(no, ad)
    ys_p = _ys_perf(g)
    ty_d = _ty_deg(g, magaza_adlari)
    ys_d = _ys_deg(g, ys_o, ys_adlar)

    # ---- veri kapsamı: analiz, iki platformun da tam verisi olan son fatura dönemiyle biter
    uclar = {}
    online = ty_dosya[ty_dosya["tur"] == "ty_online"] if not ty_dosya.empty else BOS
    if not online.empty:
        uclar[TY] = max(donem_bit(d) for d in online["donem"])
    elif not ty_ek.empty:
        uclar[TY] = max(ty_ek["gun"].dropna())
    if not ys_p.empty:
        uclar[YS] = max(ys_p["gun"])
    elif not ys_o.empty:
        uclar[YS] = ys_o["zaman"].max().date() - timedelta(days=1)
    if not uclar:
        raise SystemExit(3)
    uc = min(uclar.values())
    p = donem_bas(uc)
    son = donem_bit(p) if donem_bit(p) <= uc else p - timedelta(days=1)
    bas = baslangic
    dlist = donemler(bas, son)

    sip_parca = [x for x in (ty_o, ys_o) if not x.empty]
    if sip_parca:
        sip = pd.concat(sip_parca, ignore_index=True)
        sip["gun"] = sip["zaman"].dt.date
        sip["donem"] = sip["gun"].map(donem_bas)
        for c in ("reklam", "iade", "kampanya", "platform_ind", "bilinmeyen"):
            sip[c] = sip[c].fillna(0.0)
        sip["diger"] = (sip["brut"] - sip["iade"] - sip["kampanya"] - sip["komisyon"] - sip["reklam"] - sip["kalan"]).round(2)
    else:
        sip = pd.DataFrame(columns=["magaza", "platform", "siparis", "zaman", "gun", "donem", "uygulama", "odeme",
                                    "brut", "iade", "kampanya", "platform_ind", "komisyon", "reklam", "kalan", "diger",
                                    "bilinmeyen", "joker"])
    kamp_parca = [x for x in (ty_k, ys_k) if not x.empty]
    kamp = pd.concat(kamp_parca, ignore_index=True) if kamp_parca else BOS
    if len(kamp) and not sip.empty:
        kamp = kamp.merge(sip[["platform", "siparis", "gun", "brut"]], on=["platform", "siparis"], how="left")

    numaralar: dict = {}
    for no, ad in magaza_adlari.items():
        numaralar.setdefault(ad, {})[TY] = no
    for no, ad in ys_adlar.items():
        numaralar.setdefault(ad, {})[YS] = no

    magaza_kumesi = (
        (set(sip["magaza"]) if not sip.empty else set())
        | (set(ty_r["magaza"]) if not ty_r.empty else set())
        | (set(ty_ek["magaza"]) if not ty_ek.empty else set())
        | (set(ys_rk["magaza"]) if not ys_rk.empty else set())
    )
    if magaza_kumesi & set(BILINEN_MAGAZALAR):
        magaza_kumesi.add("Kıymalı")
        for m_ad, m_nolar in BILINEN_MAGAZALAR.items():
            if m_ad in magaza_kumesi:
                for p_ad, p_no in m_nolar.items():
                    numaralar.setdefault(m_ad, {}).setdefault(p_ad, p_no)
    magazalar = sorted(magaza_kumesi)

    platform_aralik: dict = {}
    uc_aralik = lambda s: (s.dropna().min(), s.dropna().max()) if len(s.dropna()) else (None, None)  # noqa: E731
    for m in magazalar:
        s_m = sip[sip["magaza"] == m] if not sip.empty else BOS
        # Trendyol kapsamı
        ty_s_m = s_m[s_m["platform"] == TY] if not s_m.empty else BOS
        ty_onl_m = online[online["magaza"] == m] if not online.empty else BOS
        ty_ek_m = ty_ek[ty_ek["magaza"] == m] if not ty_ek.empty else BOS
        ty_r_m = ty_r[ty_r["magaza"] == m] if not ty_r.empty else BOS
        ty_s_min, ty_s_max = uc_aralik(ty_s_m["gun"]) if len(ty_s_m) else (None, None)
        ty_ek_min, _ = uc_aralik(ty_ek_m["gun"]) if len(ty_ek_m) else (None, None)
        ty_r_min, _ = uc_aralik(ty_r_m["gun"]) if len(ty_r_m) else (None, None)
        ty_ilks = [d for d in (ty_s_min, ty_ek_min, ty_r_min) if d is not None]
        ty_sons = [d for d in (
            max(donem_bit(x) for x in ty_onl_m["donem"]) if len(ty_onl_m) else None,
            ty_s_max if not len(ty_onl_m) else None,
        ) if d is not None]
        if ty_ilks and ty_sons:
            platform_aralik[(m, TY)] = (min(ty_ilks), min(son, max(ty_sons)))
        # Yemeksepeti kapsamı
        ys_s_m = s_m[s_m["platform"] == YS] if not s_m.empty else BOS
        ys_p_m = ys_p[ys_p["magaza"] == m] if not ys_p.empty else BOS
        ys_f_m = ys_f[ys_f["magaza"] == m] if not ys_f.empty else BOS
        ys_s_min, ys_s_max = uc_aralik(ys_s_m["gun"]) if len(ys_s_m) else (None, None)
        _, ys_p_max = uc_aralik(ys_p_m["gun"]) if len(ys_p_m) else (None, None)
        ys_f_min, ys_f_max = (ys_f_m["bas"].dropna().min(), ys_f_m["bit"].dropna().max()) if len(ys_f_m) else (None, None)
        ys_ilks = [d for d in (ys_s_min, ys_f_min) if d is not None]
        ys_sons = [d for d in (ys_p_max, ys_s_max, ys_f_max) if d is not None]
        if ys_ilks and ys_sons:
            platform_aralik[(m, YS)] = (min(ys_ilks), min(son, max(ys_sons)))

    # ---- Yemeksepeti sipariş düzeyi sapmalar
    ys_sapma = BOS
    if not ys_o.empty:
        y = sip[sip["platform"] == YS].copy()
        baskin = y[~y["joker"]].groupby("magaza")["kom_oran"].agg(lambda x: _mod(x.round(1)))
        y["baskin"] = y["magaza"].map(baskin)
        y["kazanc_bekl"] = (y["brut"] - y["iade"] - y["kampanya"] - y["ham_kom"] * (1 + KDV) - y["reklam"]
                            - y["stopaj_bekl"]).round(2)
        neden = []
        for _, r in y.iterrows():
            n = []
            if abs(r.kalan - r.kazanc_bekl) > 1:
                n.append(f"Kazanç beklenenden {r.kazanc_bekl - r.kalan:,.2f} TL düşük" if r.kalan < r.kazanc_bekl
                         else f"Kazanç beklenenden {r.kalan - r.kazanc_bekl:,.2f} TL yüksek")
            elif abs(r.vergi - r.vergi_bekl) > 0.05:
                n.append("Vergi kesintisi formülle tutmuyor")
            if not r.joker and pd.notna(r.kom_oran) and abs(r.kom_oran - r.baskin) > 0.15:
                n.append(f"Komisyon oranı %{r.kom_oran:.1f} (olağan %{r.baskin:.1f})")
            neden.append("; ".join(n))
        y["neden"] = neden
        ys_sapma = y[y["neden"] != ""]

    # ---- ürünler: Trendyol'da her satış satırı bir adet; Yemeksepeti'nde ürün satışları raporu
    urunler = []
    if not ty_s.empty:
        u = _en_yeni(ty_s, ["tur", "kayit"])
        u = u[u["tip"] == "Satış"]
        urunler.append(pd.DataFrame({"platform": TY, "magaza": u["magaza"], "gun": u["zaman"].dt.date,
                                     "urun": u["urun"].map(_tirnak), "adet": 1.0, "ciro": u["liste"]}))
    yu = g.tablolar.get("ys_urun")
    if yu is not None:
        # Aynı gün aynı ürün farklı fiyatlarla birden çok satır olabilir; satır anahtarı yok. Bu yüzden her mağaza-gün
        # için yalnız o günü içeren en yeni dosyanın satırları alınır (çakışan dosyalar iki kez sayılmaz).
        en_yeni = yu.groupby(["Satıcı Kimliği", "Tarih"])["_zaman"].transform("max")
        yu = yu[yu["_zaman"] == en_yeni]
        yu = yu[~yu.duplicated([c for c in yu.columns if c not in ("_dosya", "_sha")])]  # aynı zamanlı birebir kopyalar
        urunler.append(pd.DataFrame({"platform": YS, "magaza": yu["Satıcı Kimliği"].astype(str).str.strip().map(ys_adlar),
                                     "gun": tarih_iso(yu["Tarih"]).dt.date, "urun": yu["Menü öğesi adı"].map(_tirnak),
                                     "adet": sayilar(yu["Adet"]), "ciro": sayilar(yu["Gelir"])}).dropna(subset=["magaza", "gun"]))
    urun = pd.concat(urunler, ignore_index=True) if urunler else BOS

    a = Analiz(bas=bas, son=son, donemler=dlist, magazalar=magazalar, siparis=sip, kampanya=kamp,
               ty_dosya=ty_dosya, ty_satir_sapma=ty_sapma, ty_fatura=ty_f, ty_reklam=ty_r, ty_reklam_kampanya=ty_rk,
               ty_deg=ty_d, ys_fatura=ys_f, ys_sapma=ys_sapma, ys_perf=ys_p, ys_deg=ys_d,
               kapsam={"uclar": uclar, "ty_satir": len(ty_s)}, uyarilar=uyarilar, urun=urun, magaza_no=numaralar,
               ty_ekstre=ty_ek, ty_stopaj=ty_st, ys_odeme=ys_od, ys_reklam=ys_rk, ty_gecmis=ty_gec, ty_gecmis_urun=ty_gec_urun,
               platform_aralik=platform_aralik, menu_indirimleri=menu_indirimleri)
    _uyarilari_topla(a)
    _menu_indirimi_notlari(a, ty_s)
    return a


# ---------------------------------------------------------------- tablolar (mağaza başına)

def _pencere(df: pd.DataFrame, a: Analiz, sutun="gun") -> pd.DataFrame:
    if df.empty:
        return df
    return df[(df[sutun] >= a.bas) & (df[sutun] <= a.son)]


def platformlar(a: Analiz, m: str) -> list[str]:
    s = a.siparis
    if s.empty:
        return []
    return [p for p in (TY, YS) if ((s["magaza"] == m) & (s["platform"] == p)).any()]


def magaza_donemler(a: Analiz, m: str) -> list[tuple[date, date]]:
    """Mağazanın analiz penceresi içinde aktif olduğu ilk dönemden a.son'a kadar dönemler."""
    parcalar = []
    if not a.siparis.empty:
        s = a.siparis[(a.siparis["magaza"] == m) & (a.siparis["gun"] >= a.bas) & (a.siparis["gun"] <= a.son)]
        if len(s):
            parcalar.append(s["gun"].min())
    if not a.ys_fatura.empty:
        yf = a.ys_fatura[(a.ys_fatura["magaza"] == m) & (a.ys_fatura["bit"] >= a.bas) & (a.ys_fatura["bas"] <= a.son)]
        if len(yf):
            parcalar.append(max(a.bas, yf["bas"].min()))
    if not parcalar:
        return []
    ilk = max(a.bas, donem_bas(min(parcalar)))
    return [d for d in a.donemler if d[1] >= ilk]


def ty_reklam_faturasi(a: Analiz, m: str) -> pd.DataFrame:
    f = a.ty_fatura
    if f.empty:
        return BOS
    x = f[(f["magaza"] == m) & (f["tip"] == "Reklam Bedeli")].copy()
    x["gun"] = x["zaman"].dt.date
    return x


def ty_reklam_gunluk(a: Analiz, m: str) -> pd.DataFrame:
    """Gün başına Trendyol reklam harcaması ve restoranın payı (maliyet). Restoranın payı, kampanyaya kesilen Reklam Bedeli
    faturalarının kampanyanın harcama günlerine harcamayla orantılı dağıtılmasıyla bulunur: bazı kampanyalarda bedelin bir
    bölümünü ya da tamamını Trendyol karşılıyor. Günlük bütçeli kampanyada harcanmayan bütçe de restoranın payına girer."""
    if a.ty_reklam.empty:
        return pd.DataFrame(columns=["harcama", "maliyet"])
    r = a.ty_reklam[a.ty_reklam["magaza"] == m]
    if r.empty:
        return pd.DataFrame(columns=["harcama", "maliyet"])
    rk = a.ty_reklam_kampanya
    rk = rk[rk["magaza"] == m].set_index("kampanya") if not rk.empty else pd.DataFrame()
    katsayi = {k: (x.restoran_payi / x.harcama if x.harcama > 0 else 0.0) for k, x in rk.iterrows()}
    r = r.assign(maliyet=r["harcama"] * r["kampanya"].map(katsayi).fillna(1.0))
    return r.groupby("gun")[["harcama", "maliyet"]].sum()


def trend(a: Analiz, m: str) -> pd.DataFrame:
    """Dönem × platform: sipariş, brüt, iade, kampanya, komisyon, reklam, diğer, restorana kalan."""
    if a.siparis.empty:
        return BOS
    s = _pencere(a.siparis[a.siparis["magaza"] == m], a)
    rf = ty_reklam_faturasi(a, m)
    tr = a.ty_reklam[a.ty_reklam["magaza"] == m] if not a.ty_reklam.empty else BOS
    rg = ty_reklam_gunluk(a, m)
    yf = a.ys_fatura[a.ys_fatura["magaza"] == m] if not a.ys_fatura.empty else BOS
    plat = platformlar(a, m)
    satirlar = []
    for b, e in magaza_donemler(a, m):
        gun = (e - b).days + 1
        for p in plat:
            pa = a.platform_aralik.get((m, p))
            if pa and (e < donem_bas(pa[0]) or b > donem_bit(pa[1])):
                continue
            x = s[(s["platform"] == p) & (s["gun"] >= b) & (s["gun"] <= e)]
            satis = x[x["brut"] > 0]
            r = {"bas": b, "bit": e, "gun": gun, "platform": p, "siparis": len(satis), "brut": x["brut"].sum(),
                 "iade": x["iade"].sum(), "kampanya": x["kampanya"].sum(), "komisyon": x["komisyon"].sum(),
                 "reklam": x["reklam"].sum(), "diger": x["diger"].sum(), "kalan": x["kalan"].sum(), "reklam_eksik": False}
            if p == TY:
                # Restoranın reklam payı: kampanyaya kesilen Reklam Bedeli, kampanyanın harcama günlerine harcamayla orantılı
                # dağıtılır (toplu peşin faturalar dönemleri çarpıtmaz; Trendyol'un karşıladığı kısım restorana yazılmaz).
                # Reklam raporu yoksa fatura tarihine göre faturalanan tutar.
                if not tr.empty:
                    ek = rg[(rg.index >= b) & (rg.index <= e)]["maliyet"].sum()
                else:
                    ek = rf[(rf["gun"] >= b) & (rf["gun"] <= e)]["tutar"].sum() if not rf.empty else 0.0
                r["reklam"] += ek
                r["kalan"] -= ek
            else:
                fx = yf[(yf["bas"] == b) | ((yf["bas"] <= b) & (yf["bit"] >= e))] if not yf.empty else BOS
                if len(fx):
                    # Çakışan fatura dönemlerinde CPC mükerrer sayılmasın: bas == b öncelikli
                    tam = fx[fx["bas"] == b]
                    u = tam if len(tam) else fx.iloc[:1]
                    cpc = (u["cpc"] * (1 + KDV)).sum() + (u["diger_ek"] * (1 + KDV)).sum()
                    r["reklam"] += cpc
                    r["kalan"] -= cpc
                elif len(satis):
                    r["reklam_eksik"] = True
            satirlar.append(r)
    t = pd.DataFrame(satirlar)
    if t.empty:
        return t
    t["net"] = t["brut"] - t["iade"] - t["kampanya"]
    return t


def toplam_trend(t: pd.DataFrame) -> pd.DataFrame:
    if t.empty:
        return t
    sayisal = ["siparis", "brut", "iade", "kampanya", "komisyon", "reklam", "diger", "kalan", "net"]
    g = t.groupby(["bas", "bit", "gun"], as_index=False).agg({**{c: "sum" for c in sayisal}, "reklam_eksik": "any"})
    g["platform"] = "Toplam"
    return g


def aylik(t: pd.DataFrame) -> pd.DataFrame:
    if t.empty:
        return t
    x = t.copy()
    x["ay"] = x["bas"].map(lambda d: (d.year, d.month))
    sayisal = ["siparis", "brut", "iade", "kampanya", "komisyon", "reklam", "diger", "kalan", "net", "gun"]
    g = x.groupby(["ay", "platform"], as_index=False).agg({**{c: "sum" for c in sayisal}, "reklam_eksik": "any",
                                                           "bas": "min", "bit": "max"})
    return g


# ---- fatura kontrolü

def ty_komisyon_kontrol(a: Analiz, m: str, tur: str) -> pd.DataFrame:
    d = a.ty_dosya
    f = a.ty_fatura
    if d.empty:
        return BOS
    d = d[(d["magaza"] == m) & (d["tur"] == tur)].copy()
    tip = "Komisyon Faturası" if tur == "ty_online" else "Kapıda Ödeme İşlemleri Komisyon Kesinti Faturası"
    ff = f[(f["magaza"] == m) & (f["tip"] == tip)].copy() if not f.empty else pd.DataFrame(columns=["fatura_no", "tutar_r", "zaman", "tutar"])
    kullanilan = set()
    rows = []
    for _, r in d.sort_values("ilk").iterrows():
        aday = ff[(ff["tutar_r"] == r.tutar) & ~ff["fatura_no"].isin(kullanilan)]
        if len(aday):
            # aynı tutarda birden çok fatura olabilir: detaydaki son siparişten sonra kesilen en yakın fatura
            uzaklik = (aday["zaman"] - r.son).dt.total_seconds()
            uzaklik = uzaklik.where(uzaklik >= -86400, uzaklik.abs() + 1e9)
            x = aday.loc[uzaklik.idxmin()]
            kullanilan.add(x.fatura_no)
            rows.append({"donem": r.donem, "ilk": r.ilk, "son": r.son, "fatura_no": x.fatura_no, "fatura_tarihi": x.zaman,
                         "fatura": x.tutar, "detay": r.tutar, "fark": round(x.tutar - r.tutar, 2), "durum": "Tuttu"})
        else:
            durum = "Fatura listesi yok" if ff.empty and f.empty else "Listede bu tutarda fatura yok"
            rows.append({"donem": r.donem, "ilk": r.ilk, "son": r.son, "fatura_no": "", "fatura_tarihi": pd.NaT,
                         "fatura": np.nan, "detay": r.tutar, "fark": np.nan, "durum": durum})
    for _, x in ff[~ff["fatura_no"].isin(kullanilan)].iterrows():
        rows.append({"donem": donem_bas(x.zaman.date()) if pd.notna(x.zaman) else None, "ilk": pd.NaT, "son": pd.NaT,
                     "fatura_no": x.fatura_no, "fatura_tarihi": x.zaman, "fatura": x.tutar, "detay": np.nan, "fark": np.nan,
                     "durum": "Detay dosyası yok"})
    k = pd.DataFrame(rows)
    if k.empty:
        return k
    k = k.sort_values("fatura_tarihi", na_position="last")
    # analiz penceresi: dönemi pencereyle kesişenler
    return k[k["donem"].map(lambda d: d is not None and d <= a.son and donem_bit(d) >= a.bas)]


def ty_reklam_donem(a: Analiz, m: str) -> pd.DataFrame:
    r = _pencere(a.ty_reklam[a.ty_reklam["magaza"] == m], a) if not a.ty_reklam.empty else BOS
    rf = ty_reklam_faturasi(a, m)
    rf = _pencere(rf, a) if not rf.empty else rf
    s = _pencere(a.siparis[(a.siparis["magaza"] == m) & (a.siparis["platform"] == TY) & (a.siparis["brut"] > 0)], a)
    rg = ty_reklam_gunluk(a, m)
    rows = []
    for b, e in magaza_donemler(a, m):
        pa = a.platform_aralik.get((m, TY))
        if pa and (e < donem_bas(pa[0]) or b > donem_bit(pa[1])):
            continue
        x = r[(r["gun"] >= b) & (r["gun"] <= e)] if not r.empty else BOS
        fx = rf[(rf["gun"] >= b) & (rf["gun"] <= e)] if not rf.empty else BOS
        sx = s[(s["gun"] >= b) & (s["gun"] <= e)]
        rows.append({"bas": b, "bit": e, "gun": (e - b).days + 1,
                     "reklam_gun": int((x.groupby("gun")["harcama"].sum() > 0).sum()) if len(x) else 0,
                     "harcama": x["harcama"].sum() if len(x) else 0.0, "fatura": fx["tutar"].sum() if len(fx) else 0.0,
                     "maliyet": rg[(rg.index >= b) & (rg.index <= e)]["maliyet"].sum() if len(rg) else 0.0,
                     "gosterim": x["gosterim"].sum() if len(x) else 0, "tiklama": x["tiklama"].sum() if len(x) else 0,
                     "satis": x["satis"].sum() if len(x) else 0, "ciro": x["ciro"].sum() if len(x) else 0.0,
                     "yeni": x["yeni"].sum() if len(x) else 0, "ty_siparis": len(sx)})
    return pd.DataFrame(rows)


def ty_reklamli_gunler(a: Analiz, m: str) -> pd.DataFrame:
    """Trendyol'da reklamlı ve reklamsız günlerin günlük ortalamaları (yalnız Trendyol verisinin kapsadığı günler)."""
    if a.ty_reklam.empty:
        return BOS
    s = _pencere(a.siparis[(a.siparis["magaza"] == m) & (a.siparis["platform"] == TY)], a)
    if s.empty:
        return BOS
    gunler = pd.date_range(a.bas, a.son).date
    gs = s[s["brut"] > 0].groupby("gun").agg(siparis=("siparis", "size"), brut=("brut", "sum"))
    gk = s.groupby("gun")["kalan"].sum()
    h = a.ty_reklam[a.ty_reklam["magaza"] == m].groupby("gun")["harcama"].sum()
    d = pd.DataFrame(index=gunler)
    d["siparis"] = gs["siparis"].reindex(gunler).fillna(0).values
    d["brut"] = gs["brut"].reindex(gunler).fillna(0).values
    d["kalan"] = gk.reindex(gunler).fillna(0).values
    d["harcama"] = h.reindex(gunler).fillna(0).values
    d["reklamli"] = d["harcama"] > 0
    g = d.groupby("reklamli").agg(gun=("siparis", "size"), siparis=("siparis", "mean"), brut=("brut", "mean"),
                                  harcama=("harcama", "mean"))
    return g


def ys_reklam_donem(a: Analiz, m: str) -> pd.DataFrame:
    p = _pencere(a.ys_perf[a.ys_perf["magaza"] == m], a) if not a.ys_perf.empty else BOS
    s = _pencere(a.siparis[(a.siparis["magaza"] == m) & (a.siparis["platform"] == YS)], a) if not a.siparis.empty else BOS
    yf = a.ys_fatura[a.ys_fatura["magaza"] == m] if not a.ys_fatura.empty else BOS
    rows = []
    for b, e in magaza_donemler(a, m):
        x = p[(p["gun"] >= b) & (p["gun"] <= e)] if len(p) else BOS
        sx = s[(s["gun"] >= b) & (s["gun"] <= e)] if len(s) else BOS
        fx = yf[yf["bas"] == b] if len(yf) else BOS
        rows.append({"bas": b, "bit": e, "gun": (e - b).days + 1,
                     "cpc": (fx["cpc"].sum() * (1 + KDV)) if len(fx) else np.nan,
                     "joker": sx["reklam"].sum() if len(sx) else 0.0,
                     "joker_siparis": int(sx["joker"].sum()) if len(sx) else 0,
                     "goruntulenme": x["goruntulenme"].sum() if len(x) else np.nan, "menu": x["menu"].sum() if len(x) else np.nan,
                     "sepet": x["sepet"].sum() if len(x) else np.nan, "musteri": x["musteri"].sum() if len(x) else np.nan,
                     "siparis": int((sx["brut"] > 0).sum()) if len(sx) else 0})
    return pd.DataFrame(rows)


def ys_cpc_reklam_donem(a: Analiz, m: str) -> pd.DataFrame:
    """Yemeksepeti CPC kampanya raporu (ayrıntılı_rapor_*.xlsx): tıklama, sipariş, ciro, harcama, ROAS."""
    if a.ys_reklam.empty:
        return BOS
    r = _pencere(a.ys_reklam[a.ys_reklam["magaza"] == m], a)
    if r.empty:
        return BOS
    yf = a.ys_fatura[a.ys_fatura["magaza"] == m] if not a.ys_fatura.empty else BOS
    rows = []
    for b, e in magaza_donemler(a, m):
        x = r[(r["gun"] >= b) & (r["gun"] <= e)]
        if x.empty:
            continue
        fx = yf[yf["bas"] == b] if len(yf) else BOS
        maliyet = x["maliyet"].sum()
        ciro = x["ciro"].sum()
        tiklama = x["tiklama"].sum()
        siparis = x["siparis"].sum()
        rows.append({
            "bas": b, "bit": e, "aktif_gun": int((x.groupby("gun")["maliyet"].sum() > 0).sum()),
            "tiklama": tiklama, "siparis": siparis, "ciro": ciro,
            "maliyet": maliyet, "maliyet_kdv": maliyet * (1 + KDV),
            "fatura_cpc": fx["cpc"].sum() if len(fx) else np.nan,
            "fark": (fx["cpc"].sum() - maliyet) if len(fx) else np.nan,
            "roas": ciro / maliyet if maliyet > 0 else np.nan,
            "tik_basi": maliyet / tiklama if tiklama > 0 else np.nan,
            "sip_basi": maliyet / siparis if siparis > 0 else np.nan,
        })
    return pd.DataFrame(rows)


def ys_fatura_kontrol(a: Analiz, m: str) -> pd.DataFrame:
    if a.siparis.empty:
        return BOS
    s = a.siparis[(a.siparis["magaza"] == m) & (a.siparis["platform"] == YS)]
    yf = a.ys_fatura[a.ys_fatura["magaza"] == m] if not a.ys_fatura.empty else BOS
    rows = []
    for b, e in magaza_donemler(a, m):
        x = s[(s["gun"] >= b) & (s["gun"] <= e)]
        fx = yf[yf["bas"] == b] if len(yf) else BOS
        hesap = {"siparis": len(x), "brut": (x["brut"] - x["ys_kupon"]).sum(), "komisyon": x["ham_kom"].sum(),
                 "ind_kup": x["kampanya"].sum(), "nakit": x["nakit"].sum(), "kazanc": x["kalan"].sum()}
        if len(fx):
            f = fx.iloc[0]
            beklenen = round(hesap["kazanc"] - round(f.cpc * (1 + KDV), 2) - round(f.diger_ek * (1 + KDV), 2), 2)
            farklar = {"sipariş": f.siparis - hesap["siparis"], "brüt": f.brut - hesap["brut"], "komisyon": f.komisyon - hesap["komisyon"],
                       "indirim+kupon": (f.ind + f.kup) - hesap["ind_kup"], "nakit": f.nakit - hesap["nakit"],
                       "kazanç": f.toplam_kazanc - beklenen}
            sorun = [k for k, v in farklar.items() if abs(v) > (0.5 if k == "kazanç" else 0.05)]
            rows.append({"bas": b, "bit": e, "fatura_no": f.fatura_no, "siparis": f.siparis, "siparis_h": hesap["siparis"],
                         "brut": f.brut, "brut_h": hesap["brut"], "komisyon": f.komisyon, "komisyon_h": hesap["komisyon"],
                         "cpc": f.cpc, "kazanc": f.toplam_kazanc, "kazanc_h": beklenen, "fark": round(f.toplam_kazanc - beklenen, 2),
                         "durum": "Tuttu" if not sorun else "Fark: " + ", ".join(sorun)})
        elif len(x):
            kap = yf[(yf["bas"] <= b) & (yf["bit"] >= e)] if len(yf) else BOS
            if len(kap):
                f = kap.iloc[0]
                rows.append({"bas": b, "bit": e, "fatura_no": f.fatura_no, "siparis": np.nan, "siparis_h": hesap["siparis"],
                             "brut": np.nan, "brut_h": hesap["brut"], "komisyon": np.nan, "komisyon_h": hesap["komisyon"],
                             "cpc": np.nan, "kazanc": np.nan, "kazanc_h": hesap["kazanc"], "fark": np.nan, "durum": "Toplu faturada"})
            else:
                rows.append({"bas": b, "bit": e, "fatura_no": "", "siparis": np.nan, "siparis_h": hesap["siparis"],
                             "brut": np.nan, "brut_h": hesap["brut"], "komisyon": np.nan, "komisyon_h": hesap["komisyon"],
                             "cpc": np.nan, "kazanc": np.nan, "kazanc_h": hesap["kazanc"], "fark": np.nan, "durum": "Fatura özeti yok"})
    return pd.DataFrame(rows)


# ---- kampanyalar

def kampanyalar(a: Analiz, m: str) -> pd.DataFrame:
    k = a.kampanya
    if k.empty:
        return BOS
    k = _pencere(k[k["magaza"] == m].dropna(subset=["gun"]), a)
    s = _pencere(a.siparis[(a.siparis["magaza"] == m) & (a.siparis["brut"] > 0)], a)
    rows = []
    for (p, ad), x in k.groupby(["platform", "kampanya"]):
        ilk, son = x["gun"].min(), x["gun"].max()
        ps = s[s["platform"] == p]
        ic = ps[(ps["gun"] >= ilk) & (ps["gun"] <= son)]
        kamp_sip = set(x["siparis"])
        diger = ic[~ic["siparis"].isin(kamp_sip)]
        siparis = x["siparis"].nunique()
        maliyet = x["maliyet"].sum()
        ciro = x.drop_duplicates("siparis")["brut"].sum()

        def gunluk(b, e):
            if b is None or e is None or e < b or (e - b).days + 1 < 7:
                return np.nan
            w = ps[(ps["gun"] >= b) & (ps["gun"] <= e)]
            return len(w) / ((e - b).days + 1)
        # mağaza bu platformda analiz başından sonra açıldıysa öncesi açılış gününden sayılır
        acilis = max(a.bas, ps["gun"].min()) if len(ps) else a.bas
        once = gunluk(acilis, ilk - timedelta(days=1))
        sira = gunluk(ilk, son)
        sonra = gunluk(son + timedelta(days=1), a.son)
        rows.append({"platform": p, "ad": ad, "ilk": ilk, "son": son, "aktif_gun": x["gun"].nunique(), "siparis": siparis,
                     "pay": siparis / len(ic) if len(ic) else np.nan, "maliyet": maliyet, "satis": ciro,
                     "platform_maliyet": x["platform_maliyet"].sum(), "siparis_basi": maliyet / siparis if siparis else np.nan,
                     "sepet_kamp": ciro / siparis if siparis else np.nan,
                     "sepet_diger": diger["brut"].mean() if len(diger) else np.nan,
                     "maliyet_orani": maliyet / ciro if ciro else np.nan,
                     "once": once, "sira": sira, "sonra": sonra})
    t = pd.DataFrame(rows)
    if t.empty:
        return t
    # Yemeksepeti'nde kampanya adı yok: işletmenin karşıladıkları ilk kullanım sırasıyla numaralanır
    t = t.sort_values(["platform", "ilk", "ad"]).reset_index(drop=True)
    t["anahtar"] = t["ad"]
    no = 0
    adlar = []
    for _, r in t.iterrows():
        if r.platform == YS and r.maliyet > 0:
            no += 1
            adlar.append(f"Kampanya {no} ({r.ad})")
        else:
            adlar.append(r.ad)
    t["ad"] = adlar
    return t


def kampanya_donem(a: Analiz, m: str) -> pd.DataFrame:
    """Dönem × platform: kampanyalı sipariş payı ve kampanya maliyetinin brüt satışa oranı."""
    if a.siparis.empty:
        return BOS
    s = _pencere(a.siparis[(a.siparis["magaza"] == m) & (a.siparis["brut"] > 0)], a)
    rows = []
    for b, e in magaza_donemler(a, m):
        for p in platformlar(a, m):
            pa = a.platform_aralik.get((m, p))
            if pa and (e < donem_bas(pa[0]) or b > donem_bit(pa[1])):
                continue
            x = s[(s["platform"] == p) & (s["gun"] >= b) & (s["gun"] <= e)]
            rows.append({"bas": b, "bit": e, "platform": p, "siparis": len(x), "kampanyali": int((x["kampanya"] > 0).sum()),
                         "maliyet": x["kampanya"].sum(), "brut": x["brut"].sum()})
    return pd.DataFrame(rows)


# ---- müşteri algısı

def degerlendirmeler(a: Analiz, m: str) -> pd.DataFrame:
    parcalar = [d[d["magaza"] == m] for d in (a.ty_deg, a.ys_deg) if not d.empty]
    if not parcalar:
        return BOS
    d = pd.concat(parcalar, ignore_index=True)
    d["gun"] = d["zaman"].dt.date
    return d


def algi_donem(a: Analiz, m: str) -> pd.DataFrame:
    if a.siparis.empty:
        return BOS
    d = degerlendirmeler(a, m)
    d = _pencere(d, a) if not d.empty else d
    s = _pencere(a.siparis[(a.siparis["magaza"] == m) & (a.siparis["brut"] > 0)], a)
    p = _pencere(a.ys_perf[a.ys_perf["magaza"] == m], a) if not a.ys_perf.empty else BOS
    rows = []
    for b, e in magaza_donemler(a, m):
        for pl in platformlar(a, m):
            pa = a.platform_aralik.get((m, pl))
            if pa and (e < donem_bas(pa[0]) or b > donem_bit(pa[1])):
                continue
            x = d[(d["platform"] == pl) & (d["gun"] >= b) & (d["gun"] <= e)] if len(d) else BOS
            n_sip = int(((s["platform"] == pl) & (s["gun"] >= b) & (s["gun"] <= e)).sum())
            r = {"bas": b, "bit": e, "platform": pl, "siparis": n_sip, "adet": len(x),
                 "puan": x["puan"].mean() if len(x) else np.nan,
                 "dusuk": int((x["puan"] <= DUSUK_PUAN).sum()) if len(x) else 0,
                 "yorum": int((x["metin"] != "").sum()) if len(x) else 0,
                 "cevap": int((x["cevap"] != "").sum()) if len(x) else 0,
                 "lezzet": x["lezzet"].mean() if len(x) else np.nan, "servis": x["servis"].mean() if len(x) else np.nan,
                 "teslimat": x["teslimat"].mean() if len(x) else np.nan}
            if pl == YS and len(p):
                px = p[(p["gun"] >= b) & (p["gun"] <= e)]
                r.update({"yeni": px["yeni"].sum(), "donen": px["donen"].sum(), "iptal": px["isletme_iptal"].sum(),
                          "sikayet": px["sikayet"].sum(),
                          "hazirlama": (px["hazirlama"] * px["basarili"]).sum() / px["basarili"].sum() if px["basarili"].sum() else np.nan,
                          "kapali_oran": px["kapali_dk"].sum() / px["planli_dk"].sum() if px["planli_dk"].sum() else np.nan})
            rows.append(r)
    return pd.DataFrame(rows)


# ---------------------------------------------------------------- aylar, günler, reklam etkisi, ay ayrıntısı

GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]
INDIRIM_TOLERANSI = 5.0  # puan: indirim oranı bundan fazla farklı haftalardaki günler baza alınmaz
BAZ_HAFTA = 4  # tek günlük reklamın bazı: aynı haftagününün ±4 hafta içindeki reklamsız günleri
ONCE_GUN = 28  # sürekli reklamın bazı: başlamadan önceki 28 gün içindeki reklamsız günler


def ay_sonu(d: date) -> date:
    return (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def aylar(a: Analiz, m: str) -> pd.DataFrame:
    """Ay başına iki platformun toplamı; 'tam' sütunu ayın bütün günlerinin analizde olup olmadığını söyler."""
    t = toplam_trend(trend(a, m))
    if t.empty:
        return t
    y = aylik(t)
    y["tam"] = [b.day == 1 and s >= ay_sonu(b) for b, s in zip(y["bas"], y["bit"])]
    return y.sort_values("ay").reset_index(drop=True)


def gunluk(a: Analiz, m: str) -> pd.DataFrame:
    """Gün başına iki platformun siparişi, Trendyol reklam harcaması ve reklam türü (tekil / sürekli / boş)."""
    gunler = list(pd.date_range(a.bas, a.son).date)
    s = _pencere(a.siparis[a.siparis["magaza"] == m], a)
    d = pd.DataFrame(index=pd.Index(gunler, name="gun"))
    for p, k in ((TY, "ty"), (YS, "ys")):
        x = s[s["platform"] == p]
        d[f"{k}_siparis"] = x[x["brut"] > 0].groupby("gun").size().reindex(gunler).fillna(0).astype(int).values
        for c in ("brut", "kampanya", "kalan"):
            d[f"{k}_{c}"] = x.groupby("gun")[c].sum().reindex(gunler).fillna(0.0).values
    d["harcama"] = 0.0
    rg = ty_reklam_gunluk(a, m)
    d["maliyet"] = rg["maliyet"].reindex(gunler).fillna(0.0).values if len(rg) else 0.0
    d["tur"] = ""
    d["kampanya"] = ""
    r = a.ty_reklam[(a.ty_reklam["magaza"] == m) & (a.ty_reklam["harcama"] > 0)] if not a.ty_reklam.empty else BOS
    if len(r):
        d["harcama"] = r.groupby("gun")["harcama"].sum().reindex(gunler).fillna(0.0).values
        rk = a.ty_reklam_kampanya
        gun_sayisi = rk[rk["magaza"] == m].set_index("kampanya")["gun"].to_dict()
        for g_, x in r.groupby("gun"):
            if g_ in d.index:
                kamp = sorted(set(x["kampanya"]))
                d.at[g_, "kampanya"] = ", ".join(kamp)
                d.at[g_, "tur"] = "tekil" if all(gun_sayisi.get(k, 0) == 1 for k in kamp) else "sürekli"
    return d


def _ty_acilis(d: pd.DataFrame) -> date:
    """Mağazanın Trendyol'daki ilk siparişli günü: daha önceki boş günler baza alınmaz (mağaza henüz açık değildi)."""
    dolu = [g_ for g_ in d.index if d.at[g_, "ty_siparis"] > 0]
    return dolu[0] if dolu else d.index[0]


def _haftalik_indirim(d: pd.DataFrame) -> dict:
    """ISO hafta → Trendyol indirim oranı (puan)."""
    toplam: dict = {}
    for g_, r in d.iterrows():
        k = tuple(pd.Timestamp(g_).isocalendar()[:2])
        ind, brut = toplam.get(k, (0.0, 0.0))
        toplam[k] = (ind + r.ty_kampanya, brut + r.ty_brut)
    return {k: (i / b * 100 if b else np.nan) for k, (i, b) in toplam.items()}


def tekil_reklam(a: Analiz, m: str) -> pd.DataFrame:
    """Tek günlük Trendyol reklamları: o gün, aynı haftagününün reklamsız ve benzer indirimli günleriyle karşılaştırılır.
    Net etki = (restorana kalan − bazın kalanı) − reklam bedeli; yemek maliyeti dahil değil, kârın üst sınırıdır."""
    rk = a.ty_reklam_kampanya
    if rk.empty or a.ty_reklam.empty:
        return BOS
    d = gunluk(a, m)
    acilis = _ty_acilis(d)
    hafta = _haftalik_indirim(d)
    hk = lambda g_: hafta.get(tuple(pd.Timestamp(g_).isocalendar()[:2]), np.nan)  # noqa: E731
    s = _pencere(a.siparis[(a.siparis["magaza"] == m) & (a.siparis["platform"] == TY) & (a.siparis["brut"] > 0)], a)
    r = a.ty_reklam[(a.ty_reklam["magaza"] == m) & (a.ty_reklam["harcama"] > 0)]
    rows = []
    for _, k in rk[(rk["magaza"] == m) & (rk["gun"] == 1)].iterrows():
        x = r[r["kampanya"] == k.kampanya]
        gun_ = x["gun"].min()
        if gun_ < a.bas or gun_ > a.son:
            continue
        harcama = x["harcama"].sum()
        aday = [gun_ + timedelta(days=7 * i) for i in range(-BAZ_HAFTA, BAZ_HAFTA + 1) if i]
        aday = [g_ for g_ in aday if acilis <= g_ <= a.son and d.at[g_, "harcama"] == 0]
        ref = hk(gun_)
        kars = [g_ for g_ in aday if pd.isna(ref) or abs(hk(g_) - ref) <= INDIRIM_TOLERANSI]
        notlar = []
        if len(aday) > len(kars):
            notlar.append(f"{len(aday) - len(kars)} gün farklı indirim döneminde olduğu için baza alınmadı")
        b = d.loc[kars] if kars else d.iloc[0:0]
        bas_t = pd.Timestamp(k.baslangic) if k.baslangic is not None and pd.notna(k.baslangic) else None
        saat = bas_t.time() if bas_t is not None and bas_t.date() == gun_ else None

        def sonra(g_):
            w = s[s["gun"] == g_]
            return int((w["zaman"].dt.time >= saat).sum()) if saat else np.nan
        baz_sip = b["ty_siparis"].mean() if len(b) else np.nan
        baz_kalan = b["ty_kalan"].mean() if len(b) else np.nan
        kalan_fark = d.at[gun_, "ty_kalan"] - baz_kalan
        maliyet = d.at[gun_, "maliyet"]  # restoranın payı; harcamanın bir bölümünü Trendyol karşılamış olabilir
        if len(kars) < 2:
            notlar.append("benzer indirim döneminde karşılaştırılabilir gün 2'den az: sonuç güvenilir değil")
        rows.append({"gun": gun_, "haftagunu": GUNLER[gun_.weekday()], "kampanya": k.kampanya, "saat": saat, "harcama": harcama,
                     "maliyet": maliyet, "siparis": int(d.at[gun_, "ty_siparis"]), "baz": baz_sip,
                     "baz_min": b["ty_siparis"].min() if len(b) else np.nan, "baz_max": b["ty_siparis"].max() if len(b) else np.nan,
                     "fark": d.at[gun_, "ty_siparis"] - baz_sip,
                     "basabas": maliyet / (baz_kalan / baz_sip) if baz_sip and baz_kalan and baz_sip > 0 else np.nan,
                     "kalan_fark": kalan_fark, "net": kalan_fark - maliyet,
                     "saat_sonra": sonra(gun_), "baz_saat_sonra": float(np.mean([sonra(g_) for g_ in kars])) if kars and saat else np.nan,
                     "karsilastirma": ", ".join(f"{g_.day:02d}.{g_.month:02d}" for g_ in kars),
                     "guvenilir": len(kars) >= 2, "not": "; ".join(notlar)})
    return pd.DataFrame(rows)


def surekli_reklam(a: Analiz, m: str) -> pd.DataFrame:
    """Art arda en az 3 gün süren Trendyol reklam dönemleri: dönem içi ile başlamadan önceki reklamsız günler karşılaştırılır."""
    if a.ty_reklam.empty:
        return BOS
    d = gunluk(a, m)
    gunler = [g_ for g_ in d.index if d.at[g_, "tur"] == "sürekli"]
    kosular, simdiki = [], []
    for g_ in gunler:
        if simdiki and (g_ - simdiki[-1]).days > 1:
            kosular.append(simdiki)
            simdiki = []
        simdiki.append(g_)
    if simdiki:
        kosular.append(simdiki)

    def olc(x):
        return {"gun": len(x), "siparis": x["ty_siparis"].mean() if len(x) else np.nan, "kalan": x["ty_kalan"].mean() if len(x) else np.nan,
                "indirim": x["ty_kampanya"].sum() / x["ty_brut"].sum() * 100 if len(x) and x["ty_brut"].sum() else np.nan,
                "harcama": x["harcama"].mean() if len(x) else np.nan, "maliyet": x["maliyet"].mean() if len(x) else np.nan}
    acilis = _ty_acilis(d)
    rows = []
    for k in kosular:
        if len(k) < 3:
            continue
        ic = d.loc[k]
        once_g = [g_ for g_ in d.index if max(acilis, k[0] - timedelta(days=ONCE_GUN)) <= g_ < k[0] and d.at[g_, "harcama"] == 0]
        once = olc(d.loc[once_g]) if once_g else olc(d.iloc[0:0])
        sira = olc(ic)
        net = (sira["kalan"] - once["kalan"]) - sira["maliyet"] if once["gun"] >= 5 else np.nan
        rows.append({"bas": k[0], "bit": k[-1], "kampanya": ", ".join(sorted(set(", ".join(ic["kampanya"]).split(", ")))),
                     "once": once, "sira": sira, "net": net,
                     "not": "" if once["gun"] >= 5 else "öncesinde karşılaştırmaya yetecek reklamsız gün yok (en az 5 gün gerekir)"})
    return pd.DataFrame(rows)


def ay_ayrintisi(a: Analiz, m: str, bas: date, son: date) -> dict:
    """Bir ayın saat, haftagünü, platform, ürün ve kampanya kırılımları."""
    s = a.siparis[(a.siparis["magaza"] == m) & (a.siparis["gun"] >= bas) & (a.siparis["gun"] <= son)]
    satis = s[s["brut"] > 0]
    plat = platformlar(a, m)
    sonuc = {}
    saat = satis.groupby([satis["zaman"].dt.hour, "platform"]).size().unstack(fill_value=0)
    sonuc["saat"] = saat.reindex(columns=plat, fill_value=0)
    gunler = pd.Series(pd.date_range(bas, son)).dt.day_of_week.value_counts()
    hg = satis.groupby([satis["zaman"].dt.day_of_week, "platform"]).size().unstack(fill_value=0).reindex(range(7), fill_value=0)
    sonuc["haftagunu"] = hg.reindex(columns=plat, fill_value=0).div(gunler.reindex(range(7)).replace(0, np.nan), axis=0)
    t = trend(a, m)
    t = t[(t["bas"] >= bas) & (t["bit"] <= son)].groupby("platform")[["siparis", "brut", "kampanya", "komisyon", "reklam", "diger",
                                                                          "iade", "kalan"]].sum()
    sonuc["platform"] = t.reindex(plat)
    u = a.urun
    if not u.empty:
        u = u[(u["magaza"] == m) & (u["gun"] >= bas) & (u["gun"] <= son)]
        sonuc["urun"] = u.groupby(["platform", "urun"], as_index=False).agg(adet=("adet", "sum"), ciro=("ciro", "sum"))
    k = a.kampanya
    if not k.empty:
        k = k[(k["magaza"] == m) & (k["gun"] >= bas) & (k["gun"] <= son)]
        adlar = kampanyalar(a, m)
        harita = dict(zip(zip(adlar["platform"], adlar["anahtar"]), adlar["ad"])) if not adlar.empty else {}
        kk = k.groupby(["platform", "kampanya"], as_index=False).agg(siparis=("siparis", "nunique"), maliyet=("maliyet", "sum"),
                                                                    platform_maliyet=("platform_maliyet", "sum"),
                                                                    ilk=("gun", "min"), son=("gun", "max"))
        kk["ad"] = [harita.get((p, n), n) for p, n in zip(kk["platform"], kk["kampanya"])]
        # kampanyalı satış: kampanyanın uygulandığı siparişlerin brüt tutarı (her sipariş bir kez)
        satis = k.drop_duplicates(["platform", "kampanya", "siparis"]).groupby(["platform", "kampanya"])["brut"].sum()
        kk["satis"] = [satis.get((p, n), 0.0) for p, n in zip(kk["platform"], kk["kampanya"])]
        sonuc["kampanya"] = kk
    return sonuc


# ---------------------------------------------------------------- ödeme ve hakediş kontrolü


def _ay_etiketten(metin: str) -> tuple[int, int] | None:
    parca = str(metin).strip().split()
    if len(parca) != 2 or parca[0] not in AY_UZUN:
        return None
    try:
        return (int(parca[1]), AY_UZUN.index(parca[0]) + 1)
    except ValueError:
        return None


def odeme_ozeti(a: Analiz, m: str) -> dict:
    """Trendyol (Cari Ekstre + Stopaj + Reklam cüzdanı) ve Yemeksepeti (Faturalar + Ödemeler + Faturalanmamış siparişler)."""
    sonuc: dict = {}

    # ---- Trendyol Go
    ek = a.ty_ekstre[a.ty_ekstre["magaza"] == m] if not a.ty_ekstre.empty else BOS
    st = a.ty_stopaj[a.ty_stopaj["magaza"] == m] if not a.ty_stopaj.empty else BOS
    tr = a.ty_reklam[a.ty_reklam["magaza"] == m] if not a.ty_reklam.empty else BOS
    tf = a.ty_fatura[a.ty_fatura["magaza"] == m] if not a.ty_fatura.empty else BOS
    ty_s = a.siparis[(a.siparis["magaza"] == m) & (a.siparis["platform"] == TY)] if not a.siparis.empty else BOS
    if len(ek):
        ek = ek[ek["gun"] >= a.bas].copy()
    if len(ek):
        topla = lambda f, col="borc": float(ek.loc[ek["fis"] == f, col].sum())  # noqa: E731
        satis = topla("Satış", "alacak")
        gelen_havale = topla("Gelen Havale", "alacak")
        indirim = topla("İndirim", "borc")
        kupon = topla("Kupon", "borc")
        komisyon = topla("Komisyon Faturası", "borc")
        kapida_kom = topla("Kapıda Ödeme İşlemleri Komisyon Kesinti Faturası", "borc")
        reklam_bedeli = topla("Reklam Bedeli", "borc")
        stopaj = topla("E-ticaret Stopajı", "borc")
        odeme = topla("Ödeme", "borc")
        bilinen_fis = {
            "Satış", "Gelen Havale", "İndirim", "Kupon", "Komisyon Faturası",
            "Kapıda Ödeme İşlemleri Komisyon Kesinti Faturası", "Reklam Bedeli", "E-ticaret Stopajı", "Ödeme",
        }
        diger_rows = ek[~ek["fis"].isin(bilinen_fis)]
        diger_net = float((diger_rows["alacak"] - diger_rows["borc"]).sum())
        net_hakedis = satis + gelen_havale - indirim - kupon - komisyon - kapida_kom - reklam_bedeli - stopaj + diger_net
        beklenen = round(net_hakedis - odeme, 2)
        faturasiz_sip = set(ek.loc[(ek["fis"] == "Satış") & (ek["fatura_no"] == ""), "siparis"]) - {""}
        faturasiz_satir = ek[ek["siparis"].isin(faturasiz_sip)] if faturasiz_sip else BOS
        faturasiz_tutar = float((faturasiz_satir["alacak"] - faturasiz_satir["borc"]).sum()) if len(faturasiz_satir) else 0.0
        odemeler = ek[ek["fis"] == "Ödeme"].sort_values("zaman", ascending=False).reset_index(drop=True)

        # Reklam cüzdanı: satın alınan Reklam Bedeli - fiili harcanan reklam (Trendyol'un karşıladıkları dahil)
        rek_fatura = float(tf[tf["tip"] == "Reklam Bedeli"]["tutar"].sum()) if len(tf) else reklam_bedeli
        rek_harcama = float(tr["harcama"].sum()) if len(tr) else np.nan
        rk = a.ty_reklam_kampanya[a.ty_reklam_kampanya["magaza"] == m] if not a.ty_reklam_kampanya.empty else BOS
        ty_pay = float(rk["trendyol_payi"].sum()) if len(rk) else 0.0
        restoran_rek_harcama = (rek_harcama - ty_pay) if pd.notna(rek_harcama) else np.nan
        reklam_bakiye = (reklam_bedeli - restoran_rek_harcama) if pd.notna(restoran_rek_harcama) else np.nan

        # Stopaj beyanı karşılaştırması
        stopaj_beyan = float(st["stopaj"].sum()) if len(st) else 0.0
        stopaj_fark = 0.0
        if len(st):
            st_ay = st.assign(_ym=st["beyan"].map(_ay_etiketten)).dropna(subset=["_ym"]).groupby("_ym")["stopaj"].sum()
            ek_st = ek[ek["fis"] == "E-ticaret Stopajı"].copy()
            ek_st["_ym"] = ek_st["gun"].map(lambda d: (d.year, d.month))
            ek_ay = ek_st.groupby("_ym")["borc"].sum()
            ortak_ay = set(st_ay.index) & set(ek_ay.index)
            if ortak_ay:
                stopaj_fark = round(sum(float(ek_ay[k]) - float(st_ay[k]) for k in ortak_ay), 2)

        sonuc[TY] = {
            "ekstre_var": True,
            "ilk": ek["gun"].min(),
            "son": ek["gun"].max(),
            "satis": satis,
            "indirim": indirim + kupon,
            "komisyon": komisyon + kapida_kom,
            "reklam_bedeli": reklam_bedeli,
            "stopaj": stopaj,
            "gelen_havale": gelen_havale,
            "diger_net": diger_net,
            "net_hakedis": net_hakedis,
            "odeme": odeme,
            "odeme_adet": len(odemeler),
            "beklenen": beklenen,
            "odemeler": odemeler,
            "faturasiz_siparis": len(faturasiz_sip),
            "faturasiz_tutar": faturasiz_tutar,
            "reklam_fatura": rek_fatura,
            "reklam_harcama": rek_harcama,
            "trendyol_reklam_payi": ty_pay,
            "reklam_bakiye": reklam_bakiye,
            "stopaj_beyan": stopaj_beyan,
            "stopaj_fark": stopaj_fark,
            "stopaj_df": st,
        }
    elif len(ty_s) or len(tf):
        ty_s_win = ty_s[ty_s["gun"] >= a.bas] if len(ty_s) else BOS
        tf_win = tf[tf["zaman"].dt.date >= a.bas] if len(tf) else BOS
        rek_fat = float(tf_win[tf_win["tip"] == "Reklam Bedeli"]["tutar"].sum()) if len(tf_win) else 0.0
        hakedis = (float(ty_s_win["kalan"].sum()) if len(ty_s_win) else 0.0) - rek_fat
        sonuc[TY] = {
            "ekstre_var": False,
            "ilk": ty_s_win["gun"].min() if len(ty_s_win) else None,
            "son": ty_s_win["gun"].max() if len(ty_s_win) else None,
            "net_hakedis": hakedis,
            "reklam_bedeli": rek_fat,
            "stopaj_beyan": float(st["stopaj"].sum()) if len(st) else 0.0,
        }

    # ---- Yemeksepeti
    yf = a.ys_fatura[(a.ys_fatura["magaza"] == m) & (a.ys_fatura["bit"] >= a.bas)].copy() if not a.ys_fatura.empty else BOS
    ys_s = a.siparis[(a.siparis["magaza"] == m) & (a.siparis["platform"] == YS) & (a.siparis["gun"] >= a.bas)] if not a.siparis.empty else BOS
    if len(yf) or len(ys_s):
        yo = a.ys_odeme.copy() if not a.ys_odeme.empty else BOS
        fat_set = set(yf["fatura_no"]) if len(yf) else set()
        odenen_id_map: dict[str, dict] = {}
        fark_kayitlari = []
        if len(yo) and len(yf):
            yf_odeme = yf.set_index("fatura_no")["toplam_odeme"].to_dict()
            for _, row in yo.iterrows():
                ids = [x.strip() for x in str(row.faturalar).split(",") if x.strip()]
                es = [i for i in ids if i in fat_set]
                if not es:
                    continue
                grup_bekl = sum(float(yf_odeme[i]) for i in es)
                if len(es) == len(ids) and abs(float(row.tutar) - grup_bekl) > 1.0:
                    fark_kayitlari.append({"odeme_no": row.odeme_no, "gun": row.gun, "fatura": grup_bekl, "odeme": float(row.tutar)})
                for i in es:
                    odenen_id_map[i] = {"odeme_no": row.odeme_no, "odeme_gun": row.gun, "odeme_tutar": float(row.tutar)}
        odenen_fat = yf[yf["fatura_no"].isin(odenen_id_map)] if len(yf) else BOS
        odenmemis_fat = yf[~yf["fatura_no"].isin(odenen_id_map)].sort_values("bas", ascending=False) if len(yf) else BOS

        # Aynı ödemeye birden fazla fatura bağlıysa banka ödemesi mükerrer toplanmasın
        if len(yo) and len(yf):
            eslesen_od = yo[yo["faturalar"].map(lambda s: any(i.strip() in fat_set for i in str(s).split(",")))]
            banka_odenen = float(eslesen_od["tutar"].sum())
            odeme_adet = len(eslesen_od)
        else:
            banka_odenen, odeme_adet = 0.0, 0

        son_fat_bit = yf["bit"].max() if len(yf) else None
        if len(ys_s):
            faturasiz_s = ys_s[ys_s["gun"] > son_fat_bit] if son_fat_bit is not None else ys_s
        else:
            faturasiz_s = BOS
        faturasiz_kazanc = float(faturasiz_s["kalan"].sum()) if len(faturasiz_s) else 0.0
        faturasiz_nakit = float(faturasiz_s["nakit"].sum()) if len(faturasiz_s) else 0.0
        faturasiz_alacak = round(faturasiz_kazanc - faturasiz_nakit, 2)
        odenmemis_tutar = float(odenmemis_fat["toplam_odeme"].sum()) if len(odenmemis_fat) else 0.0
        sonuc[YS] = {
            "odeme_var": len(yo) > 0,
            "fatura_adet": len(yf),
            "toplam_kazanc": float(yf["toplam_kazanc"].sum()) if len(yf) else 0.0,
            "tahsil_nakit": float(yf["nakit"].sum()) if len(yf) else 0.0,
            "odenecek_toplam": float(yf["toplam_odeme"].sum()) if len(yf) else 0.0,
            "odenen_adet": len(odenen_fat),
            "odeme_kayit_adet": odeme_adet,
            "banka_odenen": banka_odenen,
            "odenmemis_adet": len(odenmemis_fat),
            "odenmemis_tutar": odenmemis_tutar,
            "odenmemis_df": odenmemis_fat,
            "odenen_map": odenen_id_map,
            "fark_kayitlari": fark_kayitlari,
            "son_fatura_bit": son_fat_bit,
            "faturasiz_adet": len(faturasiz_s),
            "faturasiz_brut": float(faturasiz_s["brut"].sum()) if len(faturasiz_s) else 0.0,
            "faturasiz_kazanc": faturasiz_kazanc,
            "faturasiz_nakit": faturasiz_nakit,
            "faturasiz_alacak": faturasiz_alacak,
            "beklenen_toplam": round(odenmemis_tutar + faturasiz_alacak, 2),
        }
    return sonuc


# ---------------------------------------------------------------- uyarılar

def _tl(x: float) -> str:
    return f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + " TL"


def _uyarilari_topla(a: Analiz) -> None:
    U = a.uyarilar
    if not a.ys_fatura.empty:
        x = a.ys_fatura[(a.ys_fatura["magaza"] == "") & (a.ys_fatura["bit"] >= a.bas) & (a.ys_fatura["bas"] <= a.son)]
        for _, r in x.iterrows():
            U.append(Uyari("", "hata", f"Yemeksepeti {etiket(r.bas, r.bit)} fatura özeti ({r.fatura_no}) hiçbir mağazanın siparişleriyle "
                           "eşleşmedi: sipariş sayısı ya da brüt satış tutmuyor, veya o dönemin sipariş listesi eksik."))
    for m in a.magazalar:
        plat = platformlar(a, m)
        if not plat and (a.ty_ekstre.empty or not (a.ty_ekstre["magaza"] == m).any()):
            kod = a.magaza_no.get(m, {}).get(YS, "—")
            U.append(Uyari(m, "bilgi", f"{m} (Yemeksepeti şube kodu: {kod}) için bu dönemde henüz sipariş veya fatura verisi yok; altyapı yeni veri için hazır."))
            continue
        if TY in plat and YS in plat:
            ty_a = a.platform_aralik.get((m, TY))
            ys_a = a.platform_aralik.get((m, YS))
            if ty_a and ys_a and ty_a[1] < min(a.son, ys_a[1]) - timedelta(days=3):
                U.append(Uyari(m, "uyari", f"Trendyol Go verisi {ty_a[1].strftime('%d.%m.%Y')} tarihine kadar mevcut; "
                               f"sonraki dönemlerde ({ty_a[1].strftime('%d.%m.%Y')} sonrası) yalnız Yemeksepeti verisi gösterildi."))
        for tur, ad in (("ty_online", "komisyon"), ("ty_kapida", "kapıda ödeme")):
            k = ty_komisyon_kontrol(a, m, tur)
            if k.empty:
                continue
            bozuk = k[k["durum"] != "Tuttu"]
            for durum, x in bozuk.groupby("durum"):
                U.append(Uyari(m, "hata" if "yok" in durum.lower() or "fark" in durum.lower() else "uyari",
                               f"Trendyol {ad} faturası: {len(x)} kayıtta “{durum}”."))
        if not a.ty_satir_sapma.empty:
            x = _pencere(a.ty_satir_sapma[a.ty_satir_sapma["magaza"] == m].assign(gun=lambda d: d["zaman"].dt.date), a)
            if len(x):
                U.append(Uyari(m, "uyari", f"Trendyol detayında {len(x)} satırda komisyon formülden sapıyor (toplam {_tl(x['fark'].sum())})."))
        rk = a.ty_reklam_kampanya
        if not rk.empty:
            x = rk[(rk["magaza"] == m) & (rk["son"] >= a.bas)]
            kapsamaz = x[x["durum"] == "Fatura listesi bu tarihi kapsamıyor"]
            if len(kapsamaz):
                U.append(Uyari(m, "bilgi", "Trendyol fatura listesi şu reklam kampanyalarının başladığı tarihi kapsamıyor: "
                               + ", ".join(kapsamaz["kampanya"]) + ". Daha eski tarihten indirilmiş liste gerekir."))
            x = x[x["durum"] != "Fatura listesi bu tarihi kapsamıyor"]
            trendyol = x[x["trendyol_payi"] > 0]
            fazla = x[x["durum"] == "Fatura harcamadan fazla"]
            parca = []
            if trendyol["trendyol_payi"].sum() > 50:
                ayrinti = [f"{r.kampanya} ({'tamamı' if r.fatura == 0 else 'bir bölümü'}, {_tl(r.trendyol_payi)})"
                           for r in trendyol.sort_values("ilk").itertuples()]
                parca.append(f"Bazı reklam kampanyalarında bedelin bir bölümünü ya da tamamını Trendyol karşıladı: toplam "
                             f"{_tl(trendyol['trendyol_payi'].sum())} ({', '.join(ayrinti)}).")
            if (fazla["fark"].sum()) > 50:
                ayrinti = [f"{r.kampanya} ({_tl(r.fark)})" for r in fazla.sort_values("ilk").itertuples()]
                parca.append(f"Şu kampanyalarda kesilen bedel harcamadan fazla, harcanmayan bütçe için iade faturası görünmüyor: "
                             f"{', '.join(ayrinti)}.")
            if parca:
                parca.append(f"Toplam reklam harcaması {_tl(x['harcama'].sum())}, restorana kesilen Reklam Bedeli "
                             f"{_tl(x['fatura'].sum())}. Raporda reklam maliyeti olarak restorana kesilen tutar kullanıldı.")
                U.append(Uyari(m, "bilgi", " ".join(parca)))
        if not a.ty_fatura.empty:
            f = a.ty_fatura[(a.ty_fatura["magaza"] == m)]
            f = f[(f["zaman"].dt.date >= a.bas) & (f["zaman"].dt.date <= a.son)]
            bilinmeyen = f[~f["tip"].isin(["Komisyon Faturası", "Kapıda Ödeme İşlemleri Komisyon Kesinti Faturası", "Reklam Bedeli"])]
            for tip, x in bilinmeyen.groupby("tip"):
                U.append(Uyari(m, "bilgi", f"Trendyol fatura listesinde incelenmeyen fatura türü: “{tip}” ({len(x)} adet, {_tl(x['tutar'].sum())})."))
        if YS in plat:
            k = ys_fatura_kontrol(a, m)
            yok = k[k["durum"] == "Fatura özeti yok"] if not k.empty else k
            if len(yok):
                U.append(Uyari(m, "hata", f"Yemeksepeti fatura özeti eksik: {len(yok)} dönem (reklam bedeli ve fatura kontrolü bu dönemlerde yapılamadı)."))
            fark = k[k["durum"].str.startswith("Fark")] if not k.empty else k
            for _, r in fark.iterrows():
                U.append(Uyari(m, "hata", f"Yemeksepeti {etiket(r.bas, r.bit)} faturası: {r.durum[6:]} tutmuyor."))
        od = odeme_ozeti(a, m)
        if TY in od and od[TY].get("ekstre_var"):
            ty_od = od[TY]
            U.append(Uyari(m, "bilgi", f"Trendyol cari hesap ({ty_od['ilk'].strftime('%d.%m')}–{ty_od['son'].strftime('%d.%m.%Y')}): "
                           f"bankaya ödenen {_tl(ty_od['odeme'])} ({ty_od['odeme_adet']} ödeme), beklenen bakiye {_tl(ty_od['beklenen'])} "
                           f"(stopaj {_tl(ty_od['stopaj'])} dahil)."))
            if abs(ty_od["stopaj_fark"]) > 5:
                U.append(Uyari(m, "uyari", f"Trendyol cari ekstre stopajı ile Stopaj Bildirimi arasında {_tl(ty_od['stopaj_fark'])} fark var."))
        if YS in od:
            ys_od = od[YS]
            if ys_od["fark_kayitlari"]:
                U.append(Uyari(m, "hata", f"Yemeksepeti ödeme listesi ile fatura Toplam Ödeme tutarı {len(ys_od['fark_kayitlari'])} kayıtta tutmuyor."))
            if ys_od["odenmemis_adet"]:
                U.append(Uyari(m, "bilgi", f"Yemeksepeti: faturası kesilmiş henüz ödenmemiş {ys_od['odenmemis_adet']} dönem ({_tl(ys_od['odenmemis_tutar'])})."))
            if ys_od["fatura_adet"] == 0 and ys_od["faturasiz_adet"] > 0:
                U.append(Uyari(m, "uyari", f"Yemeksepeti: {ys_od['faturasiz_adet']} sipariş için henüz fatura özeti/ödeme yok (tahmini alacak {_tl(ys_od['faturasiz_alacak'])})."))
        if not a.ys_sapma.empty:
            x = _pencere(a.ys_sapma[a.ys_sapma["magaza"] == m], a)
            dus = x[x["neden"].str.contains("Kazanç beklenenden")]
            if len(dus):
                U.append(Uyari(m, "hata", f"Yemeksepeti'nde {len(dus)} siparişte kazanç beklenenden farklı (sipariş tutarı ödemeye yansımamış olabilir)."))
            ko = x[x["neden"].str.contains("Komisyon oranı") & ~x["neden"].str.contains("Kazanç")]
            if len(ko):
                U.append(Uyari(m, "uyari", f"Yemeksepeti'nde {len(ko)} siparişte komisyon oranı olağandan farklı."))
        if not a.siparis.empty:
            s = a.siparis[(a.siparis["magaza"] == m)]
            bil = s[s["bilinmeyen"].abs() > 0]
            if len(bil):
                U.append(Uyari(m, "uyari", f"Trendyol detayında tanınmayan işlem tipi: {len(bil)} sipariş."))
