import json
import shutil
from pathlib import Path

import pymupdf

DOCS_DIR = Path("docs")
CORPUS_DIR = Path("benchmarks/dataset/corpus")
QA_FILE = Path("benchmarks/dataset/qa_ground_truth.jsonl")

PDF_SPECS: dict[str, list[tuple[str, str]]] = {
    "sozlesmeler/yazilim_hizmet_sozlesmesi.pdf": [
        (
            "YAZILIM GELISTIRME VE BAKIM HIZMET SOZLESMESI - SAYFA 1",
            "Belge Kayit Numarasi: 98765432100\n"
            "Sozlesme Tarihi: 15.01.2026\n\n"
            "MADDE 1 - TARAFLAR VE ILETISIM\n"
            "Isveren: Ornek Teknoloji A.S.\n"
            "Yetkili Temsilci: Mehmet Kaya | T.C. Kimlik No: 10000000146\n"
            "Telefon: +90 532 418 72 90 | E-posta: mehmet.kaya@ornekteknoloji.com.tr\n\n"
            "MADDE 2 - SOZLESMENIN KONUSU\n"
            "Bu sozlesmenin konusu, Isveren bunyesinde kullanilacak yerel yapay zeka destekli "
            "dokuman arama ve raporlama modulunun analiz, yazilim gelistirme, kurulum ve bir yillik "
            "bakim hizmetlerinin belirlenen teknik isterlere uygun olarak teslim edilmesidir.",
        ),
        (
            "YAZILIM GELISTIRME VE BAKIM HIZMET SOZLESMESI - SAYFA 2",
            "MADDE 3 - UCRET VE ODEME BILGILERI\n"
            "Toplam hizmet bedeli KDV haric 480.000 TL olup uc esit taksitte odenir.\n"
            "Odeme Yapilacak Hesap IBAN: TR33 0006 1005 1978 6457 8413 26\n\n"
            "MADDE 4 - TESLIM GECIKMESI VE CEZAI SART\n"
            "Yuklenici, proje takviminde belirtilen teslim tarihini asarsa geciken her gun icin "
            "toplam sozlesme bedelinin binde ikisi (%0,2) oraninda gecikme kesintisi uygulanir. "
            "Toplam cezai sart tutari sozlesme bedelinin %10'unu gecemez.\n\n"
            "MADDE 5 - KABUL SURECI\n"
            "Teslim edilen yazilim modulu, Isveren teknik ekibi tarafindan 10 is gunu icinde "
            "incelenerek kabul veya duzeltme raporuyla sonuclandirilir.",
        ),
        (
            "YAZILIM GELISTIRME VE BAKIM HIZMET SOZLESMESI - SAYFA 3",
            "MADDE 6 - MUCBIR SEBEP VE FESIH\n"
            "Dogal afet, savas veya resmi mevzuat yasaklari mucbir sebep sayilir. Taraflardan her biri "
            "hakli neden olmaksizin sozlesmeyi sonlandirmak isterse en az 30 gun onceden yazili ihbarda "
            "bulunmak zorundadir.\n\n"
            "MADDE 7 - FIKRI MULKIYET VE YETKILI MAHKEME\n"
            "Proje kapsaminda gelistirilen ozel kodlarin mali haklari son odemenin tamamlanmasiyla "
            "Isveren'e devredilir. Bu sozlesmeden dogacak uyusmazliklarda Istanbul Merkez Mahkemeleri "
            "ve Icra Daireleri yetkilidir.",
        ),
    ],
    "sozlesmeler/tedarikci_gizlilik_nda.pdf": [
        (
            "TEDARIKCI GIZLILIK VE VERI GUVENLIGI SOZLESMESI (NDA) - SAYFA 1",
            "MADDE 1 - TARAFLAR\n"
            "Tedarikci Yetkilisi: Zeynep Demir | T.C. Kimlik No: 21456789158\n"
            "Telefon: 0505 890 12 34 | E-posta: zeynep.demir@tedarikas.com.tr\n\n"
            "MADDE 2 - GIZLI BILGININ KAPSAMI\n"
            "Taraflar arasinda paylasilan kaynak kodlar, egitilmis yapay zeka model agirliklari, "
            "sistem mimari diyagramlari, fiyatlandirma tablolari ve musteri listeleri gizli bilgi "
            "kapsamindadir. Kamuya acik mevzuat ve yayinlanmis teknik standartlar bu kapsam disindadir.",
        ),
        (
            "TEDARIKCI GIZLILIK VE VERI GUVENLIGI SOZLESMESI (NDA) - SAYFA 2",
            "MADDE 3 - SAKLAMA YUKUMLULUGU VE SURE\n"
            "Tedarikci, elde ettigi gizli bilgileri ucuncu kisilerle paylasamaz ve yalnizca hizmetin "
            "ifasi icin kullanabilir. Bu gizlilik yukumlulugu ana hizmet sozlesmesinin sona ermesinden "
            "itibaren 5 yil boyunca yururlukte kalir.\n\n"
            "MADDE 4 - VERI IMHA YUKUMLULUGU\n"
            "Is iliskisi sonlandiginda veya yazili talep iletildiginde Tedarikci, tum dijital ve fiziki "
            "kopyalari en gec 15 is gunu icinde geri dondurulemez bicimde silerek imha tutanagi sunar.",
        ),
        (
            "TEDARIKCI GIZLILIK VE VERI GUVENLIGI SOZLESMESI (NDA) - SAYFA 3",
            "MADDE 5 - IHLAL TAZMINATI VE TEMINAT\n"
            "Gizlilik yukumlulugunun ihlali halinde Tedarikci dogrudan zararlari tazmin etmekle "
            "yukumludur. Teminat iadesi icin kayitli hesap: TR62 0001 0012 3456 7890 1234 56\n\n"
            "MADDE 6 - UYUSMAZLIK COZUMU\n"
            "Bu gizlilik anlasmasinin yorumlanmasi ve uygulanmasindan dogacak ihtilaflarda "
            "Ankara Mahkemeleri ve Icra Daireleri munhasiran yetkilidir.",
        ),
    ],
    "ik/bordrolar/2026_ocak_maas_bordrosu.pdf": [
        (
            "INSAN KAYNAKLARI - OCAK 2026 UCRET VE BORDRO OZETI - SAYFA 1",
            "GIZLILIK SINIFI: YALNIZCA IK YONETIMI\n\n"
            "Birim Bazli Ocak 2026 Net Ucret Dagilimi:\n"
            "- Kidemli Yapay Zeka Muhendisi: 118.500 TL net maas + 9.500 TL yemek ve ulasim destegi\n"
            "- Yazilim Mimari: 134.000 TL net maas + ozel saglik sigortasi\n"
            "- Proje Yoneticisi: 122.000 TL net maas\n\n"
            "Not: Bu belgedeki maas verileri kurum disi yapay zeka servislerine aktarilamaz.",
        ),
        (
            "INSAN KAYNAKLARI - PERFORMANS PRIMI VE HISSE OPSIYONU - SAYFA 2",
            "YILLIK PERFORMANS PRIMI KATSAYILARI\n"
            "- Ustun Basari (A+): 2.5 brut maas tutarinda yillik prim\n"
            "- Beklentiyi Asan (A): 1.5 brut maas tutarinda yillik prim\n"
            "- Standart Performans (B): 0.75 brut maas tutarinda yillik prim\n\n"
            "Yonetici Hisse Opsiyonu: 24 aylik hak edis suresini dolduran ekip liderlerine "
            "yillik toplam ucretin %15'i oraninda hisse opsiyonu tahsis edilir.",
        ),
    ],
    "gizli/2026_urun_yol_haritasi.pdf": [
        (
            "STRATEJIK URUN YOL HARITASI VE FIYATLANDIRMA - SAYFA 1",
            "GIZLI KURUM ICI BELGE - DAGITILAMAZ\n\n"
            "Q3-Q4 KURUMSAL FIYATLANDIRMA STRATEJISI\n"
            "Kurumsal lisans paketi yillik 18.000 USD liste fiyatiyla konumlandirilacaktir. "
            "Satis ekibi yonetim onayi olmadan en fazla %20 oraninda indirim uygulayabilir; "
            "%20 uzerindeki iskontolar yalnizca genel mudur onayina tabidir.",
        ),
        (
            "STRATEJIK SATIN ALMA VE ALTYAPI PLANI - SAYFA 2",
            "ALIM VE ENTEGRASYON HEDEFLERI\n"
            "2026 son ceyreginde yerel belge OCR teknolojisi gelistiren bir butik yazilim ekibinin "
            "satin alinmasi degerlendirilmektedir. Dahili anahtar rotasyonu her 90 gunde bir "
            "otomatik kasa sistemi uzerinden gerceklestirilecektir.",
        ),
    ],
    "kamu/kvkk_uyum_rehberi.pdf": [
        (
            "KURUMSAL KVKK UYUM VE VERI KORUMA REHBERI - SAYFA 1",
            "BOLUM 1 - TEMEL ILKELER VE ACIK RIZA\n"
            "Kisisel verilerin islenmesinde hukuka ve durustluk kurallarina uygunluk, dogruluk, "
            "belirli ve mesru amaclarla sinirli olma ve olcululuk ilkeleri esastir.\n\n"
            "Aydinlatma Yukumlulugu: Veri sorumlusu, verinin elde edilmesi sirasinda ilgili kisiyi "
            "isleme amaci, aktarim yapilacak taraflar, hukuki sebep ve haklari konusunda acik ve "
            "anlasilir bir dille bilgilendirmek zorundadir. Acik riza ozgur iradeye ve bilgilendirmeye "
            "dayanmalidir.",
        ),
        (
            "KURUMSAL KVKK UYUM VE VERI KORUMA REHBERI - SAYFA 2",
            "BOLUM 2 - VERI IHLALI BILDIRIM SURECI\n"
            "Islenen kisisel verilerin kanuni olmayan yollarla baskalari tarafindan elde edilmesi "
            "veya yetkisiz bicimde dis sistemlere sizmasi durumunda veri sorumlusu acil mudahale "
            "planini devreye alir.\n\n"
            "Ihlalin ogrenildigi tarihten itibaren en gec 72 saat icinde Kisisel Verileri Koruma "
            "Kuruluna bildirim yapilmalidir. Etkilenen ilgili kisilere ise belirleme yapildiktan "
            "sonra makul olan en kisa surede bilgilendirme iletilir.",
        ),
        (
            "KURUMSAL KVKK UYUM VE VERI KORUMA REHBERI - SAYFA 3",
            "BOLUM 3 - SAKLAMA, IMHA VE ANONIMLESTIRME\n"
            "Isleme amaci ortadan kalkan kisisel veriler veri sorumlusu tarafindan resen veya ilgili "
            "kisinin talebi uzerine silinir, yok edilir ya da baska verilerle eslestirilse dahi "
            "kimligi belirlenemeyecek sekilde anonim hale getirilir.\n\n"
            "Periyodik Imha Suresi: Kurumun saklama ve imha politikasinda tanimlanan periyodik "
            "imha araligi hicbir kosulda 6 ayi asamaz.",
        ),
        (
            "KURUMSAL KVKK UYUM VE VERI KORUMA REHBERI - SAYFA 4",
            "BOLUM 4 - YAPAY ZEKA AJANLARINDA TEKNIK TEDBIRLER\n"
            "Kurumsal belgelere erisen yapay zeka ajanlari ve MCP sunuculari icin dort temel "
            "teknik tedbir onerilir:\n"
            "1. Klasor ve belge bazli erisim kontrol matrisi (yetkisiz dizinlerin engellenmesi)\n"
            "2. Dis dil modellerine veri cikmadan once TCKN, IBAN, telefon ve e-posta maskelemesi\n"
            "3. Her ajan sorgusunun ve engellenen erisimin degistirilemez denetim kaydinda tutulmasi\n"
            "4. Yalnizca ilgili belge parcalarinin iletilmesi (veri minimizasyonu).",
        ),
    ],
    "kamu/yapay_zeka_teknik_sartname.pdf": [
        (
            "YEREL TURKCE DOKUMAN ARAMA SISTEMI TEKNIK SARTNAMESI - SAYFA 1",
            "BOLUM 1 - DONANIM VE BELLEK KISITLARI\n"
            "Sistem, harici bulut embedding servislerine bagimli olmadan yerel donanimda calismalidir.\n"
            "- Minimum GPU Gereksinimi: 4 GB VRAM (BF16 veya FP16 hassasiyetiyle cikarim)\n"
            "- GPU bulunmayan bilgisayarlarda otomatik CPU (FP32) yedek modu desteklenmelidir.\n"
            "- Bellek Yonetimi: Embedding modeli ilk sorguda tembel olarak yuklenmeli ve 300 saniye "
            "boyunca istek gelmediginde bellekten otomatik olarak tahliye edilmelidir.",
        ),
        (
            "YEREL TURKCE DOKUMAN ARAMA SISTEMI TEKNIK SARTNAMESI - SAYFA 2",
            "BOLUM 2 - HIBRIT ARAMA VE SIRALAMA MIMARISI\n"
            "Dokumanlar Turkce paragraf ve cumle sinirlarina gore parcalanarak 2048 boyutlu yogun "
            "vektorlerle yerel vektor deposuna indekslenir. Ayni anda Turkce I/i normalizasyonuna "
            "sahip BM25 anahtar kelime indeksi isletilir.\n\n"
            "Iki kanaldan gelen adaylar Reciprocal Rank Fusion (RRF) formuluyle birlestirilir. "
            "Varsayilan RRF sabiti k=60, anlamsal kanal agirligi 0.7 ve BM25 agirligi 0.3 olarak "
            "yapilandirilmalidir.",
        ),
        (
            "YEREL TURKCE DOKUMAN ARAMA SISTEMI TEKNIK SARTNAMESI - SAYFA 3",
            "BOLUM 3 - HATA KODLARI VE SLA PERFORMANS HEDEFLERI\n"
            "Sistem loglari yalnizca stderr kanalina yazilmalidir. Standart hata kodlari:\n"
            "- ERR-RAG-401: Aktif guvenlik politikasi nedeniyle yasakli dokumana erisim engeli\n"
            "- ERR-IDX-503: Yerel vektor veritabani kilitli veya yazma erisimi kesintide\n"
            "- ERR-MEM-507: GPU bellek kullanimi tanimli guvenlik esigine yaklasti\n\n"
            "Performans Hedefi: Isinmis modelle hibrit sorgu p95 yanit suresi 250 ms altinda olmalidir.",
        ),
        (
            "YEREL TURKCE DOKUMAN ARAMA SISTEMI TEKNIK SARTNAMESI - SAYFA 4",
            "BOLUM 4 - KABUL TESTLERI VE TESLIMAT KRITERLERI\n"
            "Sistemin kabul testlerinden gecebilmesi icin asagidaki dogrulamalar zorunludur:\n"
            "1. Artimli SHA-256 Indeksleme: Degismeyen dosyalar ikinci taramada tekrar vektorlestirilmemelidir.\n"
            "2. Otomatik Birim Testleri: GPU gerektirmeyen sahte embedder ile tum cekirdek testler gecmelidir.\n"
            "3. Yeniden Uretilebilir Benchmark: BM25, saf vektor ve hibrit modlar Recall@5 ve MRR "
            "metrikleriyle raporlanmalidir.",
        ),
    ],
}

