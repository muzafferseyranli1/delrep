import assert from "node:assert/strict";
import { mkdtemp, readFile, rm } from "node:fs/promises";
import type { AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import path from "node:path";
import { test } from "node:test";
import { createApp } from "../src/app";
import { writeFile } from "node:fs/promises";
import { dogrula, dosyaYolu, oku } from "../src/menu-indirim";

const SIFRE = "guclu-sifre-123";
const giris = `Basic ${Buffer.from(`admin:${SIFRE}`).toString("base64")}`;
const kayit = (o: Record<string, unknown> = {}) => ({ magaza_no: "3046", magaza: "Yerinde Pide", oran: 15, bas: "2026-12-05T00:00", bit: null, ...o });

test("doğrulama: geçerli kayıt sıralanır, hatalılar reddedilir", () => {
  const l = dogrula([kayit({ bas: "2026-12-10T00:00" }), kayit({ bas: "2026-11-01T00:00", bit: "2026-11-05T12:00" })]);
  assert.deepEqual(l.map((k) => k.bas), ["2026-11-01T00:00", "2026-12-10T00:00"]);
  assert.equal(l[0].platform, "Trendyol Go");
  assert.throws(() => dogrula([kayit({ oran: 0 })]), /oran/);
  assert.throws(() => dogrula([kayit({ oran: 100 })]), /oran/);
  assert.throws(() => dogrula([kayit({ magaza_no: "../x" })]), /mağaza/);
  assert.throws(() => dogrula([kayit({ bas: "5.12.2026" })]), /başlangıç/);
  assert.throws(() => dogrula([kayit({ bit: "2026-12-04T00:00" })]), /bitiş/);
  assert.throws(() => dogrula([kayit({ platform: "Yemeksepeti" })]), /Trendyol/);
  assert.throws(() => dogrula("x"), /liste/);
  // süren dönem varken aynı mağazaya ikinci dönem çakışır; farklı mağaza çakışmaz
  assert.throws(() => dogrula([kayit(), kayit({ bas: "2026-12-06T00:00" })]), /çakışıyor/);
  assert.equal(dogrula([kayit(), kayit({ magaza_no: "479288", magaza: "Yerinde Tandır" })]).length, 2);
});

test("okuma: BOM'lu dosya da okunur, dosya yoksa boş liste", async () => {
  const dir = await mkdtemp(path.join(tmpdir(), "delrep-bom-"));
  try {
    assert.deepEqual(await oku(dir), []);
    await writeFile(dosyaYolu(dir), "﻿" + JSON.stringify({ indirimler: [kayit()] }), "utf8");
    assert.equal((await oku(dir))[0].oran, 15);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test("uçlar: şifre ve özel başlık ister, kaydeder ve okur", async () => {
  const dir = await mkdtemp(path.join(tmpdir(), "delrep-mi-"));
  const server = createApp({ dataDir: dir, viewPassword: SIFRE }).listen(0);
  await new Promise((r) => server.once("listening", r));
  const base = `http://127.0.0.1:${(server.address() as AddressInfo).port}/api/menu-indirimleri`;
  const H = { Authorization: giris, "X-Requested-With": "delrep", "Content-Type": "application/json" };
  try {
    assert.equal((await fetch(base)).status, 401);
    assert.deepEqual(await (await fetch(base, { headers: { Authorization: giris } })).json(), { indirimler: [] });
    const govde = JSON.stringify({ indirimler: [kayit()] });
    assert.equal((await fetch(base, { method: "PUT", headers: { Authorization: giris, "Content-Type": "application/json" }, body: govde })).status, 400);
    const ok = await fetch(base, { method: "PUT", headers: H, body: govde });
    assert.equal(ok.status, 200);
    const dosya = JSON.parse(await readFile(dosyaYolu(dir), "utf8"));
    assert.equal(dosya.indirimler[0].oran, 15);
    const hatali = await fetch(base, { method: "PUT", headers: H, body: JSON.stringify({ indirimler: [kayit({ oran: -1 })] }) });
    assert.equal(hatali.status, 400);
    assert.match((await hatali.json()).error, /oran/);
    const okunan = await (await fetch(base, { headers: { Authorization: giris } })).json();
    assert.equal(okunan.indirimler.length, 1); // hatalı istek kayıtları bozmadı
  } finally {
    server.close();
    await rm(dir, { recursive: true, force: true });
  }
});
