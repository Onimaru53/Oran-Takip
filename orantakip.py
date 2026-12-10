import os
import json
import time
import urllib.request
import urllib.parse

TOKEN = os.environ["9107451716:AAHsflRRaQD1iKJTbn4epOHNyZDSXq0sZtM"]
CHAT_ID = os.environ["1008053665"]
URL = "https://bulten.nesine.com/api/bulten/getprebultenfull"
DOSYA = "state.json"
KAYIT = "kayit.jsonl"

# Tek bildirim kuralı:
# Maça "dk" dakika veya daha az kaldıysa ve bir oran açılışa göre "esik" % veya daha fazla düştüyse haber ver.
VARSAYILAN = {"esik": 10.0, "dk": 10.0}
SINIR = {"esik": (1, 50), "dk": (1, 60)}
AD = {"esik": "Minimum düşüş (%)", "dk": "Maça kaç dakika kala bildirilsin"}

MINORAN = 1.30      # açılışı bunun altındaki oranlar yok sayılır
TURLER = [1]        # 1 = futbol
YAKIN_DK = 25       # bu kadar dakika içinde başlayacak ve düşüşe yakın maç varsa sık kontrol et
ARALIK_SN = 45      # sık kontrolde iki tarama arası
DONGU_SN = 240      # bir çalışmada en fazla bu kadar saniye sık kontrol et
MAX_MESAJ = 15      # bir taramada en fazla mesaj
RAPOR_SAATI = 6     # günlük "çalışıyor" mesajı (UTC; Türkiye 09:00)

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
    "Bildirim kuralı: maça belirlenen dakika kala, bir oran açılışa göre belirlenen yüzde veya daha fazla düştüyse haber veririm. Başka bildirim göndermem.\n\n"
    "Komutlar:\n"
    "/durum - ayarlar\n"
    "/esik 10 - minimum düşüş (%)\n"
    "/dk 10 - maça kaç dakika kala bildirilsin\n"
    "Ayarlar bir sonraki taramadan itibaren geçerli olur."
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


def bulten():
    istek = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    return json.loads(urllib.request.urlopen(istek, timeout=90).read())


def isim_bul(m, o):
    try:
        cizgi = float(m.get("SOV") or 0)
    except Exception:
        return None
    return ISIM.get((m.get("MTID"), cizgi, o.get("N")))


