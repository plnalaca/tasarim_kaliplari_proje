# NearSwap Tasarım Belgesi

EBLG443 Tasarım Kalıpları · Pelin ALACA (20222022383), Handan VURAL (20222022396)

## 1. Problem ve kapsam
Satıcı ürünün fotoğrafını yükler, yapay zekâ başlık, kategori, açıklama ve fiyat önerir, satıcı bunları düzeltir. İlan yayına çıkmadan önce otomatik olarak denetlenir. İlan aktif, rezerve ve satıldı durumlarından geçer.

**Bu sürümün kapsamı:** fotoğraftan ya da formdan ilan verme, yayın öncesi denetim, ilan durumunu yönetme, bir odanın ilanlarını listeleme. Kullanıcı kaydı, oda üyeliği ve mesajlaşma kapsam dışıdır. Öneri dokümanında yer alan bildirim özelliği ve onu karşılayacak Observer kalıbı, kapsamı daraltmak için bu sürüme alınmamıştır.

## 2. Mimari

```mermaid
flowchart LR
    UI["static/index.html<br/>kullanıcı arayüzü"] --> API["api.py<br/>FastAPI"]
    API --> SVC["service.py<br/>ListingService"]
    SVC --> B["builder.py<br/>Builder"]
    SVC --> CH["moderation.py<br/>Chain of Responsibility"]
    SVC --> AI["ai.py<br/>Adapter"]
    CH --> AI
    B --> M["models.py · states.py<br/>Listing + State"]
    SVC --> ST["storage.py<br/>JsonFileStore"]
```

- **models.py:** ortak veri tipleri (`Listing`, `Category`, `ListingDraft`, `ModerationResult`) ve hatalar.
- **builder.py, ai.py, states.py, moderation.py:** dört tasarım kalıbı. Hiçbiri web çatısını bilmez.
- **service.py:** kalıpları ilan verme akışında birleştiren uygulama katmanı.
- **storage.py:** ilanları ve fotoğrafları JSON dosyalarında saklayan yardımcı katman.
- **api.py:** HTTP katmanı. Yalnızca `ListingService`'i çağırır; servis `create_app()` içinde açıkça verilir.

Bütün arayüzler `abc.ABC` ile tanımlıdır, her kalıp rolü ayrı ve anlamlı adlandırılmış bir sınıfla karşılanır. Tip denetimi mypy strict modunda yapılır.

## 3. Builder (yaratımsal) · `builder.py`

### Problem

Bir ilan dokuz bilgiden oluşur ve bu bilgiler tek seferde gelmez. Fotoğraftan ilan verilirken önce fotoğraf gelir, ardından yapay zekâ başlık, kategori, açıklama ve fiyat önerir, en son kullanıcı bunların bir kısmını düzeltir. Formdan ilan verilirken ise bütün bilgiler aynı anda gelir. Her iki durumda da aynı kural geçerlidir: **eksik ya da hatalı bir ilan nesnesi hiç oluşmamalıdır.**

### Çözüm

İlanın parçaları bir kurucu nesnede adım adım biriktirilir. `build()` bütün kuralları tek yerde denetler ve ilanı ancak her şey doğruysa, **taslak** durumunda üretir. `ListingDirector` aynı adımlardan iki farklı kurma sırası sunar.

| GoF rolü | Sınıf | Görevi |
|---|---|---|
| Product | `Listing` | Kurulan nesne |
| Builder | `ListingBuilder(ABC)` | Kurma adımlarının arayüzü |
| ConcreteBuilder | `StandardListingBuilder` | Parçaları biriktirir, `build()` içinde doğrular |
| Director | `ListingDirector` | `from_form()` ve `from_ai_draft()` kurma sıraları |

```mermaid
classDiagram
    class ListingBuilder {
        <<abstract>>
        +reset() Self
        +set_owner(room_id, seller_id) Self
        +set_title(title) Self
        +set_price(price) Self
        +add_photo(url) Self
        +set_category(category) Self
        +set_description(description) Self
        +build() Listing
    }
    class StandardListingBuilder
    class ListingDirector {
        +from_form(...) Listing
        +from_ai_draft(draft, ...) Listing
    }
    class Listing
    ListingBuilder <|-- StandardListingBuilder
    ListingDirector o-- ListingBuilder : kullanır
    StandardListingBuilder ..> Listing : oluşturur
```

### Tasarım kararları

- **Bütün sorunlar birlikte bildirilir.** `build()` ilk hatada durmaz; oda ve satıcı, başlık (boş olmamalı, en fazla 80 karakter), fiyat (sıfırdan büyük), en az bir fotoğraf ve kategori kurallarının hepsini denetler, eksikleri tek bir `ListingValidationError` içinde döner. Kullanıcı formu bir kez gönderip neyi düzeltmesi gerektiğini birlikte görür.
- **Yapısal kurallar Builder'da, içerik kuralları zincirde.** Yasaklı kelime, makul fiyat ve yapay zekâ denetimi Chain of Responsibility'nin işidir. Bu yüzden zincirde ayrıca bir "zorunlu alan" halkası yoktur ve iki kalıp aynı işi yapmaz.
- **İki kaynaktan kurma.** `from_ai_draft()` yapay zekâ taslağıyla başlar; kullanıcının verdiği başlık, fiyat, kategori ya da açıklama taslaktakinin yerine geçer. Fiyat için `is not None` kontrolü kullanılır: kullanıcı fiyatı 0 girerse bu değer korunur ve `build()` tarafından reddedilir, sessizce yapay zekânın fiyatıyla değiştirilmez.
- **Director soyutlamaya bağlıdır.** Director, `StandardListingBuilder`'ı değil `ListingBuilder` arayüzünü alır; farklı kurallara sahip bir kurucu (örneğin fiyatı sıfır olan bağış ilanı) Director değişmeden eklenebilir.
- **Kurucu yeniden kullanılabilir.** `build()` ilanı ürettikten sonra kurucuyu sıfırlar; fotoğraf listesi değiştirilemez bir `tuple` olarak kopyalanır.

