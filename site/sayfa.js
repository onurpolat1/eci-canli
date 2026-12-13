// Kaynak: sentiment-eci @ 769539c6152e9a4839e9360ab9fd34061060aaae
// Canlı başlık endeksi sayfası. Veri yalnız canli.json'dan gelir ve DOM'a metin olarak yazılır.
// Adlandırma (testle denetlenir): d kök nesne, y yontem, h haber, g seri günü, t resmi ay, k kapsam, o resmi endeks.
"use strict";
(() => {
  const ARALIK_MS = 60000;
  const GECIKME_MS = 30 * 60 * 1000;
  const ILK_SATIR = 60;
  const AYLAR = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"];
  const AY_UZUN = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"];
  const azHareket = matchMedia("(prefers-reduced-motion: reduce)");
  const $ = (id) => document.getElementById(id);

  let veri = null;         // son okunan canli.json
  let gosterilen = null;   // ekrandaki bugün değeri (geçiş için)
  let sinir = ILK_SATIR;
  let satirlar = new Map(); // haber kimliği -> {iz, li}

  const secili = (ad) => document.querySelector(`input[name="${ad}"]:checked`).value;
  const endeksler = (d) => d.resmi_endeksler || []; // dağıtım sırasında kısa süre eski canli.json okunabilir
  const karsilastirilan = (d) => endeksler(d).find((o) => o.seri === $("karsilastir").value);

  // --- yardımcılar ---
  const sayi = (v, n = 2) => v.toFixed(n).replace(".", ",").replace("-", "−");
  const degisim = (v) => { // ok + işaretli fark; yuvarlanınca sıfırsa yön yok
    const m = sayi(Math.abs(v));
    return m === "0,00" ? "→ 0,00" : `${v > 0 ? "▲ +" : "▼ −"}${m}`;
  };
  const tarih = (iso) => `${+iso.slice(8, 10)} ${AYLAR[+iso.slice(5, 7) - 1]}`;
  const ayAdi = (ay) => `${AY_UZUN[+ay.slice(5, 7) - 1]} ${ay.slice(0, 4)}`;
  function oge(ad, sinif, metin) {
    const e = document.createElement(ad);
    if (sinif) e.className = sinif;
    if (metin !== undefined) e.textContent = metin;
    return e;
  }
  function svg(ad, oznitelik, metin) {
    const e = document.createElementNS("http://www.w3.org/2000/svg", ad);
    for (const [a, v] of Object.entries(oznitelik)) e.setAttribute(a, v);
    if (metin !== undefined) e.textContent = metin;
    return e;
  }

  // --- üst bilgi ---
  function yasDenetle() {
    if (!veri) return;
    const gec = Date.now() - Date.parse(veri.guncelleme) > GECIKME_MS;
    $("gecikme").hidden = !gec;
    $("guncelleme").classList.toggle("gec", gec);
  }

  function bugunYaz(hedef) {
    const alan = $("bugun-deger");
    const bas = gosterilen;
    gosterilen = hedef;
    if (bas === null || bas === hedef || azHareket.matches) {
      alan.textContent = sayi(hedef);
      return;
    }
    const t0 = performance.now();
    const kare = (an) => {
      if (gosterilen !== hedef) return; // daha yeni bir değer geldi
      const oran = Math.min(Math.max((an - t0) / 600, 0), 1);
      alan.textContent = sayi(bas + (hedef - bas) * (1 - (1 - oran) ** 3));
      if (oran < 1) requestAnimationFrame(kare);
    };
    requestAnimationFrame(kare);
    // tarayıcı kareleri kısarsa (arka plan, güç tasarrufu) son değer yine de yazılır
    setTimeout(() => { if (gosterilen === hedef) alan.textContent = sayi(hedef); }, 700);
  }

  function ustYaz(d) {
    const y = d.yontem;
    const k = d.kapsam;
    const dogrulandi = d.dogrulama.dogrulandi === true;
    for (const e of document.querySelectorAll("[data-filigran]")) e.hidden = dogrulandi;
    $("guncelleme-zaman").textContent = `${tarih(d.guncelleme)} ${d.guncelleme.slice(11, 16)} TSİ`;
    $("bekleyen").hidden = !(k.bekleyen_damga > 0);
    $("bekleyen").textContent = ` · ${k.bekleyen_damga} veri dosyası bekleniyor`;
    $("surum").textContent = y.surum;
    bugunYaz(d.bugun.deger);
    $("bugun-n").textContent = `· ${d.bugun.n} haber`;
    $("degisim").textContent = `${degisim(d.bugun.deger - d.dun.deger)} puan`;
    $("dun-deger").textContent = sayi(d.dun.deger);
    $("dun-gecici").hidden = !d.dun.gecici;
    tonYaz(d);
    resmiYaz(d);
  }

  // bugün endekse giren haberlerin ton dağılımı
  function tonYaz(d) {
    const bugun = d.haberler.filter((h) => h.endekse_girdi && h.zaman.startsWith(d.bugun.tarih));
    const pay = [[1, "arti", "olumlu"], [0, "notr", "nötr"], [-1, "eksi", "olumsuz"]]
      .map(([ton, sinif, ad]) => ({ sinif, ad, adet: bugun.filter((h) => h.etiket === ton).length }));
    const cubuk = $("ton-cubugu");
    cubuk.hidden = bugun.length === 0;
    if (!cubuk.firstChild) cubuk.append(...pay.map((p) => oge("span", `r-${p.sinif}`)));
    pay.forEach((p, i) => { cubuk.children[i].style.flexGrow = p.adet; cubuk.children[i].hidden = p.adet === 0; });
    $("ton-payi").replaceChildren(...(bugun.length === 0 ? [oge("li", "", "Bugün henüz haber yok.")] : pay.map((p) => {
      const li = oge("li");
      li.append(oge("span", `nokta r-${p.sinif}`), oge("strong", "", `%${Math.round((100 * p.adet) / bugun.length)}`), p.ad);
      return li;
    })));
  }

  // --- resmi endeksler ---
  function resmiYaz(d) {
    const liste = endeksler(d);
    const secim = $("karsilastir");
    const onceki = secim.value;
    const yok = oge("option", "", "Yok");
    yok.value = "";
    secim.replaceChildren(yok, ...liste.map((o) => {
      const s = oge("option", "", `${o.ad} (${o.kurum})`);
      s.value = o.seri;
      return s;
    }));
    secim.value = liste.some((o) => o.seri === onceki) ? onceki : "";
    $("karsilastir-kap").hidden = $("resmi-bolum").hidden = liste.length === 0;
    $("resmi-kartlar").replaceChildren(...liste.map(resmiKart));
  }

  function resmiKart(o) {
    const li = oge("li", "kart");
    const deger = oge("p", "orta");
    const alt = oge("p", "ikincil");
    const n = o.degerler.length;
    const yaz = (i) => {
      const t = o.degerler[i];
      deger.textContent = sayi(t.deger);
      alt.textContent = ayAdi(t.ay) + (i > 0 ? ` · ${degisim(t.deger - o.degerler[i - 1].deger)}` : "");
    };
    yaz(n - 1);
    const ad = oge("p", "ad", o.ad);
    ad.append(" ", oge("span", "ikincil", o.kurum));
    li.append(ad, deger, alt);
    if (n < 2) return li;
    const G = 240, Y = 56, pay = 6;
    const v = o.degerler.map((t) => t.deger);
    const enAz = Math.min(...v, 100), enCok = Math.max(...v, 100);
    const X = (i) => pay + (i * (G - 2 * pay)) / (n - 1);
    const Yy = (x) => pay + ((enCok - x) * (Y - 2 * pay)) / (enCok - enAz || 1);
    const r = svg("svg", { viewBox: `0 0 ${G} ${Y}`, role: "img",
      "aria-label": `${o.ad}, son ${n} ay: ${o.degerler.map((t) => `${ayAdi(t.ay)} ${sayi(t.deger)}`).join(", ")}` });
    const nokta = svg("circle", { class: "g-son", cx: X(n - 1), cy: Yy(v[n - 1]), r: 4.5 });
    r.append(svg("line", { class: "g-sinir", x1: 0, x2: G, y1: Yy(100), y2: Yy(100) }),
      svg("path", { class: "g-endeks", d: v.map((x, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${Yy(x).toFixed(1)}`).join("") }), nokta);
    const sec = (i) => { yaz(i); nokta.setAttribute("cx", X(i)); nokta.setAttribute("cy", Yy(v[i])); };
    const gez = (olay) => {
      const k2 = r.getBoundingClientRect();
      const x = ((olay.clientX - k2.left) / k2.width) * G;
      sec(Math.min(Math.max(Math.round(((x - pay) * (n - 1)) / (G - 2 * pay)), 0), n - 1));
    };
    r.addEventListener("pointermove", gez);
    r.addEventListener("pointerdown", gez);
    r.addEventListener("pointerleave", () => sec(n - 1));
    li.append(r);
    return li;
  }

  // --- grafik ---
  function eksen(alt, ust) {
    const ham = (ust - alt) / 4;
    const on = 10 ** Math.floor(Math.log10(ham));
    const adim = [1, 2, 5, 10].map((c) => c * on).find((a) => a >= ham);
    const bas = Math.floor(alt / adim) * adim;
    const cizgiler = [];
    for (let v = bas; ; v += adim) {
      cizgiler.push(v);
      if (v >= ust) return { cizgiler, ondalik: Math.max(0, -Math.floor(Math.log10(adim) + 1e-9)) };
    }
  }

  function grafikYaz(d) {
    const kap = $("grafik");
    const G = kap.clientWidth, Y = 280, sol = 40, sag = 14, ust = 12, alt = 28;
    if (G < 80) return;
    const seri = d.seri.slice(-secili("donem"));
    const o = karsilastirilan(d);
    const aylik = new Map(o ? o.degerler.map((t) => [t.ay, t.deger]) : []);
    const resmi = seri.map((g) => aylik.get(g.tarih.slice(0, 7)));
    $("gosterge-resmi").hidden = $("olcu-notu").hidden = !o;
    if (o) $("gosterge-resmi-ad").textContent = `${o.ad} (${o.kurum}, aylık)`;
    const degerler = [...seri.map((g) => g.deger), ...resmi.filter((v) => v !== undefined)];
    let enAz = Math.min(...degerler), enCok = Math.max(...degerler);
    if (enCok - enAz < 1) { enAz -= 0.5; enCok += 0.5; }
    const { cizgiler, ondalik } = eksen(enAz, enCok);
    const y0 = cizgiler[0], y1 = cizgiler[cizgiler.length - 1];
    const X = (i) => sol + (i * (G - sol - sag)) / (seri.length - 1);
    const Yy = (v) => ust + ((y1 - v) * (Y - ust - alt)) / (y1 - y0);
    const son = seri[seri.length - 1];
    const r = svg("svg", {
      viewBox: `0 0 ${G} ${Y}`, role: "img",
      "aria-label": `Canlı başlık endeksi, ${tarih(seri[0].tarih)} – ${tarih(son.tarih)}: en düşük ` +
        `${sayi(Math.min(...seri.map((g) => g.deger)))}, en yüksek ${sayi(Math.max(...seri.map((g) => g.deger)))}, ` +
        `bugün ${sayi(son.deger)} (geçici). Günlük değerler aşağıdaki tabloda.`,
    });
    const gecis = svg("linearGradient", { id: "dolgu", x1: 0, x2: 0, y1: 0, y2: 1 });
    gecis.append(svg("stop", { class: "g-dolgu-ust", offset: 0 }), svg("stop", { class: "g-dolgu-alt", offset: 1 }));
    r.append(gecis);
    for (const v of cizgiler) {
      r.append(svg("line", { class: v === 100 ? "g-yuz" : "g-izgara", x1: sol, x2: G - sag, y1: Yy(v), y2: Yy(v) }),
        svg("text", { x: sol - 8, y: Yy(v) + 4, "text-anchor": "end" }, sayi(v, ondalik)));
    }
    // 90 günde ay başları, 30 günde haftada bir gün; kenara sığmayan etiket yazılmaz
    const kisa = seri.length <= 31;
    seri.forEach((g, i) => {
      if (kisa) {
        if (i % 7 === 1 && X(i) < G - sag - 34) r.append(svg("text", { x: X(i), y: Y - 8, "text-anchor": "middle" }, tarih(g.tarih)));
        return;
      }
      if (g.tarih.endsWith("-01") && X(i) < G - sag - 34) {
        r.append(svg("text", { x: X(i), y: Y - 8 }, `${AYLAR[+g.tarih.slice(5, 7) - 1]} ${g.tarih.slice(2, 4)}`));
      }
    });
    // resmi endeks: ay boyunca sabit basamak; verisi olmayan ayda çizgi kesilir
    let yol = "";
    resmi.forEach((v, i) => {
      if (v === undefined) return;
      const x = X(i).toFixed(1), yy = Yy(v).toFixed(1);
      yol += resmi[i - 1] === undefined ? `M${x} ${yy}` : `H${x}V${yy}`;
    });
    if (yol) r.append(svg("path", { class: "g-resmi", d: yol }));
    const cizgi = seri.map((g, i) => `${i ? "L" : "M"}${X(i).toFixed(1)} ${Yy(g.deger).toFixed(1)}`).join("");
    r.append(svg("path", { class: "g-dolgu", d: `${cizgi}V${Y - alt}H${sol}Z` }), svg("path", { class: "g-endeks", d: cizgi }));
    seri.forEach((g, i) => {
      if (g.gecici) r.append(svg("circle", { class: "g-bos", cx: X(i), cy: Yy(g.deger), r: 4 }));
    });

    const imlec = svg("line", { class: "g-imlec", y1: ust, y2: Y - alt, visibility: "hidden" });
    r.append(imlec);
    const ipucu = $("ipucu");
    const gizle = () => { ipucu.hidden = true; imlec.setAttribute("visibility", "hidden"); };
    const goster = (olay) => {
      const x = olay.clientX - r.getBoundingClientRect().left;
      const i = Math.min(Math.max(Math.round(((x - sol) * (seri.length - 1)) / (G - sol - sag)), 0), seri.length - 1);
      const g = seri[i];
      imlec.setAttribute("x1", X(i));
      imlec.setAttribute("x2", X(i));
      imlec.setAttribute("visibility", "visible");
      const deger = oge("div");
      deger.append(oge("strong", "", sayi(g.deger)), g.gecici ? " endeks (geçici)" : " endeks");
      const satir = [oge("div", "", `${tarih(g.tarih)} ${g.tarih.slice(0, 4)} · ${g.n} haber`), deger];
      if (resmi[i] !== undefined) {
        const e = oge("div");
        e.append(oge("strong", "", sayi(resmi[i])), ` ${o.ad} (ay)`);
        satir.push(e);
      }
      ipucu.replaceChildren(...satir);
      ipucu.hidden = false;
      const gen = ipucu.offsetWidth;
      ipucu.style.left = `${Math.max(0, X(i) + 12 + gen > G ? X(i) - 12 - gen : X(i) + 12)}px`;
    };
    r.addEventListener("pointermove", goster);
    r.addEventListener("pointerdown", goster);
    r.addEventListener("pointerleave", gizle);
    gizle();
    const eski = kap.querySelector("svg");
    if (eski) eski.replaceWith(r); else kap.prepend(r);
  }

  function tabloYaz(d) {
    const o = karsilastirilan(d);
    const resmi = new Map(o ? o.degerler.map((t) => [t.ay, t.deger]) : []);
    $("tablo-resmi").hidden = !o;
    $("tablo-resmi").textContent = o ? `${o.ad} (ay)` : "";
    $("tablo").replaceChildren(...d.seri.map((g) => {
      const v = resmi.get(g.tarih.slice(0, 7));
      const tr = oge("tr");
      tr.append(oge("td", "", `${tarih(g.tarih)} ${g.tarih.slice(0, 4)}`), oge("td", "", sayi(g.deger) + (g.gecici ? " (geçici)" : "")),
        oge("td", "", String(g.n)));
      if (o) tr.append(oge("td", "", v === undefined ? "–" : sayi(v)));
      return tr;
    }).reverse());
  }

  // --- haberler ---
  const TON = new Map([[1, ["arti", "olumlu"]], [-1, ["eksi", "olumsuz"]], [0, ["notr", "nötr"]]]);

  function satirYap(h) {
    const li = oge("li", h.endekse_girdi ? "" : "soluk");
    const kaynak = oge("span", "kaynak");
    const ad = h.yayinci || "kaynak bilinmiyor";
    if (h.baslik) kaynak.append(`${h.baslik} `, oge("span", "ek", ad));
    else kaynak.append(ad);
    if (h.url && /^https?:\/\//i.test(h.url)) {
      const a = oge("a", "", "habere git");
      a.href = h.url;
      a.rel = "noopener noreferrer";
      a.target = "_blank";
      a.setAttribute("aria-label", `${ad}: habere git (yeni sekme)`);
      kaynak.append(" · ", a);
    }
    const ek = [h.neden, h.olay_iklim ? "olay/iklim" : null].filter(Boolean).join(" · ");
    if (ek) kaynak.append(oge("span", "ek", ek));
    const [renk, anlam] = TON.get(h.etiket) || [null, "–"];
    const ton = oge("span", "ton");
    if (renk) ton.append(oge("span", `nokta r-${renk}`));
    ton.append(anlam);
    li.append(oge("span", "saat", `${tarih(h.zaman)} ${h.zaman.slice(11, 16)}`), kaynak, ton, oge("span", "etki", h.etki_metin));
    return li;
  }

  function haberleriYaz(d, canlandir) {
    const ton = secili("ton"), giren = $("yalniz-giren").checked;
    const hepsi = d.haberler.filter((h) => (!giren || h.endekse_girdi) && (ton === "hepsi" || String(h.etiket) === ton));
    const yeni = new Map();
    for (const h of hepsi.slice(0, sinir)) {
      const iz = JSON.stringify(h);
      const eski = satirlar.get(h.id);
      if (eski && eski.iz === iz) {
        eski.li.classList.remove("yeni");
        yeni.set(h.id, eski);
        continue;
      }
      const li = satirYap(h);
      if (canlandir && !eski) li.classList.add("yeni");
      yeni.set(h.id, { iz, li });
    }
    // değişmeyen satır yerinde kalır (odak ve kaydırma korunur)
    for (const [id, s] of satirlar) if (yeni.get(id) !== s) s.li.remove();
    let yer = $("haberler").firstElementChild;
    for (const s of yeni.values()) {
      if (s.li === yer) yer = yer.nextElementSibling;
      else $("haberler").insertBefore(s.li, yer);
    }
    satirlar = yeni;
    $("haber-yok").hidden = hepsi.length > 0;
    $("haber-yok").textContent = "Gösterilecek haber yok.";
    $("haber-sayisi").textContent = `${Math.min(sinir, hepsi.length)} / ${hepsi.length} haber`;
    $("daha-fazla").hidden = hepsi.length <= sinir;
  }

  // --- döngü ---
  async function oku() {
    try {
      const yanit = await fetch("canli.json?t=" + Date.now(), { cache: "no-store" });
      if (!yanit.ok) throw new Error(`HTTP ${yanit.status}`);
      const d = await yanit.json();
      if (!veri || veri.guncelleme !== d.guncelleme) {
        const ilk = veri === null;
        ustYaz(d);
        grafikYaz(d);
        tabloYaz(d);
        haberleriYaz(d, !ilk);
        veri = d; // yalnız tamamı yazılabildiyse
      }
    } catch (hata) {
      console.warn("canli.json okunamadı:", hata); // eski görünüm kalır; gecikme uyarısı aşağıda
      if (!veri) $("guncelleme-zaman").textContent = "veri okunamadı, yeniden denenecek";
    }
    yasDenetle();
  }

  const dinle = (secici, is) => {
    for (const e of document.querySelectorAll(secici)) e.addEventListener("change", () => { if (veri) is(); });
  };
  dinle('#yalniz-giren, input[name="ton"]', () => { sinir = ILK_SATIR; haberleriYaz(veri, false); });
  dinle('#karsilastir, input[name="donem"]', () => { grafikYaz(veri); tabloYaz(veri); });
  $("daha-fazla").addEventListener("click", () => { sinir += ILK_SATIR; haberleriYaz(veri, false); });
  let genislik = 0;
  new ResizeObserver(() => {
    const g = $("grafik").clientWidth;
    if (veri && g !== genislik) grafikYaz(veri);
    genislik = g;
  }).observe($("grafik"));
  oku();
  setInterval(oku, ARALIK_MS);
})();
