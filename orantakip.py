import os
import json
import time
import urllib.request
import urllib.parse

TOKEN = os.environ["TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]
URL = "https://bulten.nesine.com/api/bulten/getprebultenfull"
DOSYA = "state.json"

ESIK = 10        # ilk bildirim: açılışa göre yüzde düşüş
ARTIS = 5        # sonraki bildirimler: son bildirimden itibaren ek yüzde düşüş
MAX_SAAT = 24    # maça en fazla kaç saat kala bildir (0 = sınırsız)
OZET_SAAT = 1    # maça bu kadar saat kala özet gönder
MIN_ORAN = 1.30  # açılışı bunun altındaki oranları yok say
MAX_MESAJ = 15   # bir taramada en fazla mesaj
TURLER = [1]     # 1 = futbol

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


def telegram(metin):
    veri = urllib.parse.urlencode({"chat_id": CHAT_ID, "text": metin[:4000]}).encode()
    u = "https://api.telegram.org/bot" + TOKEN + "/sendMessage"
    urllib.request.urlopen(u, veri, timeout=20).read()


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


def kalan(saat):
    dk = int(saat * 60)
    if dk >= 60:
        return str(dk // 60) + " sa " + str(dk % 60) + " dk"
    return str(dk) + " dk"


def baslik(e, saat):
    mac = str(e.get("HN")) + " - " + str(e.get("AN"))
    return mac + "\n" + str(e.get("D")) + " " + str(e.get("T")) + " (" + kalan(saat) + " kaldı)"


def gonder_grup(ust, e, saat, satirlar):
    govde = ust + "\n" + baslik(e, saat) + "\n\n" + "\n".join(satirlar)
    telegram(govde)
    time.sleep(1.2)


def oran(x):
    return format(x, ".2f")


def main():
    simdi = time.time()
    s = yukle()
    ilk_calisma = s is None
    if ilk_calisma:
        s = {"ac": {}, "bild": {}, "ozet": [], "hb": "", "hata": 0}

    veri = bulten()
    maclar = [e for e in veri["sg"]["EA"] if e.get("TYPE") in TURLER]
    mevcut = set()
    uyarilar = {}
    guncel = {}
    toplam = 0

    for e in maclar:
        ev = str(e["EV"])
        mevcut.add(ev)
        saat = (e.get("ED", 0) / 1000.0 - simdi) / 3600.0
        izin = saat > 0 and (MAX_SAAT == 0 or saat <= MAX_SAAT)
        for m in e.get("MA", []):
            for o in m.get("OCA", []):
                isim = isim_bul(m, o)
                if isim is None:
                    continue
                try:
                    x = float(o["O"])
                except Exception:
                    continue
                toplam += 1
                k = ev + "|" + str(m.get("MTID")) + "|" + str(o.get("N"))
                ilk = s["ac"].setdefault(k, x)
                guncel[k] = (x, isim)
                if x <= 1.0 or ilk < MIN_ORAN or not izin:
                    continue
                son = s["bild"].get(k)
                if son is None:
                    taban, esik = ilk, ESIK
                else:
                    taban, esik = son, ARTIS
                if round((taban - x) / taban * 100, 2) < esik:
                    continue
                s["bild"][k] = x
                toplam_dusus = (ilk - x) / ilk * 100
                satir = isim + ": " + oran(ilk) + " → " + oran(x) + " (-" + format(toplam_dusus, ".1f") + "%)"
                if son is not None:
                    satir += " ↓ yeni düşüş"
                if ev not in uyarilar:
                    uyarilar[ev] = (e, saat, [])
                uyarilar[ev][2].append(satir)

    gonderilen = 0
    for ev, (e, saat, satirlar) in uyarilar.items():
        if gonderilen >= MAX_MESAJ:
            telegram("Bu taramada " + str(len(uyarilar) - gonderilen) + " maç daha vardı, mesaj sınırı nedeniyle gönderilmedi.")
            break
        gonder_grup("📉 ORAN DÜŞTÜ (açılışa göre)", e, saat, satirlar)
        gonderilen += 1

    for e in maclar:
        ev = str(e["EV"])
        saat = (e.get("ED", 0) / 1000.0 - simdi) / 3600.0
        if 0 < saat <= OZET_SAAT and ev not in s["ozet"]:
            anahtarlar = [k for k in s["bild"] if k.startswith(ev + "|") and k in guncel]
            if anahtarlar:
                satirlar = []
                for k in anahtarlar:
                    ilk = s["ac"][k]
                    x, isim = guncel[k]
                    satirlar.append(isim + ": " + oran(ilk) + " → " + oran(x) + " (" + format((x - ilk) / ilk * 100, "+.1f") + "%)")
                gonder_grup("⏱ KAPANIŞ ÖZETİ", e, saat, satirlar)
            s["ozet"].append(ev)

    if maclar:
        s["ac"] = {k: v for k, v in s["ac"].items() if k.split("|")[0] in mevcut}
        s["bild"] = {k: v for k, v in s["bild"].items() if k.split("|")[0] in mevcut}
        s["ozet"] = [x for x in s["ozet"] if x in mevcut]

    t = time.gmtime()
    gun = time.strftime("%Y-%m-%d", t)
    if ilk_calisma:
        telegram("🤖 Takip başladı: " + str(len(maclar)) + " maç, " + str(toplam) + " oran izleniyor.")
        s["hb"] = gun
    elif t.tm_hour >= 6 and s["hb"] != gun:
        telegram("✅ Bot çalışıyor: " + str(len(maclar)) + " maç, " + str(toplam) + " oran izleniyor.")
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
