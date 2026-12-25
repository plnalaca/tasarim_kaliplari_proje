# NearSwap Test Dokümanı

261 otomatik testin hepsi geçiyor ve kodun yüzde 98'ini çalıştırıyor (1149 komuttan 1123'ü). Kod mypy strict modunda hatasız geçiyor.

## Çalıştırma

Sanal ortam etkinken proje klasöründe (kurulum için [KURULUM.md](KURULUM.md)):

```bash
pytest                              # bütün testler
pytest -v tests/test_states.py      # tek bir dosya, her testin adıyla
mypy                                # tip denetimi
```

Kapsam ölçümü için `pip install pytest-cov` kurulup şu komut çalıştırılır:

```bash
pytest --cov=nearswap --cov-report=term-missing
```

Testler gerçek yapay zekâ API'sine hiç istek atmaz ve kullanıcının `data/` klasörüne dokunmaz. Yapay zekâ gereken yerlerde `FakeAIAdapter` ya da gerçek SDK ile aynı biçimde yanıt veren sahte istemciler, kayıt testlerinde geçici klasörler kullanılır.

## Test dosyaları

| Dosya | Test | Neyi doğrular |
|---|---|---|
| `tests/test_ai.py` | 42 | İki adaptörün doğru isteği gönderip yanıtı ortak tiplere çevirmesi, bozuk yanıtlar, sağlayıcı seçimi, zaman aşımı, yeniden deneme, Gemini düşünme düzeyi ve yoğun ana modelden yedek modele geçiş (Adapter) |
| `tests/test_factory.py` | 16 | Sağlayıcı adına göre doğru fabrikanın seçilmesi, her fabrikanın doğru uyarlayıcıyı kurması ve kendi API anahtarını istemesi, Gemini ayarları, mevcut kodu değiştirmeden yeni sağlayıcı eklenebilmesi (Factory Method) |
| `tests/test_commands.py` | 29 | Her komutun ilanı doğru duruma geçirmesi ve geri almada önceki duruma döndürmesi, izin verilmeyen işlemin geçmişe eklenmemesi, yalnızca son işlemin ve arka arkaya iki işlemin geri alınması, geri alınacak işlem yokken hata, geri alınmış halin diske yazılması, `/undo` ve `/history` uçları ve 409 (Command) |
| `tests/test_items.py` | 27 | Tek ürün ve paketin fiyatı, ürün sayısı ve açıklaması, iç içe paket, ekleme ve çıkarma, boş paket ve geçersiz ürün kuralları (Composite) |
| `tests/test_bundle_api.py` | 25 | Paket ilanın HTTP ucu, iç içe paketin yanıtta ağaç olarak dönmesi, hatalı paketlerin 422 ile reddedilmesi, denetim zinciri, durum değişikliği ve geri almada içeriğin korunması, paketin diske yazılıp geri okunması (Composite) |
| `tests/test_bundle_listing.py` | 13 | Paket ilanın Builder ile kurulması: fiyatın ve içerik listesinin paketten gelmesi, eksik alanlar (Composite, Builder) |
| `tests/test_template_method.py` | 20 | Denetim halkalarının ortak akışı (şablon metot), kanca, iletişim bilgisi denetiminin telefon ve e-postayı yakalayıp sıradan sayıları geçirmesi, varsayılan zincirin sırası (Template Method) |
| `tests/test_states.py` | 18 | Geçiş tablosunun 16 hücresinin her biri, hata mesajı, arayüzün soyutluğu (State) |
| `tests/test_moderation.py` | 16 | Zincirin bağlanması ve ilk retle durması, her halka, Türkçe büyük harf, kelime sınırı, ucuz kontrol reddedince yapay zekânın çağrılmaması (Chain of Responsibility) |
| `tests/test_api.py` | 22 | Uçtan uca HTTP akışları, hata kodları (422, 409, 404, 415, 503), arayüz sayfası, saklanan taslaktan yayınlarken ya da alanlar doluyken yapay zekânın taslak için çağrılmaması |
| `tests/test_storage.py` | 12 | Sunucu yeniden başladıktan sonra ilanların, durumların ve fotoğrafların geri gelmesi, bozuk dosyalar |
| `tests/test_models.py` | 11 | Arayüzlerin soyutluğu, `Listing`'in her işlemi duruma devretmesi, varsayılan durum davranışı |
| `tests/test_builder.py` | 10 | Eksik alanların birlikte bildirilmesi, iki Director senaryosu, kullanıcının taslağı düzeltmesi (Builder) |

## Kalıplara göre öne çıkan testler