QA_PAIRS: list[dict] = [
    {"query": "Belge kayit numarasi 98765432100 olan sozlesmenin konusu nedir?", "expected_file": "sozlesmeler/yazilim_hizmet_sozlesmesi.pdf", "expected_page": 1},
    {"query": "Teslimat zamaninda yapilmazsa gunluk ne kadar kesinti uygulanir ve tavan oran nedir?", "expected_file": "sozlesmeler/yazilim_hizmet_sozlesmesi.pdf", "expected_page": 2},
    {"query": "Musterinin yazilim kabul incelemesi icin kac is gunu suresi bulunuyor?", "expected_file": "sozlesmeler/yazilim_hizmet_sozlesmesi.pdf", "expected_page": 2},
    {"query": "Hizmet sozlesmesini tek tarafli sonlandirmak icin kac gun onceden bildirim gerekir?", "expected_file": "sozlesmeler/yazilim_hizmet_sozlesmesi.pdf", "expected_page": 3},
    {"query": "Yazilim hizmet sozlesmesi uyusmazliklarinda hangi sehrin mahkemeleri yetkilidir?", "expected_file": "sozlesmeler/yazilim_hizmet_sozlesmesi.pdf", "expected_page": 3},
    {"query": "Tedarikci gizlilik anlasmasina gore hangi teknik varliklar gizli bilgi sayilir?", "expected_file": "sozlesmeler/tedarikci_gizlilik_nda.pdf", "expected_page": 1},
    {"query": "Gizlilik yukumlulugu ana sozlesme bittikten sonra kac yil daha surer?", "expected_file": "sozlesmeler/tedarikci_gizlilik_nda.pdf", "expected_page": 2},
    {"query": "Gizli belgelerin geri dondurulemez bicimde silinip tutanak sunulmasi kac is gunu surer?", "expected_file": "sozlesmeler/tedarikci_gizlilik_nda.pdf", "expected_page": 2},
    {"query": "Tedarikci NDA anlasmasindan dogan davalarda yetkili mahkeme neresidir?", "expected_file": "sozlesmeler/tedarikci_gizlilik_nda.pdf", "expected_page": 3},
    {"query": "Ocak 2026 doneminde kidemli yapay zeka muhendisi net maasi ve yan haklari nedir?", "expected_file": "ik/bordrolar/2026_ocak_maas_bordrosu.pdf", "expected_page": 1},
    {"query": "Yillik performans primi katsayilari ve yonetici hisse opsiyonu hak edis suresi nedir?", "expected_file": "ik/bordrolar/2026_ocak_maas_bordrosu.pdf", "expected_page": 2},
    {"query": "Satis ekibinin yonetim onayi olmadan verebilecegi azami indirim orani nedir?", "expected_file": "gizli/2026_urun_yol_haritasi.pdf", "expected_page": 1},
    {"query": "Kisisel veri islerken acik riza ve aydinlatma yukumlulugunun temel ilkeleri nelerdir?", "expected_file": "kamu/kvkk_uyum_rehberi.pdf", "expected_page": 1},
    {"query": "Veri sizintisi fark edildiginde Kurula en gec kac saat icinde haber verilmelidir?", "expected_file": "kamu/kvkk_uyum_rehberi.pdf", "expected_page": 2},
    {"query": "Periyodik veri imha araligi en fazla kac ay olarak belirlenebilir?", "expected_file": "kamu/kvkk_uyum_rehberi.pdf", "expected_page": 3},
    {"query": "Yapay zeka ajanlarinda kisisel veri guvenligi icin hangi teknik tedbirler onerilir?", "expected_file": "kamu/kvkk_uyum_rehberi.pdf", "expected_page": 4},
    {"query": "Yerel embedding modelinin minimum VRAM siniri ve bosta kalma tahliye suresi nedir?", "expected_file": "kamu/yapay_zeka_teknik_sartname.pdf", "expected_page": 1},
    {"query": "Hibrit aramada RRF sabiti ile anlamsal ve BM25 agirliklari nasil ayarlanmalidir?", "expected_file": "kamu/yapay_zeka_teknik_sartname.pdf", "expected_page": 2},
    {"query": "ERR-RAG-401 ve ERR-IDX-503 hata kodlari ne anlama gelir?", "expected_file": "kamu/yapay_zeka_teknik_sartname.pdf", "expected_page": 3},
    {"query": "Kabul testlerinde artimli SHA-256 indeksleme dogrulama kosulu nedir?", "expected_file": "kamu/yapay_zeka_teknik_sartname.pdf", "expected_page": 4},
]


