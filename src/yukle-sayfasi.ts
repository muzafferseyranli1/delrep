/** Fatura yükleme sayfası (/yukle). Dış kaynak yok; yalnız kendi sunucusuna istek atabilir. */
export const YUKLE_CSP =
  "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'";

export const YUKLE_HTML = `<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Fatura yükle</title>
<style>
:root{--bg:#f6f7f9;--kart:#fff;--yazi:#1c2026;--soluk:#68707c;--cizgi:#dde1e7;--vurgu:#2f5fd0;--vurgu-y:#fff;--iyi:#1c7a43;--kotu:#b3261e;--uyari:#8a5a00}
@media (prefers-color-scheme:dark){:root{--bg:#14171b;--kart:#1d2228;--yazi:#e8ebef;--soluk:#97a0ac;--cizgi:#303741;--vurgu:#6d96f0;--vurgu-y:#101419;--iyi:#58c486;--kotu:#f08c85;--uyari:#e0b050}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--yazi);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:860px;margin:0 auto;padding:20px 16px 48px}
h1{font-size:22px;margin:0 0 4px}p.alt{color:var(--soluk);margin:0 0 18px}
a{color:var(--vurgu)}
.kart{background:var(--kart);border:1px solid var(--cizgi);border-radius:10px;padding:16px;margin-bottom:16px}
#birak{border:2px dashed var(--cizgi);border-radius:10px;padding:28px 16px;text-align:center;cursor:pointer}
#birak.uzerinde{border-color:var(--vurgu)}
button{font:inherit;border:1px solid var(--cizgi);background:var(--kart);color:var(--yazi);border-radius:8px;padding:8px 14px;cursor:pointer}
button.ana{background:var(--vurgu);color:var(--vurgu-y);border-color:var(--vurgu)}
button:disabled{opacity:.5;cursor:default}
ul#durum{list-style:none;padding:0;margin:12px 0 0}ul#durum li{padding:3px 0;font-size:14px;overflow-wrap:anywhere}
.iyi{color:var(--iyi)}.kotu{color:var(--kotu)}.uyari{color:var(--uyari)}
table{width:100%;border-collapse:collapse;font-size:14px}th,td{text-align:left;padding:7px 6px;border-bottom:1px solid var(--cizgi);overflow-wrap:anywhere}
th{color:var(--soluk);font-weight:600}td.sag,th.sag{text-align:right;white-space:nowrap}
.rozet{font-size:12px;border:1px solid var(--cizgi);border-radius:999px;padding:1px 8px;color:var(--soluk);white-space:nowrap}
.satir{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.bosluk{flex:1}
.gecerli{border-left:4px solid var(--iyi);background:var(--bg);border-radius:6px;padding:8px 12px;margin:6px 0;font-size:15px}
.gecerli.bekliyor{border-left-color:var(--uyari)}
</style></head><body><main>
<h1>Rapor dosyalarını yükle</h1>
<p class="alt">Trendyol Go ve Yemeksepeti panellerinden indirdiğiniz dosyaları yükleyin (.xlsx, .csv ya da bunları içeren .zip). Dosya adının önemi yok: hangi rapor olduğu içeriğinden anlaşılır. Aynı dosyayı ya da tarihleri çakışan dosyaları yüklemek sorun değil; aynı kayıt için en son yüklenen kullanılır. Yüklemeden sonra rapor yeniden hesaplanır. <a href="/">Raporu aç</a></p>

<details class="kart"><summary><strong>Her hafta hangi dosyalar?</strong></summary>
<p><b>Trendyol Go</b> (her mağaza için): komisyon fatura detayı (yeni kesilen haftalık fatura), kapıda ödeme komisyon detayları (yeni kesilenler), fatura listesi, reklam raporu, değerlendirmeler.</p>
<p><b>Yemeksepeti</b>: sipariş listesi, fatura özeti (her mağaza için), günlük performans, değerlendirmeler; isteğe bağlı ürün satışları.</p>
<p class="alt" style="margin:0">Trendyol haftalık faturası haftanın bitiminden sonraki gün kesilir; o fatura gelmeden son hafta rapora girmez.</p>
</details>

<div class="kart">
  <div id="birak" tabindex="0" role="button">Dosyaları buraya bırakın ya da seçmek için tıklayın<br><small style="color:var(--soluk)">.xlsx, .csv ve .zip, birden çok dosya seçilebilir</small></div>
  <input id="sec" type="file" multiple accept=".xlsx,.csv,.zip" hidden>
  <ul id="durum" aria-live="polite"></ul>
</div>

<div class="kart">
  <strong>Trendyol menü indirimi</strong>
  <div id="mi_gecerli" aria-live="polite" style="margin:8px 0 4px"></div>
  <p class="alt" style="margin:4px 0 10px">Trendyol'da Ürün › Kategoriler sayfasının üstünden tüm menüye uygulanan indirim, Trendyol raporlarına ayrı satır olarak geçmez: %15 indirimle 85 TL'ye satılan 100 TL'lik ürün raporda 85 TL'lik satış görünür ve panel indirimin tarihçesini tutmaz. İndirimi açtığınızda ya da kapattığınızda burada kaydedin; rapor bu dönemlerdeki Trendyol satışlarını liste fiyatıyla hesaplar, aradaki farkı kampanya maliyeti sayar.</p>
  <table><thead><tr><th>Mağaza</th><th class="sag">Oran</th><th>Başlangıç</th><th>Bitiş</th><th></th></tr></thead><tbody id="mi_liste"></tbody></table>
  <p id="mi_bos" class="alt" hidden style="margin-top:10px">Kayıtlı menü indirimi yok.</p>
  <div class="satir" style="margin-top:12px">
    <label>Mağaza <select id="mi_magaza"><option value="3046">Yerinde Pide (3046)</option><option value="479288">Yerinde Tandır (479288)</option></select></label>
    <label>Oran % <input id="mi_oran" type="number" min="1" max="99" step="0.5" value="15" style="width:70px"></label>
    <label>Başlangıç <input id="mi_bas" type="datetime-local"></label>
    <button id="mi_ekle" class="ana">İndirimi başlat</button>
  </div>
  <p id="mi_durum" class="alt" style="margin:8px 0 0"></p>
</div>

<div class="kart">
  <div class="satir"><strong>Saklanan dosyalar</strong><span id="ozet" class="rozet"></span><span class="bosluk"></span>
    <button id="analizBtn" class="ana">Raporu yeniden hesapla</button></div>
  <p id="analizDurum" class="alt" style="margin:8px 0 0"></p>
  <table style="margin-top:10px"><thead><tr><th>Dosya</th><th class="sag">Boyut</th><th>Tarih</th><th></th></tr></thead><tbody id="liste"></tbody></table>
  <p id="bos" class="alt" hidden style="margin-top:12px">Henüz dosya yüklenmedi.</p>
</div>

<script>
(function(){
  var H={"X-Requested-With":"delrep"};
  var $=function(i){return document.getElementById(i)};
  var meşgul=false;
  function not(metin,sinif){var li=document.createElement("li");li.textContent=metin;if(sinif)li.className=sinif;$("durum").appendChild(li);return li}
  function boyut(b){return b>1048576?(b/1048576).toFixed(1)+" MB":Math.max(1,Math.round(b/1024))+" KB"}
  function tarih(s){return new Date(s).toLocaleString("tr-TR")}
  async function json(r){try{return await r.json()}catch(e){return {}}}

  async function listele(){
    var r=await fetch("/api/dosyalar",{headers:H});
    var v=await json(r);var d=v.dosyalar||[];
    var g=$("liste");g.textContent="";
    d.forEach(function(f){
      var tr=document.createElement("tr");
      var a=document.createElement("td");a.textContent=f.ad;
      var z=document.createElement("span");z.className="rozet";z.style.marginLeft="8px";
      if(!f.durum){z.textContent="henüz analiz edilmedi"}
      else if(f.durum==="okundu"){z.textContent=f.tur||"okundu";z.classList.add("iyi")}
      else{z.textContent=(f.tur?f.tur+": ":"")+f.durum;if(/tanınmadı|okunamadı/.test(f.durum))z.classList.add("kotu")}
      a.appendChild(document.createElement("br"));a.appendChild(z);z.style.marginLeft="0"
      var b=document.createElement("td");b.className="sag";b.textContent=boyut(f.bayt);
      var t=document.createElement("td");t.textContent=tarih(f.tarih);
      var s=document.createElement("td");s.className="sag";
      var btn=document.createElement("button");btn.textContent="Sil";
      btn.onclick=async function(){
        if(!confirm(f.ad+" silinsin mi?"))return;
        var rr=await fetch("/api/dosyalar/"+encodeURIComponent(f.ad),{method:"DELETE",headers:H});
        if(!rr.ok){alert("Silinemedi.");return}
        await listele();
      };
      s.appendChild(btn);tr.append(a,b,t,s);g.appendChild(tr);
    });
    var okunan=d.filter(function(f){return f.durum==="okundu"}).length;
    $("ozet").textContent=d.length+" dosya, "+okunan+" tanesi analizde kullanıldı";
    $("bos").hidden=d.length>0;
  }

  async function analiz(){
    $("analizDurum").textContent="Rapor hesaplanıyor...";
    $("analizDurum").className="alt";
    try{
      var r=await fetch("/api/analiz",{method:"POST",headers:H});
      var v=await json(r);
      $("analizDurum").textContent=(v.ok?"Rapor güncellendi: ":"Rapor üretilemedi: ")+(v.mesaj||v.error||"");
      $("analizDurum").className="alt "+(v.ok?"iyi":"kotu");
    }catch(e){$("analizDurum").textContent="Rapor isteği başarısız.";$("analizDurum").className="alt kotu"}
  }

  async function yukle(dosyalar){
    if(meşgul||!dosyalar.length)return;
    meşgul=true;$("analizBtn").disabled=true;$("durum").textContent="";
    var basarili=0;
    for(var i=0;i<dosyalar.length;i++){
      var f=dosyalar[i];var li=not(f.name+" yükleniyor...");
      try{
        var r=await fetch("/api/dosyalar/"+encodeURIComponent(f.name),{method:"PUT",headers:Object.assign({"Content-Type":"application/octet-stream"},H),body:f});
        var v=await json(r);
        if(r.ok){
          var n=(v.kaydedilen||[]).length,zv=(v.zatenVar||[]).length;if(n)basarili++;
          var parca=[];if(n)parca.push(n+" dosya kaydedildi");if(zv)parca.push(zv+" dosya zaten yüklüydü");if(v.atlanan)parca.push(v.atlanan+" dosya .xlsx/.csv olmadığı için atlandı");
          li.textContent=f.name+": "+parca.join(", ");li.className=v.atlanan?"uyari":"iyi"}
        else{li.textContent=f.name+": "+(v.error||"yüklenemedi");li.className="kotu"}
      }catch(e){li.textContent=f.name+": bağlantı hatası";li.className="kotu"}
    }
    await listele();
    if(basarili)await analiz();
    meşgul=false;$("analizBtn").disabled=false;
  }

  var birak=$("birak"),sec=$("sec");
  birak.onclick=function(){sec.click()};
  birak.onkeydown=function(e){if(e.key==="Enter"||e.key===" "){e.preventDefault();sec.click()}};
  sec.onchange=function(){yukle(Array.from(sec.files));sec.value=""};
  ["dragenter","dragover"].forEach(function(o){birak.addEventListener(o,function(e){e.preventDefault();birak.classList.add("uzerinde")})});
  ["dragleave","drop"].forEach(function(o){birak.addEventListener(o,function(e){e.preventDefault();birak.classList.remove("uzerinde")})});
  birak.addEventListener("drop",function(e){yukle(Array.from(e.dataTransfer.files))});
  $("analizBtn").onclick=async function(){if(meşgul)return;meşgul=true;$("analizBtn").disabled=true;await analiz();meşgul=false;$("analizBtn").disabled=false};

  // --- Trendyol menü indirimi
  var miKayit=[];
  function simdi(){var d=new Date();d.setMinutes(d.getMinutes()-d.getTimezoneOffset());return d.toISOString().slice(0,16)}
  function zamanYaz(s){return s?s.replace(/^(\\d{4})-(\\d{2})-(\\d{2})T/,"$3.$2.$1 "):"sürüyor"}
  function miAd(no){var o=$("mi_magaza").querySelector('option[value="'+no+'"]');return o?o.textContent.replace(/ \\(\\d+\\)$/,""):no}
  function miDurum(m,s){$("mi_durum").textContent=m;$("mi_durum").className="alt "+(s||"")}
  async function miListele(){
    var v=await json(await fetch("/api/menu-indirimleri",{headers:H}));miKayit=v.indirimler||[];
    var g=$("mi_liste");g.textContent="";
    miKayit.slice().reverse().forEach(function(k){
      var tr=document.createElement("tr");
      var hucre=function(t,sag){var td=document.createElement("td");td.textContent=t;if(sag)td.className="sag";tr.appendChild(td);return td};
      hucre(k.magaza||miAd(k.magaza_no));hucre("%"+k.oran,true);hucre(zamanYaz(k.bas));hucre(zamanYaz(k.bit));
      var s=hucre("",true);
      if(!k.bit){var b=document.createElement("button");b.textContent="Bitir";b.onclick=function(){
        var z=prompt("İndirimin bittiği zaman (YYYY-AA-GGTSS:DD):",simdi());if(!z)return;
        miKaydet(miKayit.map(function(x){return x===k?Object.assign({},x,{bit:z.trim()}):x}),"İndirim bitirildi.")};s.appendChild(b)}
      var sil=document.createElement("button");sil.textContent="Sil";sil.style.marginLeft="6px";sil.onclick=function(){
        if(!confirm((k.magaza||k.magaza_no)+" %"+k.oran+" kaydı silinsin mi? Rapor bu dönemi indirimsiz hesaplar."))return;
        miKaydet(miKayit.filter(function(x){return x!==k}),"Kayıt silindi.")};s.appendChild(sil);
      g.appendChild(tr);
    });
    $("mi_bos").hidden=miKayit.length>0;
    // şu an geçerli olanlar: başlamış ve bitmemiş kayıtlar (mağaza başına)
    var su=simdi(),gk=$("mi_gecerli");gk.textContent="";
    var gecerli=miKayit.filter(function(k){return k.bas<=su&&(!k.bit||k.bit>su)});
    var bekleyen=miKayit.filter(function(k){return k.bas>su});
    if(!gecerli.length&&!bekleyen.length){var y=document.createElement("div");y.className="rozet";y.textContent="Şu an geçerli menü indirimi yok";gk.appendChild(y)}
    gecerli.concat(bekleyen).forEach(function(k){
      var d=document.createElement("div");d.className="gecerli"+(k.bas>su?" bekliyor":"");
      var b=document.createElement("b");b.textContent=(k.magaza||miAd(k.magaza_no))+": %"+k.oran;
      d.appendChild(b);d.appendChild(document.createTextNode((k.bas>su?" — başlayacak: ":" — geçerli, başlangıç: ")+zamanYaz(k.bas)+(k.bit?" (bitiş: "+zamanYaz(k.bit)+")":"")));
      gk.appendChild(d);
    });
  }
  async function miKaydet(liste,basari){
    if(meşgul)return;meşgul=true;$("mi_ekle").disabled=true;$("analizBtn").disabled=true;
    try{
      var r=await fetch("/api/menu-indirimleri",{method:"PUT",headers:Object.assign({"Content-Type":"application/json"},H),body:JSON.stringify({indirimler:liste})});
      var v=await json(r);
      if(!r.ok){miDurum(v.error||"Kaydedilemedi.","kotu")}
      else{miDurum(basari,"iyi");await miListele();await analiz()}
    }catch(e){miDurum("Bağlantı hatası.","kotu")}
    meşgul=false;$("mi_ekle").disabled=false;$("analizBtn").disabled=false;
  }
  $("mi_bas").value=simdi();
  $("mi_ekle").onclick=function(){
    var no=$("mi_magaza").value,oran=Number($("mi_oran").value),bas=$("mi_bas").value;
    if(!(oran>0&&oran<100)){miDurum("Oran 0 ile 100 arasında olmalı.","kotu");return}
    if(!bas){miDurum("Başlangıç zamanını girin.","kotu");return}
    // aynı mağazada süren indirim varsa yenisinin başladığı anda biter (oran değişikliği)
    var liste=miKayit.map(function(x){return x.magaza_no===no&&!x.bit&&x.bas<bas?Object.assign({},x,{bit:bas}):x});
    liste.push({platform:"Trendyol Go",magaza_no:no,magaza:miAd(no),oran:oran,bas:bas,bit:null});
    miKaydet(liste,miAd(no)+" için %"+oran+" menü indirimi kaydedildi.");
  };
  listele();miListele();
})();
</script></main></body></html>`;