### Değerlendirilen alternatif

`dataclass` ve `__post_init__` ile doğrulama, nesnenin tek seferde ve bütün alanlarıyla oluşturulmasını gerektirir; adım adım dolan bir ilanın ara hâlini tutacak bir yer sunmaz ve genellikle ilk hatada durur. Builder, ara hâli kurucuda tutar ve iki farklı kurma sırasını Director'da toplar.

### Testler · `tests/test_builder.py` (10 test)

Eksik alanların birlikte bildirilmesi, başlık uzunluğu sınırı, kurucunun sıfırlanması, iki Director senaryosu, kullanıcının taslaktaki alanları düzeltmesi ve yapay zekâ fiyat öneremediğinde kullanıcıdan fiyat istenmesi.

## 4. State (davranışsal) · `states.py`

### Problem

Bir ilanın hangi işlemlere izin verdiği durumuna göre değişir. Kalıp olmadan her işlem metodu, dört durumun hepsi için ayrı `if` dalları içerirdi (4 işlem × 4 durum = 16 dal); yeni bir durum eklemek bütün metotları değiştirmeyi gerektirirdi.

### Çözüm

Durum bir metin değil, bir nesnedir. Her durum kendi sınıfıdır ve hangi işleme izin verdiğini kendisi bilir. `Listing` hiçbir karar vermez, her işlemi o anki durum nesnesine devreder.

| Durum | `publish()` | `reserve()` | `mark_sold()` | `cancel_reservation()` |
|---|---|---|---|---|
| Taslak | Aktif'e geçer | Hata | Hata | Hata |
| Aktif | Hata | Rezerve'ye geçer | Satıldı'ya geçer | Hata |
| Rezerve | Hata | Hata | Satıldı'ya geçer | Aktif'e döner |
| Satıldı | Hata | Hata | Hata | Hata |

| GoF rolü | Sınıf | Görevi |
|---|---|---|
| Context | `Listing` | Durumu tutar, işlemleri duruma devreder |
| State | `ListingState(ABC)` | Ortak arayüz ve varsayılan davranış |
| ConcreteState | `DraftState`, `ActiveState`, `ReservedState`, `SoldState` | Her biri kendi geçiş kuralını taşır |

```mermaid
stateDiagram-v2
    state "Taslak" as Draft
    state "Aktif" as Active
    state "Rezerve" as Reserved
    state "Satıldı" as Sold
    [*] --> Draft : build()
    Draft --> Active : publish()
    Active --> Reserved : reserve()
    Active --> Sold : mark_sold()
    Reserved --> Active : cancel_reservation()
    Reserved --> Sold : mark_sold()
    Sold --> [*]
```

```mermaid
classDiagram
    class Listing {
        -_state: ListingState
        +status: str
        +transition_to(state)
        +publish()
        +reserve()
        +mark_sold()
        +cancel_reservation()
    }
    class ListingState {
        <<abstract>>
        +name: str
        +publish(listing)
        +reserve(listing)
        +mark_sold(listing)
        +cancel_reservation(listing)
    }
    Listing o-- ListingState
    ListingState <|-- DraftState
    ListingState <|-- ActiveState
    ListingState <|-- ReservedState
    ListingState <|-- SoldState
```

### Tasarım kararları

- **Varsayılan davranış ata sınıfta.** GoF'taki gibi `ListingState` her işlem için varsayılan davranışı tanımlar: `InvalidTransitionError`. Her somut durum yalnızca izin verdiği işlemleri yeniden yazar; `SoldState` hiçbir işlem metodu içermez. Hata kodu bir kez yazılır.
- **Geçişi durum yapar.** Somut durum, işlemi kabul ettiğinde `listing.transition_to(YeniDurum())` çağırır. Kodda `if listing.status == ...` kontrolü yoktur.
- **Açık/Kapalı ilkesi.** Yeni bir durum eklemek için yeni bir sınıf yazılır; `Listing` sınıfının karar mantığında hiçbir değişiklik gerekmez.
- **Başarısız işlem durumu değiştirmez.** Testler, hata fırlatan her işlemden sonra ilanın eski durumunda kaldığını doğrular.
- **Hata mesajı Türkçe.** Mesaj API'nin 409 yanıtında kullanıcıya gösterildiği için işlem adları Türkçedir ("rezerve et").
- **Kalıcılıkla uyum.** `storage.py` yalnızca durumun adını kaydeder ve yüklerken adı ilgili durum sınıfına çevirir. Geçiş kuralları yalnızca `states.py` içindedir; diskten yüklenen satılmış bir ilan da rezerve edilemez.
- **Builder ile bağlantı.** Builder her ilanı `DraftState` ile üretir; ilan denetimden geçtikten sonra `publish()` ile aktif olur.

### Değerlendirilen alternatif

Durumu bir `Enum` ve izinli geçişleri bir sözlükte tutmak daha az sınıfla çalışır, ancak duruma özgü davranış (ileride örneğin "rezerve ilanda alıcıya hatırlatma") eklendiğinde mantık yine tek bir yerde `if` dallarına döner. State kalıbında her durumun davranışı kendi sınıfında kalır.

### Testler · `tests/test_states.py` (18 test), `tests/test_models.py`