| Kalıp | Test | Doğrulanan davranış |
|---|---|---|
| Builder | `test_build_collects_every_problem_at_once` | Eksik ilan oluşmaz; bütün sorunlar tek seferde bildirilir |
| Builder | `test_director_from_ai_draft_lets_user_fix_category_and_description` | Kullanıcının verdiği alanlar yapay zekâ taslağının yerine geçer |
| Adapter | `test_both_adapters_return_the_same_draft_for_the_same_answer` | İki sağlayıcı aynı yanıttan aynı `ListingDraft`'ı üretir |
| Adapter | `test_gemini_moderate_rejects_when_answer_is_unreadable` | Okunamayan denetim yanıtında ilan reddedilir |
| Adapter | `test_gemini_falls_back_when_main_model_is_overloaded` | Ana model yoğunken yedek modele geçilir; uygulamanın geri kalanı bunu fark etmez |
| Builder, Adapter | `test_publishing_from_draft_calls_the_ai_draft_only_once` | Fotoğraf seçilirken üretilen taslak yayınlarken yeniden kullanılır; yapay zekâ taslak için bir kez çağrılır |
| Factory Method | `test_factory_for_picks_the_factory_of_the_provider` | `.env`'deki sağlayıcı adına göre doğru fabrika seçilir |
| Factory Method | `test_new_provider_can_be_added_without_changing_existing_factories` | Yeni bir sağlayıcı, mevcut fabrikalar değişmeden eklenebilir |
| Command | `test_undo_last_undoes_only_the_last_command` | Yalnızca son işlem geri alınır; önceki işlemler geçmişte kalır |
| Command | `test_forbidden_action_is_rejected_and_not_recorded` | Satılmış ilan rezerve edilemez ve bu deneme geçmişe eklenmez |
| Command | `test_service_undo_is_saved_to_disk` | Geri alınmış durum sunucu yeniden başladıktan sonra da korunur |
| Template Method | `test_concrete_handlers_only_fill_the_primitive_step` | Halkalar akışı yeniden yazmaz, yalnızca kendi kontrolünü doldurur |
| Template Method | `test_ordinary_numbers_are_not_mistaken_for_phone_numbers` | "1500 TL", "2023 model" gibi sayılar telefon numarası sayılmaz |
| Composite | `test_bundle_listing_returns_the_whole_tree` | İç içe paketin fiyatı ve ürün sayısı içindekilerden hesaplanır, yanıtta ağacın tamamı döner |
| Composite | `test_bundle_survives_a_server_restart` | Paketin içindekiler sunucu yeniden başladıktan sonra da geri gelir |
| State | `test_transition_table` (16 durum) | Her durum yalnızca izin verdiği işlemi kabul eder, reddedilen işlem durumu değiştirmez |
| State | `test_restored_listing_still_follows_state_rules` | Diskten yüklenen satılmış ilan da rezerve edilemez |
| Chain of Responsibility | `test_default_chain_does_not_call_ai_when_banned_word_rejects` | Ucuz kontrol reddederse yapay zekâ çağrılmaz |
| Chain of Responsibility | `test_banned_word_inside_another_word_is_not_rejected` | "esrar" yasaklıyken "esrarengiz" geçer |

## Elle test senaryosu

Sunucu `fake` sağlayıcıyla çalışırken **http://127.0.0.1:8000/** adresinde:

| Adım | Beklenen sonuç | Kalıp |
|---|---|---|
| Fotoğraftan sekmesinde bir fotoğraf seç | Başlık, fiyat, kategori ve açıklama öneriyle dolar | Adapter |
| Kategoriyi değiştirip Yayınla'ya bas | İlan panoda seçilen kategoriyle, "Aktif" etiketiyle görünür | Builder, State |
| Elle sekmesinde fotoğraf eklemeden yayınla | "En az bir fotoğraf eklenmeli" uyarısı | Builder |
| Başlığa "Satılık tabanca" yazıp yayınla | İlan reddedilir, günlükte `BannedWordsHandler` yazar | Chain of Responsibility |
| Aktif ilanda Rezerve et, ardından Satıldı | Etiket önce "Rezerve", sonra "Satıldı" olur | State |
| Satılmış ilanda Rezerve et | "'satildi' durumundaki ilan için 'rezerve et' yapılamaz" hatası | State |
| Paket sekmesinde iki ürün ve bir alt paket ekleyip yayınla | Toplam fiyat yazarken güncellenir; kartta "Paketin içindekiler" açılınca alt paket girintili görünür | Composite |
| Sunucuyu kapatıp yeniden aç | İlanlar aynı durumlarıyla, paketler içindekilerle geri gelir | (kalıcı kayıt) |
