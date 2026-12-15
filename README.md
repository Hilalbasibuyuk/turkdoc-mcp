# turkdoc-mcp

**KVKK korumalı, politika denetimli ve düşük VRAM dostu yerel Türkçe doküman MCP sunucusu.**

Cursor, Claude Desktop veya VS Code gibi yapay zeka istemcilerine yerel klasörlerdeki Türkçe PDF, DOCX, Markdown ve TXT belgelerinizi güvenle bağlar. Tüm indeksleme ve hibrit arama (**`Bilge-embedding-1B` + Türkçe BM25 + RRF**) bilgisayarınızda yerel olarak çalışır; sonuçlar dış LLM'e gitmeden önce **KVKK kişisel veri maskelemesi** ve **klasör erişim politikasından** geçer.

> **Built with Bilge (Bilge ile geliştirilmiştir)** — Model ağırlıkları [Bilge Community License](https://bilge.gov.tr/license) kapsamındadır.

---

## Neden `turkdoc-mcp`?

- **Çıkışta Otomatik KVKK Maskeleme:** T.C. Kimlik No (resmi 10/11. hane doğrulamalı), TR IBAN (Mod-97 doğrulamalı), kredi kartı (Luhn), telefon ve e-posta adresleri dış LLM'e çıkmadan `<TCKN_1>`, `<IBAN_1>` olarak maskelenir; rastgele belge/sipariş numaralarına dokunulmaz.
- **Klasör Erişim Politikası (`policy.yaml`):** `deny`, `mask_pii` ve `allow` kurallarıyla ajanın bordro/gizli klasörlere erişimini sunucu katmanında bloklar.
- **Ajan Denetim İzi ve Güvenlik Karnesi:** Her ajan sorgusunu, engellenen erişimleri ve maskelenen KVKK verilerini SQLite'a kaydeder; tek komutla uyum karnesi (`A`–`D`) çıkarır.
- **Türkçe Hibrit Arama (Dense + BM25 + RRF):** `Bilge-embedding-1B` anlamsal derinliği sağlarken Türkçe normalizasyonlu BM25 kanun, madde ve teknik kod eşleşmelerini yakalar.
- **Düşük VRAM & Sıfır Harici Sunucu:** Docker gerektirmez (gömülü disk Qdrant + SQLite). Tembel yükleme (`lazy load`), `SHA-256` artımlı indeksleme ve boşta kalınca bellek boşaltma (`auto-unload`) ile 4 GB VRAM GPU veya CPU üzerinde rahat çalışır.

---

## Hızlı Kurulum

1. Hugging Face üzerinde `BILGEM-AI/Bilge-embedding-1B` lisans koşullarını onaylayın ve giriş yapın:
   ```bash
   huggingface-cli login