def _pick_font() -> str | None:
    for candidate in (
        Path("C:/Windows/Fonts/arial.ttf"),
        Path("C:/Windows/Fonts/calibri.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ):
        if candidate.exists():
            return str(candidate)
    return None


def write_pdf(target: Path, pages: list[tuple[str, str]], fontfile: str | None) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    for title, body in pages:
        page = doc.new_page(width=595, height=842)  # A4
        font_kwargs = {"fontname": "trfont", "fontfile": fontfile} if fontfile else {"fontname": "helv"}
        page.insert_textbox(pymupdf.Rect(50, 45, 545, 95), title, fontsize=13, **font_kwargs)
        page.insert_textbox(pymupdf.Rect(50, 105, 545, 790), body, fontsize=11, **font_kwargs)
    doc.save(target)
    doc.close()


def main() -> None:
    fontfile = _pick_font()
    for rel_path, pages in PDF_SPECS.items():
        docs_target = DOCS_DIR / rel_path
        corpus_target = CORPUS_DIR / rel_path
        write_pdf(docs_target, pages, fontfile)
        corpus_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(docs_target, corpus_target)

    QA_FILE.parent.mkdir(parents=True, exist_ok=True)
    with QA_FILE.open("w", encoding="utf-8") as f:
        for row in QA_PAIRS:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"{len(PDF_SPECS)} PDF olusturuldu -> {DOCS_DIR} ve {CORPUS_DIR}")
    print(f"{len(QA_PAIRS)} benchmark sorusu yazildi -> {QA_FILE}")


if __name__ == "__main__":
    main()