Geçiş tablosunun 16 hücresinin her biri ayrı bir test olarak çalışır; ilan, gerçek geçişlerle istenen duruma getirilir. Ek olarak hata mesajı, arayüzün soyutluğu, `Listing`'in her işlemi duruma devretmesi ve ata sınıfın varsayılan davranışı sınanır.

## 5. Adapter (yapısal) · `ai.py`

### Problem

Yapay zekâ iki iş için kullanılır: fotoğraftan ilan taslağı üretmek ve ilan metnini yayından önce denetlemek. İki sağlayıcı desteklenir ve ikisi farklı biçimde çağrılır: OpenAI'da taslak için Chat Completions, denetim için ayrı bir Moderations API; Gemini'de ikisi için de `generate_content`. Uygulama bu farkları bilseydi iş mantığı sağlayıcı koşullarıyla dolar ve testler gerçek API'ye bağımlı olurdu.

### Çözüm

Uygulamanın beklediği arayüz (`AIService`) bir kez tanımlanır. Her sağlayıcı için bir Adapter, SDK istemcisini içinde tutar (nesne adaptörü, bileşim), çağrıyı SDK'nın diline çevirir ve yanıtı ortak tiplere (`ListingDraft`, `ModerationResult`) dönüştürür.

| GoF rolü | Sınıf | Görevi |
|---|---|---|
| Target | `AIService(ABC)` | `draft_listing(photo_bytes, mime_type)`, `moderate(text)` |
| Adaptee | `openai.OpenAI`, `google.genai.Client` | Dış kütüphanelerin kendi arayüzleri |
| Adapter | `OpenAIAdapter`, `GeminiAdapter` | Çağrıyı ve yanıtı çevirir |
| Client | `ListingService`, `AIModerationHandler` | Yalnızca `AIService` ile konuşur |
| (Test) | `FakeAIAdapter` | Ağa çıkmaz, sabit taslak döner, çağrıları kaydeder |

```mermaid
classDiagram
    class AIService {
        <<abstract>>
        +draft_listing(photo_bytes, mime_type) ListingDraft
        +moderate(text) ModerationResult
    }
    AIService <|-- OpenAIAdapter
    AIService <|-- GeminiAdapter
    AIService <|-- FakeAIAdapter
    OpenAIAdapter *-- OpenAI : SDK istemcisi
    GeminiAdapter *-- GeminiClient : SDK istemcisi
    ListingService ..> AIService
    AIModerationHandler ..> AIService
```

### Tasarım kararları

- **Ortak çeviri.** İki sağlayıcının yanıtı aynı `parse_draft()` ve `parse_moderation()` fonksiyonlarından geçer; tanınmayan kategori `diger`, okunamayan ya da negatif fiyat `0` olur. İki adaptör aynı kurallarla aynı çıktıyı üretir.
- **Güvenli taraf.** Denetim yanıtı okunamazsa ilan reddedilir; yapay zekâ hatası yüzünden uygunsuz bir ilanın yayınlanması yerine ilanın reddedilmesi tercih edilir.
- **İstemci dışarıdan verilir.** SDK istemcisi adaptörün kurucusuna parametre olarak verilir; testlerde aynı biçimde yanıt veren sahte istemciler kullanılır.
- **Yapılandırma ile seçim.** `create_ai_service()` sağlayıcıyı `.env` içindeki `NEARSWAP_AI_PROVIDER` değerine göre kurar; sağlayıcı değiştirmek kodda değişiklik gerektirmez. SDK'lar yalnızca ilgili sağlayıcı seçildiğinde içe aktarılır.
- **Düşük gecikme.** Gemini 3.8 Flash, düşünme düzeyi belirtilmezse "medium" düzeyde çalışır. Taslak çıkarma ve içerik denetimi derin akıl yürütme gerektirmediği için düzey `low` olarak verilir (`.env` içinde `NEARSWAP_GEMINI_THINKING` ile değiştirilebilir).
- **Geçici hatalara dayanıklılık.** Her deneme 20 saniyelik zaman aşımına sahiptir; sağlayıcının geçici hatalarında (429, 500, 502, 503, 504) istek 2 saniye sonra bir kez daha denenir. Hepsi başarısız olursa API 503 döner, sunucu çalışmaya devam eder.
- **Yedek model.** Gemini'nin ana modeli yoğunken (503) ya da yanıt vermezken `GeminiAdapter` aynı isteği sırayla yedek modellere (varsayılan `gemini-3.1-flash-lite`) gönderir. Bu geçiş Adapter'ın içinde kalır: `ListingService` ve denetim zinciri hangi modelin yanıt verdiğini bilmez. Hepsi başarısız olursa ana modelin hatası bildirilir.

### Neden başka bir kalıp değil

- **Facade değil:** Sorun bir alt sistemin karmaşıklığı değil, önceden belirlenmiş bir hedef arayüz ile ona uymayan iki hazır kütüphane arasındaki uyumsuzluk.
- **Strategy değil:** Asıl işi dış SDK'lar yapar; adaptörler algoritma değil çeviri içerir.

### Testler · `tests/test_ai.py` (42 test)

Her iki adaptör, sahte SDK istemcileriyle doğru isteği gönderdikleri ve yanıtı doğru çevirdikleri açısından sınanır; bozuk yanıtlar, kod bloğu içindeki JSON, okunamayan denetim yanıtı, sağlayıcı seçimi, eksik anahtar ile zaman aşımı ve yeniden deneme ayarları test edilir.

## 6. Chain of Responsibility (davranışsal) · `moderation.py`

### Problem

