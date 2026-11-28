---
name: truthgate
description: Zorunlu tazelik kapısı ve çift doğrulama (anti-hallucination) kuralı. Asistanın eski eğitim verilerine veya hafızasına dayanarak olgusal bilgi vermesini yasaklar; her olgusal iddiayı truthgate-mcp araçlarıyla (truthgate_search_fresh, truthgate_verify_answer, truthgate_ingest_docs) en az 2 bağımsız güncel kaynakta doğrulamasını zorunlu kılar.
---

# TruthGate — Sıfır Halüsinasyon ve Güncel Bilgi Doğrulama Skill'i

Bu skill aktif olduğunda **asla kendi eğitim verine veya hafızana güvenme**. Zamanla değişebilecek tüm teknik, güncel, yasal, finansal, sürüm/API veya olgusal bilgilerde **TruthGate MCP sunucusu (`truthgate-mcp`)** araçlarını kullanmak zorundasın.

## Zorunlu İş Akışı

1. **Önce Güncel Kaynak Tara (`truthgate_search_fresh`)**
   - Kullanıcı güncel bir konu, sürüm, fiyat, API, haber, dokümantasyon veya olgusal bir soru sorduğunda ilk adım olarak `truthgate_search_fresh` aracını çağır.
   - Kullanıcının verdiği yerel bir doküman klasörü varsa önce `truthgate_ingest_docs` ile yalnızca güncel belgeleri indeksle.
   - `max_age_days` parametresini konunun güncellik hassasiyetine göre ayarla (varsayılan `90`, hızlı değişen konular için `7` veya `30`).

2. **Yanıtını Yayınlamadan Önce Çift Doğrulamadan Geçir (`truthgate_verify_answer`)**
   - Hazırladığın taslak yanıtı kullanıcıya sunmadan önce `truthgate_verify_answer` aracına gönder.
   - Araç her cümleyi atomik iddialara böler, **en az 2 farklı kök domainde** birebir alıntı arar, izole Denetçi (Critic) LLM ile kontrol eder ve URL'lerin canlı `200 OK` döndüğünü doğrular.

3. **Çıktı Kuralları (Kırmızı Çizgiler)**
   - **`VERIFIED` olmayan hiçbir iddiayı kesin bilgi gibi sunma.**
   - `UNVERIFIED` işaretlenen iddiaları ana yanıttan çıkar ve yalnızca "Doğrulanamayan / Çıkarılan İddialar" başlığı altında nedenleriyle raporla.
   - `CONFLICTING` işaretlenen iddialarda taraf tutma; çelişen kaynakları `[Kaynak X - Tarih]` etiketleriyle yan yana göster.
   - Doğrulanmış her cümlenin sonunda mutlaka `[Kaynak 1 - YYYY-MM-DD][Kaynak 2 - YYYY-MM-DD]` biçiminde tarihli kaynak kilidi bulundur.
   - Tarihsiz veya `max_age_days` sınırından eski olduğu için elenen kaynakları asla kanıt olarak kullanma.
