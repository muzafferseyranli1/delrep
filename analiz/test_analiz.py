"""
Sentetik veriyle analiz testleri (gerçek fatura gerekmez; buradaki bütün tutarlar uydurmadır).
Çalıştırma (pandas ve openpyxl kurulu bir ortamda):  python3 -m unittest analiz/test_analiz.py
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from datetime import date, datetime

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import calistir  # noqa: E402
import hesap  # noqa: E402
import okuma  # noqa: E402

MAGAZA = {"Mağaza No'su": 1, "Mağaza Adı": "Deneme Pide"}


def ty_satir(kayit, tip, siparis, zaman, urun, tutar, hak, sat, **ek):
    r = {"Kayıt No": kayit, "İşlem Tipi": tip, "Sipariş No": siparis, "Sipariş Tarihi": zaman, "İşlem Tarihi": zaman,
         "Satıcı": "Deneme", "Ürün Adı": urun, "Komisyon Oranı": 13.8, "Trendyol Hakediş": hak, "Satıcı Hakediş": sat,
         "Toplam Tutar": tutar, "Uygulama Adı": "Uber Eats TrendyolGo", **MAGAZA}
    r.update(ek)
    return r


def ys_siparis(no, zaman, odeme, ara, ind, kom, vergi, kazanc, nakit):
    return {"Restoran Adı": "Deneme Pide", "Sipariş No": no, "Şube No": "ab1", "Ödeme Türü": odeme, "Sipariş Durumu": "Alındı",
            "Siparişin Alındığı Zaman": zaman, "Ara Toplam": ara, "İndirim (İşletme tarafından karşılandı)": ind,
            "Kupon (İşletme tarafından karşılandı)": "0,00", "Komisyon": kom, "Vergi ücreti": vergi, "Reklam ücreti": "0,00",
            "Pazarlama ücretlerinin nedenleri": "", "Restoran para iadeleri": "0,00", "Faturalandırılabilir": "evet",
            "Tahmini Kazanç": kazanc, "İşletme tarafından tahsil edilmiş nakit tutar": nakit,
            "Yemeksepeti tarafından finanse edilen indirim": "0,00", "Yemeksepeti tarafından finanse edilen kupon": "0,00",
            "Sipariş ürünleri": "1 x Kaşarlı Pide"}


def ornek_veri(d, kazanc="1071.67"):
    on = pd.DataFrame([
        ty_satir(1, "Satış", "A1", "01.10.2026 12:30", "Kaşarlı Pide", 100.0, 13.80, 86.20),
        ty_satir(2, "İndirim", "A1", "01.10.2026 12:30", "Kaşarlı Pide - (300 TL’ye Varan İndirim - 20.00₺)", -20.0, -2.76, -17.24),
        ty_satir(3, "Satış", "B1", "05.10.2026 19:10", "Karışık Pide", 200.0, 27.60, 172.40),
    ])
    on.to_excel(os.path.join(d, "prod_2026_1_SaticiFatura_1_08.10.2026-01.00.xlsx"), index=False, sheet_name="Settlements")
    kp = pd.DataFrame([ty_satir(10, "Satış", "K1", "03.10.2026 13:00", "Kıymalı Pide", 300.0, 37.26, 232.74,
                                **{"Satıcı İndirim": -30.0, "Satici Kupon": 0, "TGO İndirim": 0, "TGO Kupon": 0, "Ödeme Tipi": "Kapıda Nakit"})])
    kp.to_excel(os.path.join(d, "PayWithOnDelivery_Komisyon_Fatura_Detayi_v1.xlsx"), index=False, sheet_name="Settlements")
    pd.DataFrame([
        {"Fatura No": "GCF1", "Tutar": -38.64, "Fatura Tipi": "Komisyon Faturası", "Kategori": "Komisyon Faturası",
         "Fatura Tarihi": "07.10.2026 03:00", "Statü": "Faturalandırıldı"},
        {"Fatura No": "GDF1", "Tutar": -37.26, "Fatura Tipi": "Kapıda Ödeme İşlemleri Komisyon Kesinti Faturası",
         "Kategori": "Kesinti Faturası", "Fatura Tarihi": "08.10.2026 02:00", "Statü": "Faturalandırıldı"},
        {"Fatura No": "GDF2", "Tutar": -30.00, "Fatura Tipi": "Reklam Bedeli", "Kategori": "Kesinti Faturası",
         "Fatura Tarihi": "05.10.2026 12:00", "Statü": "Faturalandırıldı"},
    ]).to_excel(os.path.join(d, "Faturalar_liste.xlsx"), index=False, sheet_name="Detay")
    # tek günlük reklam: kampanya adı başlangıç zamanı (05.10 12:00), fatura aynı dakikada kesilmiş
    pd.DataFrame([{"Şube No": 1, "Şube Adı": "Deneme Pide", "Gün": "2026-10-05", "Reklam Harcaması": 30.0, "Gösterim Sayısı": 100,
                   "Tıklanma Sayısı": 5, "Satış Adedi": 1, "Yeni Müşteri Sayısı": 1, "Ciro": 200.0, "Tıklanma Başına Maliyet": 6,
                   "Satış Başına Maliyet": 30, "Tıklanma Oranı": 5, "Reklam Getiri Katsayısı": 6.7, "Bölge Adı": "Bölge 1"}]
                 ).to_excel(os.path.join(d, "Reklam-05101200(deneme).xlsx"), index=False, sheet_name="Store Reports")
    pd.DataFrame([{"Müşteri Mesajı": "<script>alert(1)</script> soğuktu", "Restoran Cevabı": None, "Sipariş Tarihi": "05.10.2026 19:10",
                   "Değerlendirme Tarihi": "06.10.2026 10:00", "Lezzet Puanı": "2,00", "Servis Puanı": "3,00", "Teslimat Puanı": "1,00",
                   "Ortalama Puan": "2,00", "Beğenilen Ürünler": None, "Platform": "Trendyol Go"}]
                 ).to_excel(os.path.join(d, "x_1_Değerlendirmeler_07.10.2026.xlsx"), index=False)
    # Yemeksepeti: sipariş listesi Türkçe sayı biçiminde, fatura özeti noktalı ondalıkla gelir
    pd.DataFrame([
        ys_siparis("ab1-1", "2026-10-02 12:00:00", "Online", "1.000,00", "150,00", "102,00", "28,13", "719,87", "0,00"),
        ys_siparis("ab1-2", "2026-10-04 20:00:00", "Kapıda Ödeme", "500,00", "75,00", "51,00", "10,20", "363,80", "425,00"),
    ]).to_csv(os.path.join(d, "ys_siparis.csv"), index=False)
    pd.DataFrame([{"Fatura No": "200", "Başlangıç Tarihi": "2026-10-01", "Bitiş Tarihi": "2026-10-07", "Toplam Kazanç": kazanc,
                   "Sipariş Sayısı": "2", "Tahsil Edilen Nakit Tutarı": "-425.00", "Toplam Ödeme": "646.67", "Brüt Satışlar": "1500.00",
                   "Komisyon Bedeli": "-153.00", "Toplam Ek Ücretler": "-10.00", "Ek Ücret Nedenleri": "Öne Çıkan Reklam Gelirleri (CPC)",
                   "Ek Ücretler / Kesintiler": "-10.00", "İşletme Tarafından Karşılanan İndirimler": "-225.00",
                   "İşletme Tarafından Karşılanan Kuponlar": "0.00", "Pazarlama Ücretleri": "0.00"}]
                 ).to_csv(os.path.join(d, "ys_fatura.csv"), index=False)
    pd.DataFrame([{"Tarih": t, "Restoran No": "ab1", "Şube Adı": "Deneme Pide", "Başarılı siparişler": "1", "Görüntülenme Sayısı": "100",
                   "Menü Görüntüleme Sayısı": "20", "Sepete eklenen ürünler": "5", "Sipariş Veren Müşteri Sayısı": "1"}
                  for t in ("2026-10-01", "2026-10-07")]).to_csv(os.path.join(d, "ys_performans.csv"), index=False)


class Donemler(unittest.TestCase):
    def test_fatura_donemleri(self):
        self.assertEqual(hesap.donemler(date(2026, 9, 1), date(2026, 10, 10))[3:6],
                         [(date(2026, 9, 22), date(2026, 9, 28)), (date(2026, 9, 29), date(2026, 9, 30)), (date(2026, 10, 1), date(2026, 10, 7))])
        self.assertEqual(hesap.donem_bit(date(2027, 2, 22)), date(2027, 2, 28))
        self.assertEqual(hesap.donem_bit(date(2028, 2, 29)), date(2028, 2, 29))
        self.assertEqual(hesap.etiket(date(2026, 10, 29), date(2026, 10, 31)), "29–31 Eki")


class Donusturuculer(unittest.TestCase):
    def test_sayi(self):
        self.assertEqual(okuma.sayi("1.364,50"), 1364.5)
        self.assertEqual(okuma.sayi("169799.75"), 169799.75)
        self.assertEqual(okuma.sayi("5,00"), 5.0)
        self.assertEqual(okuma.sayi(""), 0.0)
        self.assertEqual(okuma.sayi(12), 12.0)

    def test_kampanya_adi(self):
        self.assertEqual(hesap.ty_kampanya_adi("Pide - (300 TL’ye Varan İndirim - 111.79₺)"), "300 TL'ye Varan İndirim")
        self.assertEqual(hesap.ty_kampanya_adi("Tabak (150 gr) - (Plus Yemek Kuponu (Mobil Uygulamaya Özel) - 96.47₺)"),
                         "Plus Yemek Kuponu (Mobil Uygulamaya Özel)")
        self.assertEqual(hesap.ty_kampanya_adi("Ayran"), "(adı yok)")

    def test_reklam_kodu(self):
        self.assertEqual(hesap.reklam_kodu_zamani("12091428", date(2026, 9, 12)), datetime(2026, 9, 12, 14, 28))
        self.assertEqual(hesap.reklam_kodu_zamani("30121000P", date(2027, 1, 1)), datetime(2026, 12, 30, 10, 0))


class UctanUca(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.girdi = os.path.join(self.d, "girdi")
        os.makedirs(self.girdi)
        os.environ["ANALIZ_BASLANGIC"] = "2026-10-01"

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)
        os.environ.pop("ANALIZ_BASLANGIC", None)

    def calistir(self):
        rapor_yolu = os.path.join(self.d, "rapor.html")
        kod = calistir.main(self.girdi, os.path.join(self.d, "c"), rapor_yolu)
        with open(os.path.join(self.d, "c", "ozet.json"), encoding="utf-8") as f:
            ozet = json.load(f)
        with open(rapor_yolu, encoding="utf-8") as f:
            return kod, ozet, f.read()

    def test_menu_indirimi(self):
        ornek_veri(self.girdi)
        # 06.10'da %15 menü indirimiyle 100 TL'lik ürün 85 TL'ye satılmış; Trendyol bunu 85 TL'lik satış olarak raporlar
        pd.DataFrame([ty_satir(20, "Satış", "C1", "06.10.2026 13:00", "Kaşarlı Pide", 85.0, 11.73, 73.27)]).to_excel(
            os.path.join(self.girdi, "prod_2026_1_SaticiFatura_2_08.10.2026-01.00.xlsx"), index=False, sheet_name="Settlements")
        g = okuma.oku(self.girdi)
        menu = [{"magaza_no": "1", "oran": 15.0, "bas": pd.Timestamp("2026-10-05 00:00"), "bit": None}]
        t0 = hesap.trend(hesap.kur(g, date(2026, 10, 1)), "Deneme Pide").set_index("platform").loc[hesap.TY]
        a = hesap.kur(g, date(2026, 10, 1), menu)
        t1 = hesap.trend(a, "Deneme Pide").set_index("platform").loc[hesap.TY]
        self.assertAlmostEqual(t1["brut"] - t0["brut"], 15.0)  # 85 → 100 liste fiyatı
        self.assertAlmostEqual(t1["kampanya"] - t0["kampanya"], 15.0)
        for c in ("komisyon", "kalan", "net"):  # restorana kalan ve komisyon değişmez
            self.assertAlmostEqual(t1[c], t0[c])
        k = a.kampanya
        self.assertAlmostEqual(k[k["kampanya"] == "Menü indirimi %15 (tüm ürünlerde)"]["maliyet"].sum(), 15.0)
        # 05.10'daki 200 TL'lik satış liste fiyatı olamayacağı için (200/0,85) indirimsiz sayılır
        self.assertEqual(len(k[(k["siparis"] == "B1") & k["kampanya"].str.startswith("Menü")]), 0)
        u = a.urun[a.urun["platform"] == hesap.TY]
        self.assertAlmostEqual(u["ciro"].sum(), 700.0)  # 100 + 200 + 300 + 100
        bilgi = [x.metin for x in a.uyarilar if "menü indirimi" in x.metin]
        self.assertEqual(len(bilgi), 1)
        self.assertIn("1 satış satırı liste fiyatına çevrildi", bilgi[0])
        self.assertIn("1 satır fiyatı indirimsiz", bilgi[0])
        # calistir.py kayıtları fatura klasörünün üst klasöründen okur
        with open(os.path.join(self.d, hesap.MENU_INDIRIM_DOSYASI), "w", encoding="utf-8") as f:
            json.dump({"indirimler": [{"platform": "Trendyol Go", "magaza_no": "1", "oran": 15, "bas": "2026-10-05T00:00", "bit": None}]}, f)
        kod, ozet, _ = self.calistir()
        self.assertEqual(kod, 0)
        self.assertTrue(any("menü indirimi %15" in u["metin"] for u in ozet["uyarilar"]))

    def test_liste_fiyati(self):
        s = hesap.liste_fiyati(pd.Series([85.0, 649.83, 200.0, 50.0, 688.5, 974.74, 266.48]),
                               pd.Series([15.0, 15.0, 15.0, 0.0, 15.0, 15.0, 5.0]))
        self.assertEqual(s.tolist(), [100.0, 764.5, 200.0, 50.0, 810.0, 1146.75, 280.5])  # 1146,75: 1,5 porsiyon

    def test_toplamlar_ve_kontroller(self):
        ornek_veri(self.girdi)
        # birebir kopya bir kez sayılmalı
        shutil.copy(os.path.join(self.girdi, "prod_2026_1_SaticiFatura_1_08.10.2026-01.00.xlsx"),
                    os.path.join(self.girdi, "prod_2026_1_SaticiFatura_1_08.10.2026-01.00 (1).xlsx"))
        kod, ozet, html = self.calistir()
        self.assertEqual(kod, 0)
        self.assertEqual((ozet["bas"], ozet["son"]), ("2026-10-01", "2026-10-07"))
        self.assertEqual(ozet["magazalar"], ["Deneme Pide"])
        self.assertEqual([u for u in ozet["uyarilar"] if u["seviye"] == "hata"], [])
        self.assertTrue(any(k["durum"].startswith("kopya") for k in ozet["dosyalar"]))

        a = hesap.kur(okuma.oku(self.girdi), date(2026, 10, 1))
        t = hesap.trend(a, "Deneme Pide").set_index("platform")
        self.assertEqual(int(t.loc[hesap.TY, "siparis"]), 3)
        self.assertAlmostEqual(t.loc[hesap.TY, "brut"], 600.0)
        self.assertAlmostEqual(t.loc[hesap.TY, "kampanya"], 50.0)
        self.assertAlmostEqual(t.loc[hesap.TY, "komisyon"], 75.90)
        self.assertAlmostEqual(t.loc[hesap.TY, "reklam"], 30.0)
        self.assertAlmostEqual(t.loc[hesap.TY, "kalan"], 444.10)  # satıcı hakedişi 474,10 − reklam 30
        self.assertEqual(int(t.loc[hesap.YS, "siparis"]), 2)
        self.assertAlmostEqual(t.loc[hesap.YS, "kampanya"], 225.0)
        self.assertAlmostEqual(t.loc[hesap.YS, "komisyon"], 183.60)
        self.assertAlmostEqual(t.loc[hesap.YS, "reklam"], 12.0)
        self.assertAlmostEqual(t.loc[hesap.YS, "kalan"], 1071.67)
        self.assertEqual(set(hesap.ty_komisyon_kontrol(a, "Deneme Pide", "ty_online")["durum"]), {"Tuttu"})
        self.assertEqual(set(hesap.ty_komisyon_kontrol(a, "Deneme Pide", "ty_kapida")["durum"]), {"Tuttu"})
        self.assertEqual(set(hesap.ys_fatura_kontrol(a, "Deneme Pide")["durum"]), {"Tuttu"})
        k = hesap.kampanyalar(a, "Deneme Pide").set_index("ad")
        self.assertIn("300 TL'ye Varan İndirim", k.index)
        self.assertIn("Kampanya 1 (%15 indirim)", k.index)

        # reklam: fatura kampanyaya bağlanır, gün "tekil" sayılır; tek haftalık veride baz yok, sonuç güvenilir değil
        rk = a.ty_reklam_kampanya.set_index("kampanya")
        self.assertEqual(rk.loc["05101200", "durum"], "Tutuyor")
        self.assertEqual(hesap.gunluk(a, "Deneme Pide").loc[date(2026, 10, 5), "tur"], "tekil")
        tek = hesap.tekil_reklam(a, "Deneme Pide")
        self.assertEqual(len(tek), 1)
        self.assertFalse(bool(tek.iloc[0]["guvenilir"]))
        # ay ve ay ayrıntısı
        ay = hesap.aylar(a, "Deneme Pide")
        self.assertEqual(len(ay), 1)
        self.assertFalse(bool(ay.iloc[0]["tam"]))  # yalnız 1–7 Ekim
        ayr = hesap.ay_ayrintisi(a, "Deneme Pide", date(2026, 10, 1), date(2026, 10, 7))
        self.assertEqual(int(ayr["saat"].sum().sum()), 5)
        self.assertAlmostEqual(ayr["urun"][ayr["urun"]["platform"] == hesap.TY]["ciro"].sum(), 600.0)

        self.assertIn("Ekim 2026", html)
        self.assertIn("Günlük sipariş ve reklam günleri", html)
        self.assertTrue(html.lower().startswith("<!doctype html"))
        self.assertIn("Deneme Pide", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn("<script>alert", html)

    def test_fatura_tutmazsa_hata(self):
        ornek_veri(self.girdi, kazanc="1076.67")
        kod, ozet, _ = self.calistir()
        self.assertEqual(kod, 0)
        self.assertTrue(any(u["seviye"] == "hata" and "kazanç" in u["metin"] for u in ozet["uyarilar"]))

    def test_veri_yoksa_3(self):
        self.assertEqual(calistir.main(self.girdi, os.path.join(self.d, "c"), os.path.join(self.d, "r.html")), 3)


class YeniOzellikler(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.girdi = os.path.join(self.tmp.name, "g")
        self.cikti = os.path.join(self.tmp.name, "c")
        os.makedirs(self.girdi)

    def tearDown(self):
        self.tmp.cleanup()

    def _xlsx(self, ad: str, rows: list[dict], sayfa: str = "Detay"):
        import pandas as pd
        yol = os.path.join(self.girdi, ad)
        with pd.ExcelWriter(yol) as w:
            pd.DataFrame(rows).to_excel(w, sheet_name=sayfa, index=False)

    def _csv(self, ad: str, rows: list[dict]):
        import pandas as pd
        pd.DataFrame(rows).to_csv(os.path.join(self.girdi, ad), index=False)

    def test_cari_ekstre_stopaj_ve_beklenen_bakiye(self):
        import rapor
        # Trendyol komisyon detayı + Cari Hesap Ekstresi + Stopaj Bildirimi
        self._xlsx("SaticiFatura_1.xlsx", [
            {"Kayıt No": "K1", "İşlem Tipi": "Satış", "Sipariş No": "9001", "Sipariş Tarihi": "05.09.2026 12:00",
             "İşlem Tarihi": "05.09.2026 12:00", "Ürün Adı": "Tandır", "Komisyon Oranı": 10.0,
             "Toplam Tutar": 1100.0, "Trendyol Hakediş": 110.0, "Satıcı Hakediş": 990.0,
             "Uygulama Adı": "TrendyolGo", "Mağaza No'su": "479288", "Mağaza Adı": "Yerinde Tandır"},
        ], sayfa="Settlements")
        self._xlsx("Faturalar_1.xlsx", [
            {"Fatura No": "F1", "Tutar": -110.0, "Fatura Tipi": "Komisyon Faturası", "Fatura Tarihi": "08.09.2026 02:00", "Statü": "Kesildi"},
            {"Fatura No": "R1", "Tutar": -100.0, "Fatura Tipi": "Reklam Bedeli", "Fatura Tarihi": "05.09.2026 10:00", "Statü": "Kesildi"},
        ])
        self._xlsx("Cari_Hesap_Ekstresi_test.xlsx", [
            {"İşlem Tarihi": "05.09.2026 12:00", "Kalem NO": "KL1", "Fiş Türü": "Satış", "Dekont NO": "-", "Açıklama": "Satış",
             "Borç": 0.0, "Alacak": 1100.0, "Sipariş No": "9001", "Ödeme Numarası": "-", "Vade Tarihi": "07.09.2026 16:00",
             "Komisyon Faturası No": "GCF1", "Sipariş Tarihi": "05.09.2026 12:00", "Mağaza No'su": "479288", "Mağaza Adı": "Yerinde Tandır"},
            {"İşlem Tarihi": "05.09.2026 12:01", "Kalem NO": "KL2", "Fiş Türü": "Komisyon Faturası", "Dekont NO": "-", "Açıklama": "Kom",
             "Borç": 110.0, "Alacak": 0.0, "Sipariş No": "9001", "Ödeme Numarası": "-", "Vade Tarihi": "07.09.2026 16:00",
             "Komisyon Faturası No": "GCF1", "Sipariş Tarihi": "05.09.2026 12:00", "Mağaza No'su": "479288", "Mağaza Adı": "Yerinde Tandır"},
            {"İşlem Tarihi": "05.09.2026 10:00", "Kalem NO": "KL3", "Fiş Türü": "Reklam Bedeli", "Dekont NO": "-", "Açıklama": "Reklam",
             "Borç": 100.0, "Alacak": 0.0, "Sipariş No": "-", "Ödeme Numarası": "-", "Vade Tarihi": "05.09.2026 10:00",
             "Komisyon Faturası No": "-", "Sipariş Tarihi": "", "Mağaza No'su": "", "Mağaza Adı": ""},
            {"İşlem Tarihi": "07.09.2026 02:30", "Kalem NO": "-", "Fiş Türü": "E-ticaret Stopajı", "Dekont NO": "-", "Açıklama": "Stopaj",
             "Borç": 10.0, "Alacak": 0.0, "Sipariş No": "-", "Ödeme Numarası": "-", "Vade Tarihi": "06.09.2026 23:59",
             "Komisyon Faturası No": "-", "Sipariş Tarihi": "", "Mağaza No'su": "", "Mağaza Adı": ""},
            {"İşlem Tarihi": "07.09.2026 02:31", "Kalem NO": "KL4", "Fiş Türü": "Ödeme", "Dekont NO": "-", "Açıklama": "6742062 - OD1",
             "Borç": 500.0, "Alacak": 0.0, "Sipariş No": "-", "Ödeme Numarası": "OD1", "Vade Tarihi": "07.09.2026 16:00",
             "Komisyon Faturası No": "-", "Sipariş Tarihi": "", "Mağaza No'su": "", "Mağaza Adı": ""},
        ])
        self._xlsx("StopajBildirimi_202609.xlsx", [
            {"Stopaj Beyan Dönemi": "Eylül 2026", "İşlem Tipi": "Satış", "Sipariş Numarası": "9001", "Kayıt Numarası": "ST1",
             "Ürün Adı / Açıklama": "Tandır", "Sipariş Tarihi": "05.09.2026 12:00", "Ürün Tutarı (KDV Dahil)": 1100.0,
             "E-ticaret Stopaj Matrahı (KDV Hariç Ürün Bedeli)": 1000.0, "Düzeltilen Stopaj Tutarı ": 0.0,
             "Bidirilen Toplam E-ticaret Stopajı Tutarı": 10.0, "Mağaza No'su": "479288"},
        ], sayfa="Stopaj Bildirimi")

        g = okuma.oku(self.girdi)
        a = hesap.kur(g, date(2026, 1, 1))
        self.assertIn("Kıymalı", a.magazalar)
        self.assertEqual(a.magaza_no["Kıymalı"][hesap.YS], "qic4")
        od = hesap.odeme_ozeti(a, "Yerinde Tandır")[hesap.TY]
        self.assertTrue(od["ekstre_var"])
        self.assertAlmostEqual(od["net_hakedis"], 880.0, places=2)
        self.assertAlmostEqual(od["odeme"], 500.0, places=2)
        self.assertAlmostEqual(od["beklenen"], 380.0, places=2)
        self.assertAlmostEqual(od["stopaj"], 10.0, places=2)
        self.assertAlmostEqual(od["stopaj_fark"], 0.0, places=2)
        html = rapor.uret(a, g)
        self.assertIn("Ödemeler, stopaj ve beklenen hakediş", html)
        self.assertIn("Kıymalı", html)

    def test_ty_gecmis_siparisler_ve_iade(self):
        import rapor
        self._xlsx("SaticiFatura_1.xlsx", [
            {"Kayıt No": "K1", "İşlem Tipi": "Satış", "Sipariş No": "9001", "Sipariş Tarihi": "05.09.2026 12:00",
             "İşlem Tarihi": "05.09.2026 12:00", "Ürün Adı": "Pide", "Komisyon Oranı": 10.0,
             "Toplam Tutar": 300.0, "Trendyol Hakediş": 30.0, "Satıcı Hakediş": 270.0,
             "Uygulama Adı": "TrendyolGo", "Mağaza No'su": "3046", "Mağaza Adı": "Yerinde Pide"},
        ], sayfa="Settlements")

        def kalem(no, urun, adet, fiyat, dk, platform="TrendyolGo"):
            t0 = datetime(2026, 9, 5, 12, 0)
            return {"Restoran Id": 3046, "Restoran Adı": "Yerinde Pide", "Teslimat Modeli": "Restoran Kuryesi",
                    "Ödeme Yöntemi": "Online Kredi Kartı", "Platform tipi": platform, "Sipariş Kodu": "00A",
                    "Sipariş Tarihi": t0, "Kuryeye Teslim Tarihi": t0 + pd.Timedelta(minutes=dk - 2), "Sipariş Numarası": no,
                    "Ürün Adı": urun, "Sipariş Statüsü": "Teslim Edildi", "Adet": adet, "Birim Fiyatı": fiyat,
                    "Teslim Tarihi": t0 + pd.Timedelta(minutes=dk)}
        satirlar = [kalem(9001, "Pide", 2, 100.0, 30), kalem(9001, "Ayran", 1, 100.0, 30), kalem(9002, "Pide", 1, 100.0, 60, "Galaxy")]
        self._xlsx("Siparisleriniz_eski.xlsx", satirlar, sayfa="Siparisler")
        self._xlsx("Siparisleriniz_yeni.xlsx", satirlar[:2], sayfa="Siparisler")  # aynı sipariş ikinci dökümde: iki kez sayılmamalı
        self._csv("TY_iptal_iade.csv", [
            {"Restoran Id": "3046", "Restoran Adı": "Yerinde Pide", "Platform tipi": "TrendyolGo", "Sipariş Numarası": "9001",
             "Sipariş Tarihi": "05.09.2026 12:00", "Sipariş Statüsü": "İade Onaylandı", "Sipariş Tutarı": "300.00",
             "Ödeme Yöntemi": "Online Kredi Kartı", "İade Tutarı": "100.00", "İade Talep Tarihi": "05.09.2026 13:00",
             "İade Nedeni": "Eksik ürün", "Kusur": "Satıcı kusurlu"},
            {"Restoran Id": "3046", "Restoran Adı": "Yerinde Pide", "Platform tipi": "TrendyolGo", "Sipariş Numarası": "9003",
             "Sipariş Tarihi": "06.09.2026 12:00", "Sipariş Statüsü": "İptal Edildi", "Sipariş Tutarı": "250.00",
             "Ödeme Yöntemi": "Online Kredi Kartı", "İade Tutarı": "", "İade Talep Tarihi": "", "İade Nedeni": "Müşteri iptal etti",
             "Kusur": ""},
        ])
        g = okuma.oku(self.girdi)
        self.assertTrue(all(k.durum == "okundu" for k in g.kayitlar if k.tur == okuma.TUR_ADLARI["ty_gecmis"]))
        a = hesap.kur(g, date(2026, 1, 1))
        s = a.ty_gecmis.set_index("siparis")
        self.assertEqual(sorted(s.index), ["9001", "9002", "9003"])
        self.assertAlmostEqual(s.loc["9001", "tutar"], 300.0)
        self.assertEqual(s.loc["9001", "kalem"], 2)
        self.assertEqual(s.loc["9001", "durum"], "İade Onaylandı")
        self.assertAlmostEqual(s.loc["9001", "iade_tutar"], 100.0)
        self.assertAlmostEqual(s.loc["9002", "toplam_dk"], 60.0)
        self.assertEqual(s.loc["9003", "kalem"], 0)
        self.assertEqual(int(a.ty_gecmis_urun[a.ty_gecmis_urun["urun"] == "Pide"]["adet"].sum()), 3)
        html = rapor.uret(a, g)
        self.assertIn("6. Trendyol sipariş operasyonu", html)
        self.assertIn("Galaxy (Uber Eats / GetirYemek kanalı)", html)
        self.assertIn("İptal ve iadeler (2)", html)

    def test_ys_odeme_cpc_ve_bos_ys2(self):
        import rapor
        # Ocak + Kasım YS verisi, 1 ödenmiş + 1 ödenmemiş fatura, 1 faturasız sipariş, CPC raporu ve 3 sütunlu ys2_tandir
        self._csv("ys1.csv", [
            {"Restoran Adı": "Yerinde Pide", "Şube No": "pjz7", "Sipariş No": "S1", "Siparişin Alındığı Zaman": "2026-01-03 13:00",
             "Sipariş ürünleri": "Pide", "Faturalandırılabilir": "Evet", "Ödeme Türü": "Online", "Ara Toplam": "1000.00", "Restoran para iadeleri": "0",
             "İndirim (İşletme tarafından karşılandı)": "0", "Kupon (İşletme tarafından karşılandı)": "0",
             "Yemeksepeti tarafından finanse edilen indirim": "0", "Yemeksepeti tarafından finanse edilen kupon": "0",
             "Komisyon": "100.00", "Vergi ücreti": "29.09", "Reklam ücreti": "0", "Tahmini Kazanç": "870.91",
             "İşletme tarafından tahsil edilmiş nakit tutar": "0", "Pazarlama ücretlerinin nedenleri": ""},
            {"Restoran Adı": "Yerinde Pide", "Şube No": "pjz7", "Sipariş No": "S2", "Siparişin Alındığı Zaman": "2026-11-02 13:00",
             "Sipariş ürünleri": "Pide", "Faturalandırılabilir": "Evet", "Ödeme Türü": "Online", "Ara Toplam": "1000.00", "Restoran para iadeleri": "0",
             "İndirim (İşletme tarafından karşılandı)": "0", "Kupon (İşletme tarafından karşılandı)": "0",
             "Yemeksepeti tarafından finanse edilen indirim": "0", "Yemeksepeti tarafından finanse edilen kupon": "0",
             "Komisyon": "100.00", "Vergi ücreti": "29.09", "Reklam ücreti": "0", "Tahmini Kazanç": "870.91",
             "İşletme tarafından tahsil edilmiş nakit tutar": "0", "Pazarlama ücretlerinin nedenleri": ""},
            {"Restoran Adı": "Yerinde Pide", "Şube No": "pjz7", "Sipariş No": "S3", "Siparişin Alındığı Zaman": "2026-11-09 13:00",
             "Sipariş ürünleri": "Pide", "Faturalandırılabilir": "Evet", "Ödeme Türü": "Online", "Ara Toplam": "500.00", "Restoran para iadeleri": "0",
             "İndirim (İşletme tarafından karşılandı)": "0", "Kupon (İşletme tarafından karşılandı)": "0",
             "Yemeksepeti tarafından finanse edilen indirim": "0", "Yemeksepeti tarafından finanse edilen kupon": "0",
             "Komisyon": "50.00", "Vergi ücreti": "14.55", "Reklam ücreti": "0", "Tahmini Kazanç": "435.45",
             "İşletme tarafından tahsil edilmiş nakit tutar": "0", "Pazarlama ücretlerinin nedenleri": ""},
        ])
        self._csv("ys2_pide.csv", [
            {"Tarih": "2026-01-03", "Restoran No": "pjz7", "Şube Adı": "Yerinde Pide", "Görüntülenme Sayısı": 100, "Başarılı siparişler": 1},
            {"Tarih": "2026-11-14", "Restoran No": "pjz7", "Şube Adı": "Yerinde Pide", "Görüntülenme Sayısı": 100, "Başarılı siparişler": 0},
        ])
        self._csv("ys2_tandir_bos.csv", [
            {"Tarih": "2026-11-01", "Restoran No": "ithr", "Şube Adı": "Yerinde Tandır"},
        ])
        self._csv("ys5.csv", [
            {"Fatura No": "YF1", "Başlangıç Tarihi": "2026-01-01", "Bitiş Tarihi": "2026-01-07", "Sipariş Sayısı": "1",
             "Brüt Satışlar": "1000.00", "Komisyon Bedeli": "-100.00", "Tahsil Edilen Nakit Tutarı": "0",
             "Toplam Ek Ücretler": "0", "Ek Ücret Nedenleri": "", "Toplam Kazanç": "870.91", "Toplam Ödeme": "870.91"},
            {"Fatura No": "YF2", "Başlangıç Tarihi": "2026-11-01", "Bitiş Tarihi": "2026-11-07", "Sipariş Sayısı": "1",
             "Brüt Satışlar": "1000.00", "Komisyon Bedeli": "-100.00", "Tahsil Edilen Nakit Tutarı": "0",
             "Toplam Ek Ücretler": "-100.00", "Ek Ücret Nedenleri": "Öne Çıkan Reklam Gelirleri (CPC)",
             "Toplam Kazanç": "750.91", "Toplam Ödeme": "750.91"},
        ])
        self._csv("ys_odemeler.csv", [
            {"Ödeme No": "YP1", "Sözleşme No": "4FQ", "Ödeme Tarihi": "2026-01-10", "Toplam Ödeme": "870.91",
             "Sipariş Sayısı": "1", "Ekli Faturaların ID'leri": "YF1"},
        ])
        self._xlsx("ayrintili_rapor.xlsx", [
            {"Tarih": "2026-11-02", "Şube Adı": "Yerinde Pide", "Şube ID": "pjz7", "Reklam ürünü": "Premium Position",
             "Durum": "aktif", "Kampanya ID": "K1", "Menü görüntülenmesi (tıklama)": 10, "Siparişler": 2,
             "Satış cirosu": 2000.0, "Maliyet": 100.0, "Reklam yatırımının getirisi": 20.0},
        ], sayfa="Campaign Performance")

        g = okuma.oku(self.girdi)
        self.assertIn("ys_performans", g.tablolar)
        self.assertIn("ys_odeme", g.tablolar)
        self.assertIn("ys_reklam", g.tablolar)
        a = hesap.kur(g, date(2026, 1, 1))
        od = hesap.odeme_ozeti(a, "Yerinde Pide")[hesap.YS]
        self.assertAlmostEqual(od["banka_odenen"], 870.91, places=2)
        self.assertEqual(od["odenmemis_adet"], 1)
        self.assertAlmostEqual(od["odenmemis_tutar"], 750.91, places=2)
        self.assertEqual(od["faturasiz_adet"], 1)
        self.assertAlmostEqual(od["faturasiz_alacak"], 435.45, places=2)
        self.assertAlmostEqual(od["beklenen_toplam"], 750.91 + 435.45, places=2)
        cpc = hesap.ys_cpc_reklam_donem(a, "Yerinde Pide")
        self.assertAlmostEqual(cpc["roas"].iloc[0], 20.0, places=2)
        html = rapor.uret(a, g)
        self.assertIn("Yemeksepeti CPC kampanya performansı", html)


if __name__ == "__main__":
    unittest.main()