def kalan(dk):
    if dk < 1:
        return "1 dk'dan az"
    if dk >= 60:
        return str(int(dk // 60)) + " sa " + str(int(dk % 60)) + " dk"
    return str(int(dk)) + " dk"


def sayi(v):
    return str(int(v)) if float(v) == int(v) else str(v)


def oran(x):
    return format(x, ".2f")


def durum_metni(s, ayar):
    sat = ["⚙️ Ayarlar"]
    for k in ("esik", "dk"):
        sat.append("• " + AD[k] + ": " + sayi(ayar[k]))
    son = s.get("son", {})
    sat.append("")
    sat.append("Kural: maça " + sayi(ayar["dk"]) + " dk veya daha az kala, açılışa göre %" + sayi(ayar["esik"]) + " veya fazla düşen oranlar bildirilir.")
    sat.append("Son tarama: " + str(son.get("mac", 0)) + " maç, " + str(son.get("oran", 0)) + " oran")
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
    eski_ac = s.get("ac", {})
    ac = {}
    for k, v in eski_ac.items():
        ac[k] = v if isinstance(v, list) else [v, time.time()]
    eski_ayar = s.get("ayar", {})
    s.clear()
    s["ac"] = ac
    s["bild"] = {}
    s["ayar"] = {k: v for k, v in eski_ayar.items() if k in VARSAYILAN}
    s["son"] = {}
    for k, v in (("hb", ""), ("hata", 0), ("ka", 0), ("off", 0), ("n", 0), ("bozuk", 0)):
        s[k] = v
    s["v"] = 4


def tara(s, ayar):
    simdi = time.time()
    veri = bulten()
    maclar = [e for e in veri["sg"]["EA"] if e.get("TYPE") in TURLER]
    mevcut = set()
    toplam = 0
    yakin = False
    gonderilen = 0

    for e in maclar:
        ev = str(e["EV"])
        mevcut.add(ev)
        dk = (e.get("ED", 0) / 1000.0 - simdi) / 60.0
        pencere = 0 < dk <= YAKIN_DK
        satirlar = []
        anahtarlar = []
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
                ilk = a[0]
                if ilk < MINORAN or not pencere or k in s["bild"]:
                    continue
                dusus = round((ilk - x) / ilk * 100, 2)
                if dusus >= ayar["esik"] / 2.0:
                    yakin = True
                if dk <= ayar["dk"] and dusus >= ayar["esik"]:
                    anahtarlar.append((k, x))
                    satirlar.append(isim + ": " + oran(ilk) + " → " + oran(x) + " (-" + format(dusus, ".1f") + "%)")
        if satirlar and gonderilen < MAX_MESAJ:
            mac = str(e.get("HN")) + " - " + str(e.get("AN"))
            baslik = "📉 ORAN DÜŞTÜ · maça " + kalan(dk) + " kaldı\n" + mac + "\n" + str(e.get("D")) + " " + str(e.get("T"))
            telegram(baslik + "\n\n" + "\n".join(satirlar))
            time.sleep(1.2)
            for k, x in anahtarlar:
                s["bild"][k] = x
            gonderilen += 1

    onceki = s["son"].get("oran", 0)
    saglam = not (s["n"] >= 10 and len(maclar) < 0.4 * s["n"])
    if (not saglam) or (onceki > 0 and toplam == 0) or (onceki >= 50 and toplam < 0.3 * onceki):
        if simdi - s["bozuk"] > 6 * 3600:
            telegram("⚠️ İzlenen veri aniden azaldı (maç: " + str(s["n"]) + " → " + str(len(maclar)) + ", oran: " + str(onceki) + " → " + str(toplam) + "). Nesine verisi değişmiş veya geçici bir sorun olabilir.")
            s["bozuk"] = simdi
    if saglam and maclar:
        s["n"] = len(maclar)
        for anahtar in ("ac", "bild"):
            s[anahtar] = {k: v for k, v in s[anahtar].items() if k.split("|")[0] in mevcut}
    s["son"] = {"ts": int(simdi), "mac": len(maclar), "oran": toplam}
    return len(maclar), toplam, yakin, gonderilen


def main():
    bas = time.time()
    open(KAYIT, "a").close()
    s = yukle()
    ilk_calisma = s is None
    guncellendi = False
    if ilk_calisma:
        s = {}
    if s.get("v") != 4:
        guncellendi = not ilk_calisma
        gecis(s)
    ayar = dict(VARSAYILAN)
    ayar.update(s["ayar"])

    try:
        for metin in komutlar_al(s):
            komut_isle(s, ayar, metin)
    except Exception as ex:
        print("Komut hatası:", ex)

    toplam_mesaj = 0
    while True:
        n_mac, n_oran, yakin, gonderilen = tara(s, ayar)
        toplam_mesaj += gonderilen
        kaydet(s)
        if not yakin or time.time() - bas + ARALIK_SN > DONGU_SN:
            break
        time.sleep(ARALIK_SN)

    simdi = time.time()
    t = time.gmtime(simdi)
    gun = time.strftime("%Y-%m-%d", t)
    if ilk_calisma:
        telegram("🤖 Takip başladı: " + str(n_mac) + " maç, " + str(n_oran) + " oran izleniyor.\nKural: maça " + sayi(ayar["dk"]) + " dk veya daha az kala, açılışa göre %" + sayi(ayar["esik"]) + " veya fazla düşen oranları bildiririm.\n/yardim yazarak komutları görebilirsin.")
        s["hb"] = gun
    elif guncellendi:
        telegram("🔄 Bot sadeleştirildi. Artık tek bir bildirim var: maça " + sayi(ayar["dk"]) + " dk veya daha az kala, bir oran açılışa göre %" + sayi(ayar["esik"]) + " veya fazla düştüyse haber veririm. /yardim yaz.")
    if (not ilk_calisma) and t.tm_hour >= RAPOR_SAATI and s["hb"] != gun:
        if simdi - s["ka"] > 20 * 86400:
            with open(KAYIT, "a", encoding="utf-8") as f:
                f.write(json.dumps({"tur": "canli", "tarih": gun}) + "\n")
            s["ka"] = simdi
        telegram("✅ Bot çalışıyor: " + str(n_mac) + " maç, " + str(n_oran) + " oran izleniyor.")
        s["hb"] = gun

    kaydet(s)
    print("Tamam:", n_mac, "maç,", n_oran, "oran,", toplam_mesaj, "mesaj")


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
