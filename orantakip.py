import os
import json
import time
import urllib.request
import urllib.parse

TOKEN = os.environ["TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
URL = "https://bulten.nesine.com/api/bulten/getprebultenfull"
DOSYA = "state.json"
KAYIT = "kayit.jsonl"

# Ayarlar (Telegram'dan /esik, /hiz gibi komutlarla da değiştirilebilir)
VARSAYILAN = {"esik": 10.0, "artis": 5.0, "hiz": 5.0, "saat": 24.0, "minoran": 1.30}
SINIR = {"esik": (1, 50), "artis": (1, 50), "hiz": (1, 50), "saat": (0, 240), "minoran": (1.0, 5.0)}
AD = {
    "esik": "Açılışa göre düşüş eşiği (%)",
    "artis": "Tekrar bildirim eşiği (%)",
    "hiz": "Hızlı düşüş eşiği (%)",
    "saat": "Maça en fazla kaç saat kala (0 = sınırsız)",
    "minoran": "Minimum açılış oranı",
}

HIZ_PENCERE = 2 * 3600    # hızlı düşüş: son 2 saat
HIZ_BEKLEME = 2 * 3600    # aynı oran için hızlı uyarı arası bekleme
OZET_SAAT = 1             # maça bu kadar saat kala kapanış özeti
MAX_MESAJ = 15            # bir taramada en fazla mesaj
TURLER = [1]              # 1 = futbol
RAPOR_SAATI = 6           # günlük rapor saati (UTC; Türkiye 09:00)

# (market no, çizgi, seçenek no) -> görünen ad
ISIM = {
    (1, 0.0, 1): "MS1",
    (1, 0.0, 2): "MSX (Beraberlik)",
    (1, 0.0, 3): "MS2",
    (38, 0.0, 1): "KG Var",
    (38, 0.0, 2): "KG Yok",
    (12, 2.5, 1): "2.5 Alt",
    (12, 2.5, 2): "2.5 Üst",
    (13, 3.5, 1): "3.5 Alt",
    (13, 3.5, 2): "3.5 Üst",
}

YARDIM = (
    "Komutlar:\n"
    "/durum - ayarlar ve sayaçlar\n"
    "/rapor - uyarı raporu\n"
    "/esik 7 - açılışa göre düşüş eşiği (%)\n"
    "/artis 5 - tekrar bildirim eşiği (%)\n"
    "/hiz 4 - hızlı düşüş eşiği (%)\n"
    "/saat 12 - maça kaç saat kala bildirim (0 = sınırsız)\n"
    "/minoran 1.30 - açılışı bunun altındaki oranlar yok sayılır\n"
    "Ayarlar bir sonraki taramadan (5-15 dk) itibaren geçerli olur."
)


def telegram(metin):
    veri = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": metin[:4000]}).encode()
    u = "https://api.telegram.org/bot" + TOKEN + "/sendMessage"
    urllib.request.urlopen(u, veri, timeout=20).read()


def komutlar_al(s):
    u = "https://api.telegram.org/bot" + TOKEN + "/getUpdates?timeout=0&offset=" + str(s.get("off", 0))
    veri = json.loads(urllib.request.urlopen(u, timeout=20).read())
    cikti = []
    for g in veri.get("result", []):
        s["off"] = g["update_id"] + 1
        m = g.get("message") or {}
        sohbet = str((m.get("chat") or {}).get("id"))
        if sohbet == str(CHAT_ID) and m.get("text"):
            cikti.append(m["text"].strip())
    return cikti


def yukle():
    try:
        with open(DOSYA) as f:
            return json.load(f)
    except Exception:
        return None


def kaydet(s):
    with open(DOSYA, "w") as f:
        json.dump(s, f)


def kayit_oku():
    cikti = []
    try:
        with open(KAYIT, encoding="utf-8") as f:
            for satir in f:
                satir = satir.strip()
                if satir:
                    try:
                        cikti.append(json.loads(satir))
                    except Exception:
                        pass
    except FileNotFoundError:
        pass
    return cikti


def kayit_yaz(liste):
    with open(KAYIT, "a", encoding="utf-8") as f:
        for r in liste:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def tum_kayitlar(s):
    sonuc_ = {}
    for r in kayit_oku():
        if r.get("id"):
            sonuc_[r["id"]] = r
    for r in s["bitti"]:
        sonuc_[r["id"]] = r
    return list(sonuc_.values())


def bulten():
    istek = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    return json.loads(urllib.request.urlopen(istek, timeout=90).read())


def isim_bul(m, o):
    try:
        cizgi = float(m.get("SOV") or 0)
    except Exception:
        return None
    return ISIM.get((m.get("MTID"), cizgi, o.get("N")))


def sure(sn):
    dk = int(sn // 60)
    if dk >= 1440:
        return str(dk // 1440) + " g " + str((dk % 1440) // 60) + " sa"
    if dk >= 60:
        return str(dk // 60) + " sa " + str(dk % 60) + " dk"
    return str(dk) + " dk"


def sayi(v):
    return str(int(v)) if float(v) == int(v) else str(v)


def oran(x):
    return format(x, ".2f")


def baslik(e, saat):
    mac = str(e.get("HN")) + " - " + str(e.get("AN"))
    return mac + "\n" + str(e.get("D")) + " " + str(e.get("T")) + " (" + sure(saat * 3600) + " kaldı)"


def gonder_grup(ust, e, saat, satirlar):
    telegram(ust + "\n" + baslik(e, saat) + "\n\n" + "\n".join(satirlar))
    time.sleep(1.2)


# ---- oran geçmişi (sadece değişimler saklanır) ----
def gecmis_guncelle(g, simdi, x):
    if not g or g[-1][1] != x:
        g.append([simdi, x])
    sinir = simdi - HIZ_PENCERE
    while len(g) >= 2 and g[1][0] <= sinir:
        g.pop(0)


def deger(g, t):
    v = g[0][1]
    for ts, o in g:
        if ts <= t:
            v = o
        else:
            break
    return v


def hiz_metni(g, ilk_ts, x, simdi):
    def d(sn):
        b = deger(g, simdi - sn)
        if b <= 0:
            return "?"
        return format((x - b) / b * 100, "+.1f") + "%"
    return "açılıştan beri " + sure(simdi - ilk_ts) + " · son 30 dk: " + d(1800) + " · son 2 sa: " + d(7200)


def satir_yap(isim, ilk, x, ilk_ts, g, simdi, tekrar):
    dus = (ilk - x) / ilk * 100
    s1 = isim + ": " + oran(ilk) + " → " + oran(x) + " (" + format(-dus, "+.1f") + "%)"
    if tekrar:
        s1 += " ↓ yeni düşüş"
    return s1 + "\n   ⏱ " + hiz_metni(g, ilk_ts, x, simdi)


# ---- rapor ----
def sonuc(r):
    a = r["uyari_oran"]
    k = r.get("kapanis") or a
    d = (k - a) / a * 100
    if d <= -1:
        return "devam"
    if d >= 1:
        return "geri"
    return "sabit"


def yuzde(n, t):
    return "%" + str(round(n * 100 / t)) if t else "-"


def grup_satir(etiket, liste):
    d = sum(1 for r in liste if sonuc(r) == "devam")
    return "• " + etiket + ": " + yuzde(d, len(liste)) + " devam (" + str(len(liste)) + " kayıt)"


def rapor_metni(kayitlar):
    liste = [r for r in kayitlar if r.get("uyari_oran")]
    if not liste:
        return "📊 Rapor: maçı biten uyarı kaydı henüz yok."
    n = len(liste)
    d = sum(1 for r in liste if sonuc(r) == "devam")
    sb = sum(1 for r in liste if sonuc(r) == "sabit")
    g = sum(1 for r in liste if sonuc(r) == "geri")
    m = [
        "📊 Rapor (" + str(n) + " biten uyarı)",
        "Uyarıdan sonra kapanışa kadar:",
        "• Düşüş devam etti: " + str(d) + " (" + yuzde(d, n) + ")",
        "• Sabit kaldı: " + str(sb) + " (" + yuzde(sb, n) + ")",
        "• Geri yükseldi: " + str(g) + " (" + yuzde(g, n) + ")",
        "",
    ]
    hizli = [r for r in liste if r.get("hizli")]
    yavas = [r for r in liste if not r.get("hizli")]
    if hizli:
        m.append("⚡ Hızlı düşüş olanlar: " + yuzde(sum(1 for r in hizli if sonuc(r) == "devam"), len(hizli)) + " devam (" + str(len(hizli)) + " kayıt)")
    if yavas:
        m.append("Sadece açılış düşüşü: " + yuzde(sum(1 for r in yavas if sonuc(r) == "devam"), len(yavas)) + " devam (" + str(len(yavas)) + " kayıt)")
    isimler = {}
    for r in liste:
        isimler.setdefault(r.get("isim", "?"), []).append(r)
    ek = [grup_satir(a, L) for a, L in sorted(isimler.items(), key=lambda x: -len(x[1])) if len(L) >= 5]
    if ek:
        m.append("")
        m.append("Seçeneğe göre:")
        m.extend(ek)
    kovalar = [("Maça 0-3 sa kala", 0, 3), ("Maça 3-12 sa kala", 3, 12), ("Maça 12 sa+ kala", 12, 9999)]
    zaman = []
    for etiket, a, b in kovalar:
        L = [r for r in liste if a <= r.get("uyari_saat", 0) < b]
        if len(L) >= 5:
            zaman.append(grup_satir(etiket, L))
    if zaman:
        m.append("")
        m.append("Uyarı zamanına göre:")
        m.extend(zaman)
    m.append("")
    m.append("Not: Bu oranın uyarıdan sonra düşmeye devam edip etmediğini gösterir. Maç sonucunu göstermez.")
    return "\n".join(m)


def durum_metni(s, ayar):
    sat = ["⚙️ Ayarlar"]
    for k in ("esik", "artis", "hiz", "saat", "minoran"):
        v = sayi(ayar[k])
        if k == "saat" and ayar[k] == 0:
            v = "0 (sınırsız)"
        sat.append("• " + AD[k] + ": " + v)
    son = s.get("son", {})
    sat.append("")
    sat.append("Son tarama: " + str(son.get("mac", 0)) + " maç, " + str(son.get("oran", 0)) + " oran")
    sat.append("Maçı bekleyen uyarı kaydı: " + str(len(s["bek"])))
    sat.append("Biten uyarı kaydı: " + str(len(tum_kayitlar(s))))
    return "\n".join(sat)


def komut_isle(s, ayar, metin):
    parca = metin.split()
    if not parca or not parca[0].startswith("/"):
        return
    c = parca[0].lower().split("@")[0][1:]
    if c in ("start", "yardim"):
        telegram(YARDIM)
    elif c == "durum":
        telegram(durum_metni(s, ayar))
    elif c == "rapor":
        telegram(rapor_metni(tum_kayitlar(s)))
    elif c in SINIR:
        if len(parca) < 2:
            telegram("Bir sayı yaz. Örnek: /" + c + " " + sayi(VARSAYILAN[c]))
            return
        try:
            v = float(parca[1].replace(",", "."))
        except ValueError:
            telegram("Sayı yazmalısın. Örnek: /" + c + " " + sayi(VARSAYILAN[c]))
            return
        lo, hi = SINIR[c]
        if v < lo or v > hi:
            telegram("Değer " + sayi(lo) + " ile " + sayi(hi) + " arasında olmalı.")
            return
        s["ayar"][c] = v
        ayar[c] = v
        telegram("✅ " + AD[c] + ": " + sayi(v) + " olarak ayarlandı (bir sonraki taramadan itibaren geçerli).")


def gecis(s):
    for k, v in (("ac", {}), ("bild", {}), ("gecmis", {}), ("hiz", {}), ("bek", {}), ("bitti", []),
                 ("ozet", []), ("ayar", {}), ("son", {})):
        s.setdefault(k, v)
    for k, v in (("hb", ""), ("hata", 0), ("ka", 0), ("off", 0), ("n", 0), ("bozuk", 0)):
        s.setdefault(k, v)
    simdi = time.time()
    for k, v in list(s["ac"].items()):
        if not isinstance(v, list):
            s["ac"][k] = [v, simdi]
    s["v"] = 3


def main():
    simdi = time.time()
    open(KAYIT, "a").close()
    s = yukle()
    ilk_calisma = s is None
    guncellendi = False
    if ilk_calisma:
        s = {}
    if s.get("v") != 3:
        guncellendi = not ilk_calisma
        gecis(s)
    ayar = dict(VARSAYILAN)
    ayar.update(s["ayar"])

    dosyadakiler = set(r.get("id") for r in kayit_oku())
    s["bitti"] = [r for r in s["bitti"] if r["id"] not in dosyadakiler]

    try:
        for metin in komutlar_al(s):
            komut_isle(s, ayar, metin)
    except Exception as ex:
        print("Komut hatası:", ex)

    veri = bulten()
    maclar = [e for e in veri["sg"]["EA"] if e.get("TYPE") in TURLER]
    mevcut = set()
    reg_grup = {}
    hiz_grup = {}
    guncel = {}
    toplam = 0

    for e in maclar:
        ev = str(e["EV"])
        mevcut.add(ev)
        saat = (e.get("ED", 0) / 1000.0 - simdi) / 3600.0
        izin = saat > 0 and (ayar["saat"] == 0 or saat <= ayar["saat"])
        for m in e.get("MA", []):
            for o in m.get("OCA", []):
                isim = isim_bul(m, o)
                if isim is None:
                    continue
                try:
                    x = float(o["O"])
                except Exception:
                    continue
                if x <= 1.0:
                    continue
                toplam += 1
                k = ev + "|" + str(m.get("MTID")) + "|" + str(o.get("N"))
                a = s["ac"].get(k)
                if a is None:
                    a = [x, simdi]
                    s["ac"][k] = a
                ilk, ilk_ts = a
                guncel[k] = (x, isim)
                g = s["gecmis"].setdefault(k, [])
                gecmis_guncelle(g, simdi, x)
                r = s["bek"].get(k)
                if r is not None and saat > 0:
                    r["son"] = x
                    r["ed"] = e.get("ED", r["ed"])
                if ilk < ayar["minoran"] or not izin:
                    continue

                son = s["bild"].get(k)
                if son is None:
                    taban, esik = ilk, ayar["esik"]
                else:
                    taban, esik = son, ayar["artis"]
                reg = round((taban - x) / taban * 100, 2) >= esik

                baz = deger(g, simdi - HIZ_PENCERE)
                hizli = (
                    baz > 0
                    and round((baz - x) / baz * 100, 2) >= ayar["hiz"]
                    and simdi - s["hiz"].get(k, 0) >= HIZ_BEKLEME
                )
                if not reg and not hizli:
                    continue
                if reg:
                    s["bild"][k] = x
                if hizli:
                    s["hiz"][k] = simdi

                satir = satir_yap(isim, ilk, x, ilk_ts, g, simdi, reg and son is not None)
                hedef = hiz_grup if hizli else reg_grup
                if ev not in hedef:
                    hedef[ev] = (e, saat, [])
                hedef[ev][2].append(satir)

                if r is None:
                    r = {
                        "id": k, "ev": ev, "mac": str(e.get("HN")) + " - " + str(e.get("AN")),
                        "tarih": str(e.get("D")) + " " + str(e.get("T")), "ed": e.get("ED", 0),
                        "isim": isim, "ilk": ilk, "uyari_oran": x, "uyari_ts": int(simdi),
                        "uyari_saat": round(saat, 2), "dusus": round((ilk - x) / ilk * 100, 1),
                        "hizli": False, "sayi": 0, "son": x,
                    }
                    s["bek"][k] = r
                r["sayi"] += 1
                if hizli:
                    r["hizli"] = True

    mesajlar = []
    for ev, (e, saat, satirlar) in hiz_grup.items():
        ust = "⚡ HIZLI DÜŞÜŞ (son 2 saatte %" + sayi(ayar["hiz"]) + " veya fazlası)"
        mesajlar.append((ust, e, saat, satirlar))
    for ev, (e, saat, satirlar) in reg_grup.items():
        mesajlar.append(("📉 ORAN DÜŞTÜ (açılışa göre)", e, saat, satirlar))
    gonderilen = 0
    for ust, e, saat, satirlar in mesajlar:
        if gonderilen >= MAX_MESAJ:
            telegram("Bu taramada " + str(len(mesajlar) - gonderilen) + " uyarı daha vardı, mesaj sınırı nedeniyle gönderilmedi.")
            break
        gonder_grup(ust, e, saat, satirlar)
        gonderilen += 1

    for e in maclar:
        ev = str(e["EV"])
        saat = (e.get("ED", 0) / 1000.0 - simdi) / 3600.0
        if 0 < saat <= OZET_SAAT and ev not in s["ozet"]:
            anahtarlar = [k for k in s["bild"] if k.startswith(ev + "|") and k in guncel]
            if anahtarlar:
                satirlar = []
                for k in anahtarlar:
                    ilk = s["ac"][k][0]
                    x, isim = guncel[k]
                    satirlar.append(isim + ": " + oran(ilk) + " → " + oran(x) + " (" + format((x - ilk) / ilk * 100, "+.1f") + "%)")
                gonder_grup("⏱ KAPANIŞ ÖZETİ", e, saat, satirlar)
            s["ozet"].append(ev)

    for k, r in list(s["bek"].items()):
        if (r["ed"] / 1000.0 - simdi) / 3600.0 <= 0:
            r["kapanis"] = r["son"]
            s["bitti"].append(r)
            del s["bek"][k]

    onceki = s["son"].get("oran", 0)
    saglam = not (s["n"] >= 10 and len(maclar) < 0.4 * s["n"])
    if (not saglam) or (onceki > 0 and toplam == 0) or (onceki >= 50 and toplam < 0.3 * onceki):
        if simdi - s["bozuk"] > 6 * 3600:
            telegram("⚠️ İzlenen veri aniden azaldı (maç: " + str(s["n"]) + " → " + str(len(maclar)) + ", oran: " + str(onceki) + " → " + str(toplam) + "). Nesine verisi değişmiş veya geçici bir sorun olabilir.")
            s["bozuk"] = simdi
    if saglam and maclar:
        s["n"] = len(maclar)
        for anahtar in ("ac", "bild", "gecmis", "hiz"):
            s[anahtar] = {k: v for k, v in s[anahtar].items() if k.split("|")[0] in mevcut}
        s["ozet"] = [x for x in s["ozet"] if x in mevcut]
    s["son"] = {"ts": int(simdi), "mac": len(maclar), "oran": toplam}

    t = time.gmtime(simdi)
    gun = time.strftime("%Y-%m-%d", t)
    if ilk_calisma:
        telegram("🤖 Takip başladı: " + str(len(maclar)) + " maç, " + str(toplam) + " oran izleniyor.\n/yardim yazarak komutları görebilirsin.")
        s["hb"] = gun
    elif guncellendi:
        telegram("🔄 Bot güncellendi: hızlı düşüş uyarısı, düşüş hızı, kayıt/rapor ve Telegram komutları aktif. /yardim yaz.")
    if (not ilk_calisma) and t.tm_hour >= RAPOR_SAATI and s["hb"] != gun:
        yeni = [r for r in s["bitti"] if r["id"] not in dosyadakiler]
        if yeni:
            kayit_yaz(yeni)
            s["ka"] = simdi
        elif simdi - s["ka"] > 20 * 86400:
            kayit_yaz([{"tur": "canli", "tarih": gun}])
            s["ka"] = simdi
        metin = "✅ Bot çalışıyor: " + str(len(maclar)) + " maç, " + str(toplam) + " oran izleniyor.\nMaçı bekleyen uyarı kaydı: " + str(len(s["bek"]))
        telegram(metin + "\n\n" + rapor_metni(tum_kayitlar(s)))
        s["hb"] = gun

    kaydet(s)
    print("Tamam:", len(maclar), "maç,", toplam, "oran,", gonderilen, "mesaj")


if __name__ == "__main__":
    try:
        main()
    except Exception as ex:
        print("HATA:", ex)
        durum = yukle()
        if durum is not None:
            if time.time() - durum.get("hata", 0) > 21600:
                try:
                    telegram("⚠️ Bot hata verdi: " + str(ex)[:300])
                    durum["hata"] = time.time()
                    kaydet(durum)
                except Exception:
                    pass
        raise SystemExit(1)