İlan yayına çıkmadan önce birden fazla içerik denetiminden geçmelidir: yasaklı kelime, makul fiyat ve yapay zekâ denetimi. Bu kontroller tek bir fonksiyonda yazılsaydı yeni bir kontrol eklemek o fonksiyonu değiştirmeyi gerektirir, sıralamayı değiştirmek zorlaşır ve kontroller ayrı ayrı test edilemezdi. Sıra da önemlidir: yapay zekâ denetimi zaman ve kota harcar; ucuz bir kontrol ilanı zaten reddediyorsa bu çağrı yapılmamalıdır.

### Çözüm

Her kontrol, `ModerationHandler`'dan türeyen ayrı bir halkadır. Her halka bir sonrakine referans tutar; ilanı ya reddeder ya da sonraki halkaya iletir. Varsayılan zinciri `build_default_chain()` kurar; `ListingService` yalnızca zincirin ilk halkasını bilir.

| GoF rolü | Sınıf | Görevi |
|---|---|---|
| Handler | `ModerationHandler(ABC)` | `set_next()`, `handle()`, `_pass_to_next()` |
| ConcreteHandler | `BannedWordsHandler` | Başlık ve açıklamada yasaklı kelime arar |
| ConcreteHandler | `PriceSanityHandler` | Fiyatın üst sınırı (varsayılan 50.000 TL) aşıp aşmadığını denetler |
| ConcreteHandler | `AIModerationHandler` | Metni `AIService.moderate()` ile yapay zekâya denetletir |
| Client | `ListingService` | İlanı zincirin ilk halkasına verir |

```mermaid
flowchart LR
    S["ListingService"] -->|handle| B["BannedWordsHandler"]
    B -->|geçti| P["PriceSanityHandler"]
    P -->|geçti| A["AIModerationHandler"]
    A -->|geçti| OK["publish()"]
    B -->|reddetti| R["422: ilan kaydedilmez"]
    P -->|reddetti| R
    A -->|reddetti| R
```

### Tasarım kararları

- **Ucuzdan pahalıya sıra.** Yerel kontroller önce, yapay zekâ en sonda çalışır; ucuz bir kontrol reddederse yapay zekâ hiç çağrılmaz. Bu davranış testlerle ölçülür.
- **Türkçe metin karşılaştırması.** Python'un `lower()` ve `casefold()` işlevleri "İ" ve "I" harflerini Türkçeye uygun çevirmez; karşılaştırma `turkish_lower()` ile yapılır, böylece "SİLAH" da yakalanır.
- **Kelime sınırı.** Yasaklı kelime yalnızca bütün kelime olarak aranır: "esrar" yasaklıyken "esrarengiz bir tablo" reddedilmez.
- **Kolay genişletme.** Yeni bir kontrol (örneğin açıklamada telefon numarası arayan bir halka) yeni bir alt sınıf yazılıp `set_next()` ile bağlanarak eklenir; mevcut halkalar değişmez.
- **Guardrail.** Zincir, büyük dil modeli uygulamalarındaki "guardrail" fikrinin GoF karşılığıdır: kural tabanlı kontroller ile yapay zekâ tabanlı kontrol aynı arayüzü paylaşır ve tek bir sıra hâlinde çalışır.

### Neden başka bir kalıp değil

- **Decorator değil:** Decorator davranış ekler ve çağrı her zaman içteki nesneye ulaşır; zincirde ise bir halka isteği durdurabilir.
- **Basit bir liste değil:** Kontroller bir döngüyle de çağrılabilirdi; zincirde isteği durdurup durdurmama kararını her halka kendisi verir, Client bu kararı bilmez.

### Testler · `tests/test_moderation.py` (16 test)

Zincir mekanizması (bağlama, iletme, ilk retle durma), her halkanın tek başına davranışı, Türkçe büyük harf, kelime sınırı, fiyat sınırının iki tarafı ve ucuz bir kontrol reddettiğinde yapay zekânın çağrılmadığı.

## 7. Kalıpların birlikte çalışması

Fotoğraftan ilan verme iki istekten oluşur ve dört kalıbın da içinden geçer. Fotoğraf seçildiğinde üretilen taslak sunucuda saklanır; "Yayınla"ya basıldığında yeniden üretilmez, kullanıcının düzeltmeleriyle birlikte Builder'a verilir. Böylece yapay zekâ bir ilan için iki kez çağrılır: bir kez taslak, bir kez denetim için.

```mermaid
sequenceDiagram
    participant U as Kullanıcı
    participant S as ListingService
    participant AI as AIService (Adapter)
    participant D as ListingDirector (Builder)
    participant C as Denetim zinciri
    participant L as Listing (State)
    U->>S: fotoğraf (POST /ai/draft)
    S->>AI: draft_listing(photo)
    AI-->>S: ListingDraft
    S-->>U: öneri + draft_id (taslak saklanır)
    U->>S: draft_id + düzeltmeler (POST /listings/from-draft)
    S->>D: from_ai_draft(draft, düzeltmeler)
    D-->>S: Listing (taslak)
    S->>C: handle(listing)
    C->>AI: moderate(text) (son halka)
    C-->>S: onaylandı
    S->>L: publish()
    L-->>S: aktif
```

Adapter iki yerde devreye girer: taslak üretirken ve zincirin son halkasında. `.env` içinde sağlayıcı değiştirildiğinde ne zincirde ne Builder'da tek satır değişir.

## 8. Hata yönetimi

| Durum | Kaynak | HTTP |
|---|---|---|
| Eksik ya da hatalı ilan | Builder (`ListingValidationError`) | 422, bütün sorunların listesi |
| İçerik denetimi reddi | Chain of Responsibility (`ModerationRejectedError`) | 422, sebep ve reddeden halka |
| Durumda izin verilmeyen işlem | State (`InvalidTransitionError`) | 409 |
| Bulunamayan ilan | `ListingNotFoundError` | 404 |
| Saklanan taslağın bulunamaması (sunucu yeniden başladı) | `DraftNotFoundError` | 404; arayüz fotoğrafı yeniden göndererek tek adımda yayınlar |
| Yapay zekâ servisine ulaşılamaması | Adapter (yeniden denemelerden sonra) | 503 |

