# turkdoc-mcp

**KVKK korumalı, klasör erişim politikası denetimli ve düşük VRAM dostu yerel Türkçe doküman MCP sunucusu.**

[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![MCP Compatible](https://img.shields.io/badge/MCP-1.x%20Compatible-6f42c1.svg)](https://modelcontextprotocol.io/)
[![Built with Bilge](https://img.shields.io/badge/Built%20with-Bilge--embedding--1B-0d9488.svg)](https://bilge.gov.tr/license)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Cursor, Claude Desktop veya VS Code gibi yapay zeka istemcilerine yerel klasörlerdeki Türkçe **PDF, DOCX, Markdown ve TXT** belgelerinizi güvenle bağlar. Tüm indeksleme ve hibrit arama (**`Bilge-embedding-1B` + Türkçe BM25 + RRF**) bilgisayarınızda yerel olarak çalışır; sonuçlar dış LLM'e iletilmeden önce **algoritmik KVKK maskelemesi**, **klasör erişim politikası** ve **SQLite denetim izi** katmanlarından geçer.

> **Built with Bilge (Bilge ile geliştirilmiştir)** — Varsayılan anlamsal vektörleme modeli TÜBİTAK BİLGEM tarafından yayınlanan `BILGEM-AI/Bilge-embedding-1B` modelidir ve [Bilge Community License](https://bilge.gov.tr/license) kapsamındadır.

<!-- DEMO GIF: 45 saniyelik ekran kaydını repoya ekleyince aşağıdaki satırı aç -->
<!-- ![turkdoc-mcp canlı demo](docs/assets/demo.gif) -->

---

## Çözdüğü Problem

Yapay zeka ajanlarına MCP üzerinden şirket klasörlerini bağlamak kolay, ancak üretimde üç kritik risk doğurur:

1. **Veri Sızıntısı:** Ajan bir sözleşmeyi okurken içindeki T.C. Kimlik No, IBAN, telefon veya e-posta adreslerini doğrudan bulut LLM API'sine gönderebilir.
2. **Yetkisiz Erişim:** Aynı kök dizindeki maaş bordroları veya gizli strateji belgeleri alakasız bir aramada ajan bağlamına sızabilir.
3. **Görünürlük Eksikliği (Shadow AI):** Hangi ajanın hangi belgeye eriştiği, kaç hassas verinin maskelendiği veya hangi yasaklı dosyanın engellendiği takip edilemez.

`turkdoc-mcp`, bu üç kontrolü **Docker veya harici veritabanı sunucusu gerektirmeden**, 4 GB VRAM sınıfı dizüstü GPU'larında çalışan tek bir yerel MCP sunucusunda birleştirir.

---

## Sistem Mimarisi

```mermaid
flowchart LR
    A[Cursor / Claude / VS Code] -->|MCP stdio| B[FastMCP Sunucusu]
    B --> C{Hibrit Arama Motoru}
    C -->|Dense 2048d| D[Bilge-embedding-1B + Qdrant Disk]
    C -->|Sparse I/İ Normalizasyon| E[Türkçe BM25]
    D --> F[Ağırlıklı RRF<br/>0.7 Dense + 0.3 BM25]
    E --> F
    F --> G[PolicyEngine<br/>allow / mask_pii / deny]
    G -->|deny| H[Blokla & İhlal Kaydet]
    G -->|mask_pii| I[KVKK Redactor<br/>TCKN / IBAN / Kart / Tel / Mail]
    G -->|allow| J[Temiz Parça]
    I --> K[SQLite AuditLogger<br/>Ajan Güvenlik Karnesi]
    H --> K
    J --> K
    K -->|Maskelenmiş & Kaynaklı Yanıt| A
```

---

## Öne Çıkan Özellikler

### Güvenlik ve Ajan Yönetişimi
- **Algoritmik Doğrulamalı KVKK Maskeleme:** Çıkış katmanında T.C. Kimlik No (resmi 10. ve 11. hane kuralı), TR IBAN (ISO 7064 Mod-97), kredi kartı (Luhn), telefon ve e-posta verilerini `<TCKN_1>`, `<IBAN_1>` olarak maskeler. Algoritmik doğrulama sayesinde rastgele 11 haneli belge/sipariş numaralarını yanlışlıkla bozmaz.
- **Klasör ve Dosya Erişim Politikası (`policy.yaml`):** `deny`, `mask_pii` ve `allow` kurallarıyla örneğin `ik/bordrolar/*` veya `gizli/*` dizinlerini sunucu katmanında bloklar; dosya içeriği dış LLM'e hiç ulaşmaz.
- **Ajan Denetim İzi ve Güvenlik Karnesi:** Her sorguyu, erişilen/engellenen dosyaları, maskelenen veri dağılımını ve gecikmeyi SQLite `audit_logs` tablosuna işler; tek komutla uyum karnesi (`A`–`D`) üretir.
- **Kök Klasör Kilidi & `stderr` İzolasyonu:** Ajanlar çalışma zamanında `--docs-dir` dışına çıkamaz (path traversal koruması). Tüm loglar `stderr` kanalına yazılır; MCP `stdout` JSON-RPC akışı temiz kalır.

### Arama Kalitesi ve Düşük Donanım Mühendisliği
- **Türkçe Hibrit Arama (Dense + BM25 + RRF):** `Bilge-embedding-1B` (`prompt_name="query"` / `"document"`) anlamsal eşleşmeyi sağlarken Türkçe `I/ı` ve `İ/i` farkındalıklı BM25 kanun, madde ve hata kodlarını (ör. `ERR-RAG-401`) yakalar.
- **Türkçe Kısaltma Farkındalıklı Parçalama:** `Md.`, `Dr.`, `Av.`, `No.`, `vb.` gibi kısaltmalarda cümleyi bölmeden sayfa numarası korunarak parçalama yapar.
- **Artımlı `SHA-256` İndeksleme:** Yalnızca yeni, değişen veya silinen dosyalar işlenir; değişmeyen belgeler tekrar vektörleştirilmez.
- **Düşük VRAM Yaşam Döngüsü:** Tembel model yükleme (`lazy load`), `BF16/FP16` çıkarım, küçük `batch_size` ve boşta kalınca GPU belleğini otomatik tahliye etme (`auto-unload`) ile **~2.48 GB pik VRAM** kullanır; GPU yoksa otomatik `CPU (FP32)` moduna geçer.

---

## Hızlı Kurulum

### 1. Model Lisansı ve Hugging Face Girişi
`BILGEM-AI/Bilge-embedding-1B` erişim onaylı bir modeldir. Hugging Face model sayfasından [Bilge Community License](https://bilge.gov.tr/license) koşullarını onaylayın ve Read token ile giriş yapın:

```bash
huggingface-cli login
```

### 2. Kurulum
```bash
git clone [https://github.com/](https://github.com/)<kullanici-adin>/turkdoc-mcp.git
cd turkdoc-mcp
python -m venv .venv

# Windows (PowerShell): .\.venv\Scripts\Activate.ps1
# Linux / macOS:        source .venv/bin/activate

# (Opsiyonel - NVIDIA GPU için önce CUDA destekli PyTorch kurun)
pip install torch --index-url [https://download.pytorch.org/whl/cu124](https://download.pytorch.org/whl/cu124)

pip install -e ".[dev]"
```

### 3. Örnek PDF'lerle 1 Dakikada Uçtan Uca Deneme
Depodaki örnek üreticiyle 6 çok sayfalı Türkçe PDF (sözleşme, NDA, bordro, gizli yol haritası, KVKK rehberi, teknik şartname) oluşturup tüm boru hattını test edin:

```bash
# 1. Örnek Türkçe PDF'leri ve benchmark veri setini üret
python scripts/generate_sample_pdfs.py

# 2. Klasörü artımlı olarak indeksle
turkdoc-mcp index --docs-dir ./docs

# 3. KVKK maskeleme + politika denetimli hibrit arama yap
turkdoc-mcp search "teslim gecikmesi kesintisi ve yetkili IBAN" --docs-dir ./docs --policy ./policy.example.yaml

# 4. Ajan Güvenlik ve Denetim Karnesini görüntüle
turkdoc-mcp audit
```

**Örnek Canlı Çıktı Davranışı:**
- Sözleşme sorgulandığında TCKN, IBAN, telefon ve e-posta `<TCKN_1>`, `<IBAN_1>` olarak maskelenir; geçerli TCKN olmayan belge kayıt numarası (`98765432100`) korunur.
- `ik/bordrolar/*` altındaki maaş bordrosuna yönelik sorgu `policy.example.yaml` gereği sunucu katmanında bloklanır ve ihlal olarak `audit` karnesine işlenir.

---

## Cursor ve Claude Desktop Bağlantısı

İstemci MCP ayar dosyanıza (`%APPDATA%\Claude\claude_desktop_config.json` veya proje içindeki `.cursor/mcp.json`) aşağıdaki bloğu ekleyin:

```json
{
  "mcpServers": {
    "turkdoc": {
      "command": "/mutlak/yol/.venv/Scripts/turkdoc-mcp.exe",
      "args": [
        "serve",
        "--docs-dir",
        "/dokuman/klasorunuz",
        "--data-dir",
        "/veri/klasorunuz/.turkdoc_data",
        "--policy",
        "/yol/policy.example.yaml"
      ],
      "env": {
        "TURKDOC_IDLE_TIMEOUT": "300",
        "TURKDOC_BATCH_SIZE": "4"
      }
    }
  }
}
```

*(Linux/macOS için `command` değerini `/mutlak/yol/.venv/bin/turkdoc-mcp` olarak verin.)*

### Örnek Erişim Politikası (`policy.yaml`)

```yaml
default_action: mask_pii  # allow | mask_pii | deny

rules:
  - pattern: "ik/bordrolar/*"
    action: deny
    reason: "Maaş ve bordro belgelerine ajan erişimi kapalı"
  - pattern: "gizli/*"
    action: deny
    reason: "Gizli klasör erişime kapalı"
  - pattern: "kamu/*"
    action: allow
    reason: "Kamuya açık mevzuat ve rehberler maskeleme gerektirmez"
  - pattern: "sozlesmeler/*"
    action: mask_pii
    reason: "Sözleşmelerdeki kişisel veriler dış LLM'e çıkmadan maskelenir"
```

---

## Sunulan MCP Araçları

| Araç | Parametreler | İşlev |
| :--- | :--- | :--- |
| `search_documents` | `query`, `top_k=5`, `mode="hybrid"`, `file_filter=None` | Türkçe hibrit (`hybrid` / `dense` / `bm25`) arama + KVKK maskeleme + politika engelleme |
| `index_folder` | `force_reindex=False` | Sabitlenmiş kök klasörü `SHA-256` özet kontrolüyle artımlı indeksleme |
| `get_context_window` | `file_name`, `chunk_index`, `window=1` | Bulunan parçanın önceki ve sonraki komşu parçalarını güvenlik kontrolüyle getirme |
| `list_indexed_docs` | — | İndekslenmiş dokümanları ve her dosya için aktif erişim politikasını listeleme |
| `get_audit_scorecard` | `days=30` | Son N gündeki ajan erişimlerini, KVKK korumalarını ve politika ihlallerini karne olarak raporlama |

### Ortam Değişkenleri (`TURKDOC_*`)

| Değişken | Varsayılan | Açıklama |
| :--- | :--- | :--- |
| `TURKDOC_DOCS_DIR` | `./docs` | İndekslenecek yerel doküman kök dizini |
| `TURKDOC_DATA_DIR` | `./.turkdoc_data` | Gömülü Qdrant ve SQLite veri dizini |
| `TURKDOC_POLICY_FILE` | `None` | Erişim politikası YAML dosyası yolu |
| `TURKDOC_DEFAULT_POLICY` | `mask_pii` | Politika dosyası yoksa uygulanacak varsayılan mod |
| `TURKDOC_DEVICE` | `auto` | `auto`, `cuda` veya `cpu` |
| `TURKDOC_BATCH_SIZE` | `4` | Embedding çıkarım batch boyutu |
| `TURKDOC_IDLE_TIMEOUT_SEC` | `300` | Boşta kalınca modelin bellekten boşaltılma süresi (sn) |

---

## Benchmark

Kontrollü Türkçe doğrulama seti (**6 çok sayfalı PDF / 18 parça / 20 sorgu** — sözleşme, NDA, bordro, gizli yol haritası, KVKK rehberi ve teknik şartname) üzerinde `BM25`, saf `Bilge-embedding-1B` (`dense`) ve ağırlıklı `Hibrit (RRF: 0.7 dense + 0.3 bm25, k=60)` modlarının karşılaştırması:

- **Donanım:** NVIDIA GeForce RTX 3050 (4 GB VRAM) — BF16/FP16 çıkarım
- **İndeksleme Süresi (6 PDF / 18 parça):** `6.91 sn`
- **Pik VRAM Kullanımı:** `2484.5 MB` (~2.48 GB)

| Mod | Recall@5 (%) | MRR | p50 Gecikme (ms) | p95 Gecikme (ms) |
| :--- | :---: | :---: | :---: | :---: |
| `bm25` | 100.0% | 0.9500 | 0.1 | 0.1 |
| `dense` (`Bilge-embedding-1B`) | 100.0% | 0.9750 | 23.0 | 24.9 |
| `hybrid` (`Bilge + BM25 + RRF`) | **100.0%** | **1.0000** | **23.8** | **33.7** |

> **Ölçüm Notu:** İlk sorgudaki tembel model yükleme süresi (cold start) ısınma sorgusuyla ayrıştırılmıştır; tablodaki değerler sıcak sorgu gecikmeleridir. Bu tablo kontrollü bir doğrulama setine aittir; daha büyük kurumsal korpuslarda kendi ölçümünüzü üretmek için:
> ```bash
> python benchmarks/run_benchmark.py --corpus-dir ./benchmarks/dataset/corpus --qa-file ./benchmarks/dataset/qa_ground_truth.jsonl
> ```

---

## Test ve Geliştirme

Birim testleri GPU gerektirmeyen deterministik `FakeEmbedder` ile çalışır ve ~1–2 saniyede tamamlanır:

```bash
ruff check src tests
pytest -q
```

---

## Yol Haritası

- [ ] MCP `get_audit_scorecard` çıktısında yasaklı dosya adlarını klasör düzeyinde özetleme (tam dosya yolunu yalnızca yerel CLI `audit` komutunda gösterme)
- [ ] CPU-only ortamlar için opsiyonel `ONNX Runtime (INT8)` embedding arka ucu
- [ ] PyPI yayını ile tek komutluk `uvx turkdoc-mcp` kurulumu
- [ ] Büyük kamu mevzuatı (100+ sayfa) açık benchmark seti

---

## Lisans ve Atıf

- Proje kaynak kodu [MIT Lisansı](LICENSE) altında sunulmaktadır.
- `BILGEM-AI/Bilge-embedding-1B` model ağırlıkları bu depoda barındırılmaz; çalışma anında kullanıcının yerel ortamına indirilir ve **Bilge Community License** koşullarına tabidir ([bilge.gov.tr/license](https://bilge.gov.tr/license)). Ayrıntılar için [NOTICE](NOTICE) dosyasına bakın.
- Bu proje bağımsız bir açık kaynak geliştirmedir; TÜBİTAK veya BİLGEM tarafından resmi olarak onaylanmış bir ürün değildir.
