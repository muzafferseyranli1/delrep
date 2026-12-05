import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import path from "node:path";
import { DosyaHatasi } from "./dosyalar";

/**
 * Trendyol menü indirimi kayıtları.
 * Trendyol'da "Tüm Ürünlerde %X İndirim" ürün fiyatını düşürür; raporlarda ayrı indirim satırı yoktur ve panel tarihçe
 * tutmaz. Dönemler burada saklanır (veri klasöründe menu-indirimleri.json); analiz (analiz/hesap.py) bu dönemlerdeki
 * satışları liste fiyatına çevirip farkı kampanya maliyeti sayar.
 */

export const MENU_INDIRIM_DOSYASI = "menu-indirimleri.json";
export const PLATFORM_TY = "Trendyol Go";

export interface MenuIndirimi {
  platform: string;
  magaza_no: string;
  magaza: string;
  /** Yüzde, 0–100 arası (uçlar hariç). */
  oran: number;
  /** Yerel saat, "YYYY-AA-GGTSS:DD". */
  bas: string;
  /** Bitiş (hariç); sürüyorsa null. */
  bit: string | null;
  not?: string;
}

const ZAMAN = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/;
const AZAMI_KAYIT = 500;

export function dosyaYolu(dataDir: string): string {
  return path.join(dataDir, MENU_INDIRIM_DOSYASI);
}

/** Gelen listeyi doğrular ve sıralı, temiz bir kopya döner; hatada DosyaHatasi (400) atar. */
export function dogrula(girdi: unknown): MenuIndirimi[] {
  const hata = (m: string) => new DosyaHatasi(m, 400);
  if (!Array.isArray(girdi)) throw hata("indirimler bir liste olmalı.");
  if (girdi.length > AZAMI_KAYIT) throw hata("Çok fazla kayıt.");
  const liste = girdi.map((k, i): MenuIndirimi => {
    const s = `${i + 1}. kayıt`;
    if (!k || typeof k !== "object") throw hata(`${s} geçersiz.`);
    const o = k as Record<string, unknown>;
    const metin = (v: unknown, azami: number) => (typeof v === "string" ? v.trim().slice(0, azami) : "");
    const magaza_no = metin(o.magaza_no, 20);
    if (!/^\d+$/.test(magaza_no)) throw hata(`${s}: mağaza numarası rakamlardan oluşmalı.`);
    const oran = Number(o.oran);
    if (!Number.isFinite(oran) || oran <= 0 || oran >= 100) throw hata(`${s}: oran 0 ile 100 arasında olmalı.`);
    const bas = metin(o.bas, 16);
    if (!ZAMAN.test(bas) || Number.isNaN(Date.parse(bas))) throw hata(`${s}: başlangıç zamanı geçersiz.`);
    const bit = o.bit == null || o.bit === "" ? null : metin(o.bit, 16);
    if (bit !== null && (!ZAMAN.test(bit) || Number.isNaN(Date.parse(bit)))) throw hata(`${s}: bitiş zamanı geçersiz.`);
    if (bit !== null && bit <= bas) throw hata(`${s}: bitiş başlangıçtan sonra olmalı.`);
    const platform = metin(o.platform, 40) || PLATFORM_TY;
    if (platform !== PLATFORM_TY) throw hata(`${s}: yalnız Trendyol Go menü indirimi kaydedilebilir.`);
    return { platform, magaza_no, magaza: metin(o.magaza, 80), oran: Math.round(oran * 100) / 100, bas, bit, not: metin(o.not, 200) };
  });
  liste.sort((a, b) => a.magaza_no.localeCompare(b.magaza_no) || a.bas.localeCompare(b.bas));
  for (let i = 1; i < liste.length; i++) {
    const o = liste[i - 1];
    const k = liste[i];
    if (o.magaza_no === k.magaza_no && (o.bit === null || o.bit > k.bas)) {
      throw hata(`${k.magaza || k.magaza_no} için dönemler çakışıyor (${o.bas} ve ${k.bas}).`);
    }
  }
  return liste;
}

export async function oku(dataDir: string): Promise<MenuIndirimi[]> {
  try {
    const metin = (await readFile(dosyaYolu(dataDir), "utf8")).replace(/^﻿/, ""); // elle düzenlenen dosyada BOM olabilir
    const v = JSON.parse(metin) as { indirimler?: unknown };
    return dogrula(v.indirimler ?? []);
  } catch (e) {
    if ((e as NodeJS.ErrnoException).code === "ENOENT") return [];
    throw e;
  }
}

export async function yaz(dataDir: string, girdi: unknown): Promise<MenuIndirimi[]> {
  const liste = dogrula(girdi);
  await mkdir(dataDir, { recursive: true });
  const hedef = dosyaYolu(dataDir);
  const gecici = `${hedef}.${process.pid}.tmp`;
  await writeFile(gecici, JSON.stringify({ indirimler: liste }, null, 1), "utf8");
  await rename(gecici, hedef);
  return liste;
}