Reddedilen bir ilan kaydedilmez; fotoğraftan ilan verilirken reddedilen ilanın fotoğrafı da silinir.

## 9. Test stratejisi

261 test, gerçek API'ye hiç istek atmadan çalışır; yapay zekâ gereken yerlerde `FakeAIAdapter` ya da sahte SDK istemcileri kullanılır.

| Dosya | Test | Kapsam |
|---|---|---|
| `test_builder.py` | 10 | Builder ve Director |
| `test_states.py` | 18 | Geçiş tablosunun tamamı |
| `test_models.py` | 11 | Arayüzlerin soyutluğu, Context'in devri, varsayılan durum davranışı |
| `test_ai.py` | 42 | İki adaptör, yanıt çevirme, sağlayıcı seçimi, yedek model |
| `test_factory.py` | 16 | Fabrikaların seçilmesi ve doğru uyarlayıcıyı kurması |
| `test_moderation.py` | 16 | Zincir ve halkalar |
| `test_template_method.py` | 20 | Şablon metot, kanca ve iletişim bilgisi denetimi |
| `test_commands.py` | 29 | Komutlar, geri alma, işlem geçmişi ve ilgili uç noktalar |
| `test_items.py` | 27 | Tek ürün, paket, iç içe paketler, döngü ve boş paket kontrolü |
| `test_bundle_listing.py` | 13 | Paket ilanın Builder ve Director ile kurulması |
| `test_bundle_api.py` | 25 | Paket ilan ucu, denetim zinciri, durum değişiklikleri ve kayıt |
| `test_storage.py` | 12 | Yeniden başlatma sonrası ilanlar, durumlar ve fotoğraflar |
| `test_api.py` | 22 | Uçtan uca HTTP akışları, hata kodları ve taslağın yeniden kullanılması |

Ek olarak mypy strict modunda hatasız geçer.

## 10. Factory Method (yaratımsal) · `factory.py`

### Problem

Her yapay zekâ sağlayıcısının kurulumu farklıdır: OpenAI ve Gemini farklı SDK'lar, farklı API anahtarları ve farklı zaman aşımı ve yeniden deneme ayarları kullanır; Gemini'de ayrıca düşünme düzeyi ve yedek modeller ayarlanır. Bu kurulumlar önceden `create_ai_service()` içinde tek bir `if/elif` zinciriyle yapılıyordu. Yeni bir sağlayıcı eklemek bu fonksiyonu değiştirmeyi gerektiriyordu ve fonksiyon büyüdükçe test etmek zorlaşıyordu.

### Çözüm

Her sağlayıcının kurulumu kendi fabrika sınıfına taşındı. Uygulama yalnızca `AIServiceFactory` arayüzünü bilir ve `create(env)` çağırır; hangi somut uyarlayıcının oluşturulacağına seçilen fabrika karar verir. `factory_for(provider)` `.env` içindeki `NEARSWAP_AI_PROVIDER` adına göre fabrikayı bulur. `create_ai_service()` dışarıdan aynı kaldığı için `api.py` ve mevcut testler değişmedi.

| Rol | Sınıf |
|---|---|
| Creator | `AIServiceFactory` (factory method: `create`) |
| ConcreteCreator | `FakeAIServiceFactory`, `OpenAIServiceFactory`, `GeminiServiceFactory` |
| Product | `AIService` |
| ConcreteProduct | `FakeAIAdapter`, `OpenAIAdapter`, `GeminiAdapter` |

```mermaid
classDiagram
    class AIServiceFactory {
        <<abstract>>
        +provider: str
        +create(env) AIService
    }
    AIServiceFactory <|-- FakeAIServiceFactory
    AIServiceFactory <|-- OpenAIServiceFactory
    AIServiceFactory <|-- GeminiServiceFactory
    FakeAIServiceFactory ..> FakeAIAdapter : oluşturur
    OpenAIServiceFactory ..> OpenAIAdapter : oluşturur
    GeminiServiceFactory ..> GeminiAdapter : oluşturur
```

### Tasarım kararları

- SDK'lar yalnızca ilgili fabrikanın `create()` metodu içinde içe aktarılır; testler ve `fake` sağlayıcı için `openai` ve `google-genai` paketlerinin kurulu olması gerekmez.
- Sağlayıcılar `DEFAULT_FACTORIES` tablosunda tutulur. Yeni bir sağlayıcı için yeni bir fabrika sınıfı yazılıp bu tabloya eklenir; mevcut fabrikalar değişmez (açık/kapalı ilkesi).
- Gemini'ye özgü ayarlar (`NEARSWAP_GEMINI_THINKING`, `NEARSWAP_GEMINI_FALLBACK_MODELS`) yalnızca `GeminiServiceFactory` içinde okunur.

### Adapter ile ilişkisi

Factory "hangi nesne oluşturulacak?" sorusunu, Adapter "oluşturulan nesne uygulamaya nasıl tek bir arayüz sunacak?" sorusunu çözer. Fabrikanın ürettiği her nesne bir Adapter'dır ve uygulama yalnızca `AIService` arayüzünü görür.

### Neden başka bir kalıp değil

- **Abstract Factory değil:** Her sağlayıcı tek bir ürün (`AIService`) üretir; birbiriyle uyumlu ürün aileleri yoktur.
- **Singleton değil:** Testler her seferinde farklı ayarlarla yeni bir servis oluşturur; tek bir örneğe zorlamak testleri zorlaştırırdı.

