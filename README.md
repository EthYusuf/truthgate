<div align="center">

<img src="assets/hero_banner.jpg" alt="TruthGate Banner" width="100%" />

# 🛡️ TruthGate

**Yapay zekaların eski eğitim verilerine dayanmasını ve halüsinasyon görmesini engelleyen; cihaza kurulabilir profesyonel Python paketi + MCP Sunucusu + Agent Skill.**

[![Tests](https://img.shields.io/badge/Tests-11%2F11%20Passing-10b981?logo=pytest&logoColor=white)](tests/)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![MCP Ready](https://img.shields.io/badge/MCP-stdio%20Server-10b981?logo=anthropic&logoColor=white)](https://modelcontextprotocol.io/)
[![LiteLLM](https://img.shields.io/badge/LiteLLM-Multi--Provider-06b6d4)](https://docs.litellm.ai/)
[![License: MIT](https://img.shields.io/badge/License-MIT-amber.svg)](LICENSE)

[Özellikler](#-neden-truthgate) · [Mimari](#-sistem-mimarisi) · [Kurulum](#-kurulum) · [CLI Kullanımı](#-cli-kullanımı) · [MCP Entegrasyonu](#-mcp-sunucusu-entegrasyonları) · [Agent Skill](#-agent-skill)

</div>

---

## 🎯 Neden TruthGate?

Büyük Dil Modelleri (LLM) üç kritik nedenle güvenilmez yanıtlar üretebilir:
1. **Eski Eğitim Verisi:** Model, aylar veya yıllar önce değişmiş API'leri, fiyatları veya sürümleri "güncelmiş" gibi sunar.
2. **Sahte Çoklu Kaynak Yanılsaması:** `news.example.com` ve `www.example.com` gibi aynı kuruma ait alt alan adlarını farklı kaynaklar sanır.
3. **Alıntı ve Link Halüsinasyonu:** Kaynakta hiç geçmeyen çıkarımlar yapar veya `404` veren uydurma URL'ler üretir.

| Özellik | Standart LLM / Basit RAG | 🛡️ TruthGate |
| :--- | :---: | :---: |
| **Tazelik Kapısı (Freshness Gate)** | ➖ Eski & tarihsiz veriyi karıştırır | ✅ Tarihsiz ve `> max_age_days` kaynakları **reddeder** |
| **Kök Domain Tekilleştirme** | ➖ Alt domainleri ayrı sayar | ✅ `news.x.com` & `www.x.com` → tek kök domain (`x.com`) |
| **Yerel Doküman İndeksleme** | ➖ Eski PDF/MD'leri de döndürür | ✅ Yalnızca güncel belgeleri **SQLite FTS5**'e alır |
| **Çift Doğrulama (Dual Verifier)** | ➖ Tek geçişte üretir | ✅ **1. Geçiş:** Birebir alıntı · **2. Geçiş:** İzole Critic LLM |
| **Canlı Link Denetimi** | ➖ Kırık/uydurma URL verebilir | ✅ Her URL'e canlı `HTTP 200 OK` kontrolü |
| **Çıktı Politikası** | ➖ Emin değilse bile tahmin eder | ✅ `VERIFIED` kilitli yanıt · `UNVERIFIED` çıkarılır · `CONFLICTING` yan yana |

---

## 🎬 Canlı Çalışma Önizlemesi

### CLI Doğrulama & Tazelik Kapısı (`truthgate verify`)
<p align="center">
  <img src="assets/demo_cli.gif" alt="TruthGate CLI Demo" width="100%" />
</p>

### MCP Sunucusu & Agent Skill Akışı (`truthgate-mcp`)
<p align="center">
  <img src="assets/demo_mcp.gif" alt="TruthGate MCP Demo" width="100%" />
</p>

---

## 🏗️ Sistem Mimarisi

<p align="center">
  <img src="assets/architecture.jpg" alt="TruthGate Architecture Diagram" width="100%" />
</p>

### Doğrulama Akışı

```mermaid
flowchart LR
    A["Soru veya Taslak Metin"] --> B["ClaimExtractor<br/>Atomik İddialar"]
    A --> C["Hibrit Kaynak Tarama<br/>DuckDuckGo / Tavily + SQLite FTS5"]
    C --> D{"Tazelik Kapısı<br/>max_age_days & Tarih Var mı?"}
    D -- "Tarihsiz / Eski" --> E["RejectedSource<br/>(Neden ile Raporlanır)"]
    D -- "Güncel" --> F["1. Geçiş: Kanıt Eşleştirme<br/>Birebir Alıntı + 2+ Kök Domain"]
    B --> F
    F --> G["2. Geçiş: Bağımsız Critic LLM<br/>İzole Denetim"]
    G --> H["CitationAuditor<br/>Canlı HTTP 200 OK Kontrolü"]
    H --> I{"Karar"}
    I -- "2+ Domain + Critic Onayı" --> J["VERIFIED<br/>[Kaynak 1 - Tarih][Kaynak 2 - Tarih]"]
    I -- "Kaynaklar Çelişiyor" --> K["CONFLICTING<br/>Yan Yana Gösterim"]
    I -- "Yetersiz / Halüsinasyon" --> L["UNVERIFIED<br/>Ana Yanıttan Çıkarılır"]
```

### Çift Doğrulama Sekansı (Dual Verifier)

```mermaid
sequenceDiagram
    participant U as Kullanıcı / Asistan
    participant P as TruthGate Pipeline
    participant R as Web + Local RAG
    participant V1 as 1. Geçiş (Evidence Matcher)
    participant V2 as 2. Geçiş (Critic LLM)
    participant CA as Citation Auditor

    U->>P: ask / verify_text
    P->>R: Güncel kaynakları getir (<= max_age_days)
    R-->>P: Taze belgeler + Elenen eski belgeler
    P->>V1: İddia + Taze belgeler
    V1-->>P: Birebir (verbatim) alıntılar + Kök domain sayısı
    P->>V2: Yalnızca iddia + alıntılar (izole prompt)
    V2-->>P: VERIFIED / CONFLICTING / UNVERIFIED
    P->>CA: Alıntılanan URL'lere HEAD/GET
    CA-->>P: Yalnızca 200 OK dönen kaynaklar
    P-->>U: Kaynak kilitli sentez + Doğrulama Raporu
```

---

## 🚀 Kurulum

```bash
git clone https://github.com/EthYusuf/truthgate.git
cd truthgate
pip install -e .
```

Kurulumla birlikte sisteminizde iki komut hazır hale gelir:
- `truthgate` — Zengin terminal arayüzlü CLI
- `truthgate-mcp` — Standart `stdio` MCP sunucusu

---

## ⚙️ Yapılandırma (`.env`)

`.env.example` dosyasını `.env` olarak kopyalayıp kullandığınız model ve anahtarları girin:

```env
DEFAULT_MAX_AGE_DAYS=90
MIN_INDEPENDENT_SOURCES=2

# LiteLLM destekli herhangi bir model:
# ollama/llama3.1 | gemini/gemini-2.5-flash | openai/gpt-4o-mini | anthropic/claude-3-5-sonnet-latest
LLM_MODEL=gemini/gemini-2.5-flash
GEMINI_API_KEY=your-api-key-here

# İsteğe bağlı: Ayarlanırsa Tavily API kullanılır, aksi halde DuckDuckGo (ddgs) ile çalışır
# TAVILY_API_KEY=

# Yerel SQLite FTS5 veritabanı yolu
TRUTHGATE_DB_PATH=.truthgate/index.db
```

---

## 💻 CLI Kullanımı

### 1. Güncel Kaynaklardan Soru Sor (`ask`)
```bash
truthgate ask "Python 3.13 free-threaded modu son durumu nedir?" --max-age-days 30
```

### 2. Hazır Bir Metni / Taslağı Doğrula (`verify`)
```bash
truthgate verify "OpenAI geçen hafta GPT-5'i tamamen ücretsiz ve açık kaynak olarak yayınladı."
```

### 3. Yerel Güncel Dokümanları İndeksle (`ingest`)
```bash
truthgate ingest ./docs --max-age-days 60
```
> `.pdf`, `.md` (YAML frontmatter `published_at` / `date` destekli) ve `.txt` dosyalarını tarar; yalnızca güncel dosyaları SQLite FTS5'e indeksler, eski dosyaları reddedip raporlar.

---

## 🔌 MCP Sunucusu Entegrasyonları

`truthgate-mcp` sunucusu şu **3 aracı** dışa açar:

| Araç | Görevi |
| :--- | :--- |
| `truthgate_search_fresh` | Yalnızca `max_age_days` içindeki güncel web + yerel kaynakları getirir, elenenleri nedenleriyle raporlar. |
| `truthgate_verify_answer` | Verilen yanıtı atomik iddialara böler, 2+ bağımsız kaynakta birebir alıntıyla doğrular ve halüsinasyonları ayıklar. |
| `truthgate_ingest_docs` | Yerel klasördeki güncel `.pdf`, `.md` ve `.txt` dosyalarını zaman damgasıyla SQLite FTS5'e indeksler. |

<details>
<summary><b>Claude Desktop (<code>claude_desktop_config.json</code>)</b></summary>

```json
{
  "mcpServers": {
    "truthgate": {
      "command": "truthgate-mcp",
      "env": {
        "LLM_MODEL": "anthropic/claude-3-5-sonnet-latest",
        "ANTHROPIC_API_KEY": "sk-ant-...",
        "DEFAULT_MAX_AGE_DAYS": "90",
        "MIN_INDEPENDENT_SOURCES": "2"
      }
    }
  }
}
```
</details>

<details>
<summary><b>Claude Code (<code>.mcp.json</code>)</b></summary>

```json
{
  "mcpServers": {
    "truthgate": {
      "type": "stdio",
      "command": "truthgate-mcp",
      "args": [],
      "env": {
        "LLM_MODEL": "gemini/gemini-2.5-flash",
        "GEMINI_API_KEY": "${GEMINI_API_KEY}"
      }
    }
  }
}
```
</details>

<details>
<summary><b>Cursor (<code>.cursor/mcp.json</code>)</b></summary>

```json
{
  "mcpServers": {
    "truthgate": {
      "command": "truthgate-mcp",
      "args": [],
      "env": {
        "LLM_MODEL": "openai/gpt-4o-mini",
        "OPENAI_API_KEY": "sk-..."
      }
    }
  }
}
```
</details>

---

## 🧠 Agent Skill

Yapay zeka asistanınızın kendi eski eğitim hafızasına güvenmeyip her olgusal bilgiyi `truthgate-mcp` üzerinden doğrulamasını zorunlu kılmak için [skill/truthgate/SKILL.md](skill/truthgate/SKILL.md) dosyasını asistanınızın skills klasörüne ekleyin.

---

## 📁 Proje Yapısı

```text
truthgate/
├── assets/                       # README görselleri (banner, mimari, CLI & MCP GIF'leri)
├── skill/truthgate/SKILL.md      # Zorunlu doğrulama Agent Skill'i
├── src/truthgate/
│   ├── config.py                 # .env ve ortam yapılandırması
│   ├── core/
│   │   ├── models.py             # Pydantic v2 doğrulama modelleri
│   │   └── freshness_gate.py     # Tazelik kapısı ve kök domain tekilleştirme
│   ├── retrievers/
│   │   ├── web_retriever.py      # DuckDuckGo / Tavily + HTML tarih ayrıştırma
│   │   └── local_rag_retriever.py# Güncel PDF/MD/TXT için SQLite FTS5 RAG
│   ├── verifier/
│   │   ├── llm_client.py         # LiteLLM sağlayıcı-bağımsız istemci
│   │   ├── claim_extractor.py    # Atomik iddia ayrıştırıcı
│   │   ├── dual_verifier.py      # 1. Geçiş (Alıntı) + 2. Geçiş (Critic LLM)
│   │   └── citation_auditor.py   # Canlı HTTP 200 OK link denetçisi
│   ├── synthesizer.py            # [Kaynak N - Tarih] kilitli sentezleyici
│   ├── pipeline.py               # Ortak doğrulama orkestratörü
│   ├── cli.py                    # Typer + Rich CLI
│   └── server/mcp_server.py      # FastMCP stdio sunucusu
└── tests/                        # Unit ve entegrasyon testleri
```

---

## 🧪 Testler

```bash
pytest -v
```

Test paketi şunları doğrular:
- Eski ve tarihsiz belgelerin tazelik kapısında elenmesi (`test_freshness_gate.py`)
- Alt domainlerin aynı kök domain sayılması ve tek kaynaklı iddiaların `UNVERIFIED` kalması (`test_dual_verifier.py`)
- 2+ bağımsız güncel kaynağın `VERIFIED`, çelişen kaynakların `CONFLICTING` işaretlenmesi (`test_dual_verifier.py`)
- Yerel RAG indeksinin yalnızca güncel belgeleri saklayıp döndürmesi (`test_local_rag.py`)
- MCP sunucu araçlarının kayıt ve çalışma doğrulaması (`test_mcp_server.py`)

---

## 📄 Lisans

Bu proje [MIT Lisansı](LICENSE) ile lisanslanmıştır.