### Testler · `tests/test_factory.py` (16 test)

Fabrika arayüzünün soyutluğu, sağlayıcı adına göre doğru fabrikanın seçilmesi (büyük/küçük harf duyarsız), bilinmeyen sağlayıcıda geçerli adların listelenmesi, her fabrikanın doğru uyarlayıcıyı ve gereken anahtarı istemesi, Gemini ayarlarının okunması ve mevcut kodu değiştirmeden yeni bir sağlayıcının eklenebilmesi.

## 11. Command (davranışsal) · `commands.py`

### Problem

İlanı yayınlama, rezerve etme, satıldı olarak işaretleme ve rezervasyonu iptal etme doğrudan `Listing` üzerinde çağrılıyordu ve iz bırakmıyordu. Yanlışlıkla "Satıldı"ya basan bir satıcı bu işlemi geri alamıyordu; bir ilanın hangi işlemlerden geçtiği de tutulmuyordu.

### Çözüm

Her işlem, kendi geri alma bilgisini taşıyan bir komut nesnesine dönüştürüldü. `ListingService` işlemi doğrudan çağırmak yerine bir komut oluşturur ve `CommandHistory` ile çalıştırır. `CommandHistory` her ilan için ayrı bir geçmiş tutar; bu geçmiş hem son işlemi geri almak hem de işlem geçmişini göstermek için kullanılır.

| Rol | Sınıf |
|---|---|
| Command | `ListingCommand` (`name`, `execute`, `undo`) |
| ConcreteCommand | `PublishCommand`, `ReserveCommand`, `MarkSoldCommand`, `CancelReservationCommand` |
| Invoker | `CommandHistory` (`run`, `undo_last`, `entries`) |
| Receiver | `Listing` |
| Client | `ListingService` |

```mermaid
classDiagram
    class ListingCommand {
        <<abstract>>
        -_listing: Listing
        -_previous: ListingState
        +name: str
        +execute()
        +undo()
    }
    class CommandHistory {
        +run(command) HistoryEntry
        +undo_last(listing_id) HistoryEntry
        +entries(listing_id) tuple
    }
    class HistoryEntry {
        +command: ListingCommand
        +executed_at: datetime
    }
    ListingCommand <|-- PublishCommand
    ListingCommand <|-- ReserveCommand
    ListingCommand <|-- MarkSoldCommand
    ListingCommand <|-- CancelReservationCommand
    ListingCommand --> Listing : receiver
    CommandHistory o-- HistoryEntry
    HistoryEntry --> ListingCommand
    ListingService --> CommandHistory : run / undo_last
```

| Uç nokta | Ne yapar |
|---|---|
| `POST /listings/{id}/undo` | Son işlemi geri alır; geri alınan işlemin adını ve ilanın yeni halini döner. Geri alınacak işlem yoksa 409 |
| `GET /listings/{id}/history` | İşlem geçmişi: her kayıtta işlem adı ve zamanı |

Arayüzde her ilan kartında "Geri al" ve "Geçmiş" düğmeleri bulunur; "Ne oldu?" günlüğünde "Command" satırları görünür.

### Tasarım kararları

- **Geçiş kuralları State'te kalır.** Komut, `execute()` içinde işi ilana devreder (`listing.reserve()` gibi). İzin verilmeyen bir işlemde State yine `InvalidTransitionError` fırlatır ve komut geçmişe eklenmez.
- **Geri alma bilgisi komutun içindedir.** `execute()` asıl işlemi çağırmadan önce ilanın o anki durumunu saklar; `undo()` ilanı `transition_to()` ile bu duruma döndürür. Geri alma geçiş tablosunun bir parçası değildir (örneğin satılmış ilanı aktife döndüren bir işlem tabloda yoktur); bu yüzden bilerek doğrudan önceki duruma geçilir.
- **Geçmiş ilan başına tutulur.** Bir ilanda geri alma, başka bir ilanın geçmişini etkilemez. Her kayıtta işlem adı ve zaman damgası (`datetime.now(UTC)`) bulunur. Geri alınacak işlem yoksa `NothingToUndoError` fırlatılır ve API 409 döner.
- **Geri alınmış hal kaydedilir.** Geri almadan sonra ilan `JsonFileStore` ile diske yazılır; sunucu yeniden başlayınca ilan geri alınmış haliyle gelir. İşlem geçmişi yalnızca bellekte tutulur ve sunucu yeniden başlayınca sıfırlanır.

### State ile ilişkisi

State "bu durumda hangi işlem yapılabilir?" sorusunu, Command "yapılan işlem nasıl saklanır ve geri alınır?" sorusunu çözer. Komutlar `Listing`'in State kalıbıyla çalışan metotlarını çağırır; geçiş kurallarına dokunmaz.

### Neden başka bir kalıp değil

- **Strategy değil:** Strategy bir işin *nasıl* yapılacağını değiştirir; Command ise yapılacak işin kendisini nesneye dönüştürür, saklar ve geri alır.
- **Memento değil:** Memento yalnızca nesnenin durumunu saklar; Command ise yapılan işlemi ve onun nasıl geri alınacağını saklar.

### Testler · `tests/test_commands.py` (29 test)

Her komutun `execute()` ile ilanı doğru duruma geçirmesi ve `undo()` ile önceki duruma döndürmesi, izin verilmeyen işlemin geçmişe eklenmemesi, `undo_last` ile yalnızca son işlemin ve arka arkaya iki işlemin geri alınması, geri alınacak işlem yokken anlamlı hata, `ListingCommand`'ın doğrudan örneklenememesi, her ilanın ayrı geçmişi, geri alınmış halin diske yazılması ve `/undo`, `/history` uçlarının 409 ve 404 durumlarıyla birlikte çalışması.

## 12. Template Method (davranışsal) · `moderation.py`

### Problem

Chain of Responsibility'deki denetim halkalarının (`BannedWordsHandler`, `PriceSanityHandler`, `AIModerationHandler`) üçü de aynı adımları tekrar ediyordu: ilanı kontrol et, sorun varsa `ModerationResult.reject(...)` ile reddet, yoksa `_pass_to_next()` ile sonraki halkaya ilet. Yalnızca kontrolün kendisi değişiyordu. Yeni bir halka yazan kişi reddetme ya da iletme adımını unutursa zincir sessizce bozulabilirdi.

### Çözüm

Ortak akış `CheckingHandler` sınıfındaki `handle()` şablon metoduna taşındı ve `@final` ile işaretlendi; alt sınıflar bu akışı değiştiremez. Her halka yalnızca değişen adımı, yani `_find_problem(listing)` metodunu yazar: sorun varsa ret sebebini, yoksa `None` döner. `_checker_name()` ise kancadır (hook); ret sonucunda hangi denetimin reddettiği yazılır ve istenirse alt sınıf değiştirebilir.

Bu yapı sayesinde yeni bir özellik olarak **iletişim bilgisi denetimi** (`ContactInfoHandler`) yalnızca `_find_problem` yazılarak eklendi. İlan metninde telefon numarası (0532 123 45 67, +90 532 123 45 67 vb.) ya da e-posta adresi varsa ilan reddedilir; "1500 TL", "2023 model" gibi sayılar reddedilmez. Zincirdeki sıra: yasaklı kelime → iletişim bilgisi → fiyat → yapay zekâ.

| Rol | Sınıf |
|---|---|
| AbstractClass | `CheckingHandler` (şablon metot: `handle`, ilkel işlem: `_find_problem`, kanca: `_checker_name`) |
| ConcreteClass | `BannedWordsHandler`, `ContactInfoHandler`, `PriceSanityHandler`, `AIModerationHandler` |

```mermaid
classDiagram
    class ModerationHandler {
        <<abstract>>
        +set_next(handler)
        +handle(listing) ModerationResult
    }
    class CheckingHandler {
        <<abstract>>
        +handle(listing) ModerationResult «final, şablon metot»
        #_find_problem(listing) str|None «ilkel işlem»
        #_checker_name() str «kanca»
    }
    ModerationHandler <|-- CheckingHandler
    CheckingHandler <|-- BannedWordsHandler
    CheckingHandler <|-- ContactInfoHandler
    CheckingHandler <|-- PriceSanityHandler
    CheckingHandler <|-- AIModerationHandler
```

### Tasarım kararları

- `ModerationHandler` (Chain of Responsibility'nin Handler arayüzü) değiştirilmedi; şablon onun altına ayrı bir sınıf olarak eklendi. Böylece zincir mekanizması ile halkaların iç akışı ayrı sorumluluklar olarak kaldı.
- Mevcut halkaların davranışı ve ret mesajları değişmedi; eski testlerin hepsi değişmeden geçiyor.
- İletişim bilgisi denetimi yapay zekâdan önce çalışır; telefon numarası içeren ilan için API hiç çağrılmaz.

### Neden başka bir kalıp değil

- **Strategy değil:** Strategy'de değişen davranış ayrı bir nesneye konur ve çalışma anında bileşimle (composition) değiştirilir. Burada değişen adım alt sınıfta yazılır ve kalıtımla (inheritance) gelir; akışın kontrolü üst sınıftadır.
- **Chain of Responsibility'nin yerine değil:** Zincir "isteği hangi nesnenin işleyeceğini" belirler, şablon ise "her halkanın kendi içinde hangi adımları izleyeceğini". İkisi aynı sınıflarda birlikte çalışır.

### Testler · `tests/test_template_method.py` (20 test)

Şablon sınıfının soyutluğu, sorun bulunduğunda ret sebebi ve sınıf adıyla reddetme, sorun yokken sonraki halkaya iletme, ilk sorunda zincirin durması, kancanın ret sonucundaki adı değiştirebilmesi, somut halkaların `handle`'ı yeniden yazmadan yalnızca `_find_problem`'i doldurması, telefon ve e-posta biçimlerinin yakalanması, sıradan sayıların yanlışlıkla reddedilmemesi ve varsayılan zincirin sırası.

## 13. Composite (yapısal) · `items.py`

### Problem

Yurttan taşınan bir öğrenci çoğu zaman birçok eşyayı birlikte satmak ister: bir mutfak seti, bir masa ve sandalyesi gibi. Her ilan tek bir ürünü temsil ediyordu; birden fazla ürünü tek ilanda satmak mümkün değildi. Ürünleri tek tek ilan etmek hem satıcıyı yorar hem de "hepsi birlikte" pazarlığını imkânsız kılar.

### Çözüm

Bir ilanın sattığı şey artık tek bir ürün ya da bir paket olabilir. Paketin içinde ürünler ya da başka paketler bulunabilir; örneğin "Oda eşyaları" paketinin içinde "Mutfak seti" paketi. Tek ürün ve paket aynı `ListingItem` arayüzünü uygular. Paketin fiyatı, ürün sayısı ve açıklaması içindekilerden hesaplanır: paket bu işlemleri çocuklarına devreder ve sonuçları birleştirir. İstemci (Builder) tek ürünle paketi ayırt etmeden kullanır.

| Rol | Sınıf |
|---|---|
| Component | `ListingItem` (`name`, `price()`, `describe()`, `count()`, kanca: `find_problems()`) |
| Leaf | `SingleItem` |
| Composite | `ItemBundle` (`add()`, `remove()`, `children()`) |
| Client | `StandardListingBuilder`, `ListingService` |

```mermaid
classDiagram
    class ListingItem {
        <<abstract>>
        +name: str
        +parent: ItemBundle
        +price() Decimal
        +describe(depth) str
        +count() int
        +find_problems() list
    }
    class SingleItem {
        -_price: Decimal
    }
    class ItemBundle {
        -_children: list
        +add(item) ItemBundle
        +remove(item) ItemBundle
        +children() tuple
    }
    ListingItem <|-- SingleItem
    ListingItem <|-- ItemBundle
    ItemBundle o-- "0..*" ListingItem : içindekiler
    Listing --> ListingItem : item
    StandardListingBuilder ..> ListingItem : set_item
```

Örnek bir paketin `describe()` çıktısı, ilan açıklamasında içerik listesi olarak görünür:

```
- Oda eşyaları (5 ürün, 730 ₺)
  - Masa (300 ₺)
  - Sandalye (100 ₺)
  - Mutfak seti (3 ürün, 330 ₺)
    - Tava (120 ₺)
    - Tencere (150 ₺)
    - Bardak seti (60 ₺)
```

| Uç nokta | Ne yapar |
|---|---|
| `POST /listings/bundle` | Paket ilan verir. İstekte fiyat yoktur; her öğe ya fiyatı olan bir ürün ya da içinde öğeler olan bir pakettir. Yanıtta ilanın içindekiler ağaç olarak (`item`) döner |

### Tasarım kararları

- **Çocuk yönetimi yalnızca Composite'te.** `add`, `remove` ve `children` yalnızca `ItemBundle`'da bulunur; tek ürüne çocuk eklemek tip düzeyinde mümkün değildir (güvenlik öncelikli Composite). Ortak arayüzde yalnızca her öğe için anlamlı işlemler vardır.
- **Ağaç bozulamaz.** Bir paket kendi içine, kendisini zaten içeren bir pakete ya da herhangi bir derinlikte döngü oluşturacak şekilde eklenemez. Bir ürün aynı anda iki pakette bulunamaz; her öğe içinde bulunduğu paketi (`parent`) bilir. Hatalı bir ekleme paketi değiştirmez ve `InvalidItemError` fırlatır.
- **Fiyat saklanmaz, hesaplanır.** Paketin fiyatı her istendiğinde içindekilerden toplanır; bir iç pakete ürün eklendiğinde dış paketin fiyatı da kendiliğinden değişir. Fiyatlar `Decimal` ile toplanır, kuruş hatası olmaz.
- **Builder ile birlikte.** Paket ilan yine Builder ile kurulur: `set_item()` verildiğinde ilanın fiyatı paketten, başlığı (verilmemişse) paketin adından, açıklaması satıcının notu ve içerik listesinden oluşur. Paket ilana ayrıca fiyat girilemez. Boş paketler `find_problems()` kancasıyla adlarıyla bildirilir; bir paket en az iki ürün içermelidir. Bu sorunlar Builder'ın diğer doğrulama sorunlarıyla birlikte tek seferde döner.
- **Diğer kalıplarla birlikte.** İçerik listesi ilan açıklamasının parçası olduğu için denetim zinciri (Chain of Responsibility ve Template Method) iç paketlerdeki ürün adlarını da denetler; fiyat sınırı paketin toplamına uygulanır. Paket ilan diğer ilanlar gibi State kalıbıyla yönetilir ve Command ile geri alınabilir.
- **Kayıt.** Paket ağacı `listings.json` içinde iç içe saklanır; paketin fiyatı kaydedilmez, yüklenirken içindekilerden yeniden hesaplanır. Paket özelliğinden önce kaydedilmiş ilanlar değişmeden okunur, bozuk bir paket kaydı olan ilan atlanır.
- **İstek sınırları.** API, iç içe paketi en fazla 3 düzey ve bir paket ilandaki ürünleri en fazla 30 ile sınırlar; çok büyük istekler sunucuyu yormaz.

### Neden başka bir kalıp değil

- **Decorator değil:** Decorator da aynı arayüzü uygulayıp başka bir nesneyi sarar, ama tek bir nesneye davranış ekler. Composite ise birden çok parçayı bir bütün olarak gösterir ve parça-bütün ağacı kurar.
- **Builder'ın yerine değil:** Builder nesnenin adım adım nasıl oluşturulacağını çözer; Composite oluşturulan nesnenin yapısını tanımlar. İkisi birlikte çalışır: paket ilan Builder ile kurulur.

### Testler · `tests/test_items.py` (27 test), `tests/test_bundle_listing.py` (13 test), `tests/test_bundle_api.py` (25 test)

Ortak arayüzün soyutluğu ve tek ürünle paketin aynı arayüzle kullanılması, iç içe paketlerde fiyat ve ürün sayısı, kuruşlu fiyatların tam toplanması, ekleme ve çıkarmadan sonra fiyatın güncellenmesi, döngü ve aynı ürünün iki pakette olmasının engellenmesi, içerik listesinin girintisi ve boş paketlerin adlarıyla bildirilmesi. Builder tarafında fiyat, başlık ve açıklamanın paketten gelmesi, paket ilana fiyat girilememesi, en az iki ürün kuralı ve Director senaryosu. API tarafında isteğin paket ağacına çevrilmesi, hatalı isteklerin 422 ile reddedilmesi, paketin denetim zincirinden geçmesi, durum değişikliklerinde içeriğin korunması ve sunucu yeniden başladıktan sonra paketin geri gelmesi.
