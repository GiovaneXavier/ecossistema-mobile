# PLANO_INTEGRACAO_ANDROID.md

> Guia oficial de preparação dos 3 aplicativos Android (`Hugginn_mobile`, `Hugginn_mobile_qr_code`, `heimdall_NFC`) para acoplamento ao ecossistema corporativo. Escopo **exclusivamente Android** — backend Laravel e admin React estão fora deste documento.

---

## 0. Estado atual (resumo do diagnóstico)

| Repositório | Stack | Papel | Versões fixas |
|---|---|---|---|
| `Hugginn_mobile` | Kotlin + Compose + Hilt | Credencial NFC HCE | AGP 8.7.2 / Kotlin 2.0.21 / Hilt 2.52 |
| `Hugginn_mobile_qr_code` | Kotlin + Compose + Hilt | Credencial QR dinâmico | idem |
| `heimdall_NFC` | Kotlin + Compose + Hilt + Clean Arch + Room/SQLCipher + Retrofit | Leitor de portaria | idem |

**Pontos de dor centrais identificados:**

1. ~75% do código de `Hugginn_mobile` e `Hugginn_mobile_qr_code` é duplicado.
2. Apis de Base64 divergentes entre os dois apps Huginn.
3. Nonce com espaço de apenas 2^24.
4. `IsoDep.transceive()` sem timeout no Heimdall.
5. Hashes placeholder no certificate pinning do Heimdall.
6. `DEFAULT_PIN_HASH` hardcoded em BuildConfig do Heimdall.
7. Logs DEBUG do Heimdall vazam payload.
8. Biometria com fallback `DEVICE_CREDENTIAL` no Huginn.

---

## 1. Plano de Modularização — extração do módulo `:core-credential`

### 1.1 Objetivo

Eliminar a duplicação entre `Hugginn_mobile` (NFC) e `Hugginn_mobile_qr_code` (QR) extraindo o domínio, armazenamento, onboarding e UI compartilhada para um módulo Gradle Android Library reutilizável. Cada app passa a conter apenas: gerador de token específico, animação de saída específica e MainActivity própria.

### 1.2 Estrutura final dos repositórios

**Opção recomendada — monorepo Gradle:** mover os dois apps Huginn para um repositório único `huginn-mobile` com a seguinte estrutura:

```
huginn-mobile/
├── core-credential/         ← módulo Android Library (novo)
│   └── src/main/java/com/srbr/huginn/credential/
├── app-nfc/                 ← app Hugginn NFC
└── app-qr/                  ← app Hugginn QR
```

Se manter os repositórios separados for um requisito político, então `:core-credential` vai como **artefato Maven local** (Maven Local ou GitHub Packages) e cada app o consome como dependência versionada. **Recomenda-se monorepo** para velocidade e atomicidade das mudanças.

### 1.3 Inventário do que migra para `:core-credential`

**Pacote `com.srbr.huginn.credential.security` (núcleo de segurança):**

| Arquivo origem | Destino em `:core-credential` | Observação |
|---|---|---|
| `core/security/HuginnCard.kt` | `security/HuginnCard.kt` | 100% idêntico nos dois apps |
| `core/security/DeviceIdentity.kt` | `security/DeviceIdentity.kt` | 100% idêntico |
| `core/security/QRValidator.kt` | `security/QRValidator.kt` | 100% idêntico — usa chave injetada |
| (novo) | `security/HmacUtils.kt` | Consolida geração/verificação HMAC (ver §2.1) |
| (novo) | `security/Base64UrlCodec.kt` | Wrapper único sobre `java.util.Base64` (ver §2.1) |
| (novo) | `security/NonceGenerator.kt` | Gera nonce 64-bit padronizado (ver §2.2) |
| (novo) | `security/TokenPayload.kt` | Data class do payload canônico `deviceId\|empId\|sysId\|ts\|nonce` |
| (novo) | `security/TokenGenerator.kt` | **Interface** — implementação `Nfc...` e `Qr...` ficam nos apps |

**Pacote `com.srbr.huginn.credential.storage`:**

| Arquivo origem | Destino |
|---|---|
| `core/storage/CardStorage.kt` | `storage/CardStorage.kt` |
| `core/storage/CardRepository.kt` | `storage/CardRepository.kt` |

**Pacote `com.srbr.huginn.credential.onboarding`:**

| Arquivo origem | Destino |
|---|---|
| `feature/onboarding/OnboardingViewModel.kt` | `onboarding/OnboardingViewModel.kt` |
| `feature/onboarding/OnboardingScreen.kt` | `onboarding/OnboardingScreen.kt` |

**Pacote `com.srbr.huginn.credential.ui`:**

| Arquivo origem | Destino |
|---|---|
| `ui/components/HuginnCardComposable.kt` | `ui/HuginnCardComposable.kt` |
| `ui/theme/Theme.kt` | `ui/theme/Theme.kt` |
| `ui/theme/Color.kt`, `Type.kt` | `ui/theme/` |

**Pacote `com.srbr.huginn.credential.di`:**

| Arquivo origem | Destino |
|---|---|
| Trechos compartilhados de `di/AppModule.kt` | `di/CoreCredentialModule.kt` (Hilt `@Module` instalado em `SingletonComponent`) |

**O que NÃO vai para o módulo (fica em cada app):**

- `MainActivity.kt` — diferenças em registro NFC HCE vs setup de Camera
- `HuginnApp.kt` — `@HiltAndroidApp` precisa estar no application module
- `NavGraph.kt` — rota final diverge no destino "card"
- `feature/card/CardViewModel.kt` — diferente: NFC autoriza HCE, QR gera `qrToken`. **Mas:** ver §1.4 — extrair `BaseCardViewModel` com lógica comum e deixar 1 método abstrato.
- `feature/card/CardScreen.kt` — diferença pequena (animação). Padrão: extrair `CardScreenScaffold` no módulo aceitando um slot composable para a animação.
- `core/security/NfcTokenGenerator.kt` — fica em `app-nfc`
- `core/security/QrTokenGenerator.kt` — fica em `app-qr`
- `core/security/HuginnHCEService.kt` — fica em `app-nfc`
- `ui/components/NfcRippleComposable.kt` — fica em `app-nfc`
- `ui/components/QrCodeComposable.kt` — fica em `app-qr`
- `app/src/main/AndroidManifest.xml` — atividades + apduservice.xml ficam em cada app

### 1.4 Estratégia para `CardViewModel` e `CardScreen`

**Padrão template + slot:**

```
:core-credential
   └─ BaseCardViewModel (abstract)
        ├─ countdown logic (idêntica)
        ├─ auto-lock onAppBackground (idêntica)
        ├─ biometric unlock entry point (idêntica)
        └─ abstract fun onUnlocked(card: HuginnCard) ←  app implementa

   └─ CardScreenScaffold (composable)
        ├─ recebe slot @Composable () -> Unit para a animação
        └─ recebe slot @Composable (HuginnCard) -> Unit para o card 3D
```

Cada app:
- `app-nfc/CardViewModel` herda `BaseCardViewModel`, implementa `onUnlocked` → autoriza `HuginnHCEService`.
- `app-qr/CardViewModel` herda `BaseCardViewModel`, implementa `onUnlocked` → gera `qrToken` via `QrTokenGenerator`.
- `app-nfc/CardScreen` usa `CardScreenScaffold` passando `NfcRippleComposable` no slot.
- `app-qr/CardScreen` usa `CardScreenScaffold` passando `QrCodeComposable` no slot.

### 1.5 Dependências do módulo `:core-credential`

`core-credential/build.gradle.kts`:

```kotlin
plugins {
    alias(libs.plugins.android.library)
    alias(libs.plugins.kotlin.android)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.kapt)
    alias(libs.plugins.hilt)
}

dependencies {
    // Compose BOM
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.runtime)
    implementation(libs.androidx.lifecycle.runtime.compose) // 2.7.0 — não atualizar (ver CLAUDE.md)

    // Hilt
    implementation(libs.hilt.android)
    kapt(libs.hilt.compiler) // hilt-android-compiler — NÃO hilt-compiler

    // Storage encriptado
    implementation(libs.androidx.security.crypto) // EncryptedSharedPreferences

    // Câmera + ML Kit (onboarding)
    implementation(libs.androidx.camera.core)
    implementation(libs.androidx.camera.lifecycle)
    implementation(libs.androidx.camera.view)
    implementation(libs.mlkit.barcode.scanning)

    // Coroutines
    implementation(libs.kotlinx.coroutines.android)

    // Testes
    testImplementation(libs.junit)
    testImplementation(libs.mockk)
    testImplementation(libs.turbine)
    testImplementation(libs.kotlinx.coroutines.test)
    testImplementation(libs.robolectric) // para CardStorage
}
```

Cada app remove essas dependências do seu `app/build.gradle` (passam a vir via `implementation(project(":core-credential"))`).

### 1.6 Configuração de chaves HMAC

O módulo `:core-credential` **não** lê `BuildConfig` diretamente. Cada app injeta as chaves via Hilt no boot:

```kotlin
// app-nfc/di/AppModule.kt
@Provides @QrHmacKey
fun provideQrHmacKey(): String = BuildConfig.QR_HMAC_KEY

@Provides @TokenHmacKey
fun provideTokenHmacKey(): String = BuildConfig.TOKEN_HMAC_KEY
```

O módulo declara as qualifier annotations `@QrHmacKey` e `@TokenHmacKey` e o `QRValidator`/`HmacUtils` recebem por construtor. Isso elimina BuildConfig leakage e facilita testes.

### 1.7 Passo a passo da migração

| # | Ação | Quem |
|---|---|---|
| 1 | Criar repositório `huginn-mobile` (ou pasta no monorepo) com `settings.gradle.kts` incluindo `:core-credential`, `:app-nfc`, `:app-qr` | manual |
| 2 | Mover `Hugginn_mobile_qr_code/app` → `huginn-mobile/app-qr` e `Hugginn_mobile/app` → `huginn-mobile/app-nfc` preservando histórico (`git mv` ou subtree) | manual |
| 3 | Criar `core-credential/` com `build.gradle.kts` de §1.5 | dev |
| 4 | Migrar **classes 100% idênticas** primeiro: `HuginnCard`, `DeviceIdentity`, `QRValidator`, `CardStorage`, `CardRepository`. Compilar o módulo. | dev |
| 5 | Criar `HmacUtils`, `Base64UrlCodec`, `NonceGenerator` (ver §2). Migrar `QRValidator` para usar `Base64UrlCodec`. | dev |
| 6 | Migrar `OnboardingViewModel` + `OnboardingScreen` | dev |
| 7 | Migrar `HuginnCardComposable` + `ui/theme/` | dev |
| 8 | Criar `BaseCardViewModel` + `CardScreenScaffold` e refatorar cada app para herdar/usar | dev |
| 9 | Cada app remove arquivos duplicados, passa a depender do módulo, ajusta imports | dev |
| 10 | Rodar `./gradlew :core-credential:test` + `./gradlew :app-nfc:assembleDebug` + `./gradlew :app-qr:assembleDebug` | CI |
| 11 | Smoke test manual em ambos os apps (onboarding → biometria → card) | QA |

### 1.8 Critérios de aceitação

- Compilação dos dois apps sem regressão.
- Cobertura ≥ paridade com hoje (testes movidos para `:core-credential/src/test/`).
- Zero classes duplicadas entre `app-nfc` e `app-qr` (varredura por hash de arquivo).
- Apenas estes arquivos permanecem únicos por app: `MainActivity`, `HuginnApp`, `NavGraph`, `CardViewModel` (template), `CardScreen` (slot), `TokenGenerator` específico, animação específica, `HuginnHCEService` (só NFC), AndroidManifest + apduservice (só NFC).

---

## 2. Padronização e Resiliência

### 2.1 Tokens e Criptografia — unificação

#### Problema 1 — Base64 inconsistente

| Repositório | Implementação atual |
|---|---|
| `Hugginn_mobile/.../NfcTokenGenerator.kt` | `android.util.Base64.encodeToString(bytes, URL_SAFE or NO_WRAP or NO_PADDING)` |
| `Hugginn_mobile_qr_code/.../QrTokenGenerator.kt` | `java.util.Base64.getUrlEncoder().withoutPadding().encodeToString(bytes)` |
| `heimdall_NFC/.../HmacValidator.kt` | `java.util.Base64.getUrlDecoder()` com re-padding manual |

**Padrão a adotar:** `java.util.Base64` (URL-safe, sem padding) em todos os três apps. Encapsular em uma única classe:

```kotlin
// core-credential/security/Base64UrlCodec.kt
object Base64UrlCodec {
    private val encoder = java.util.Base64.getUrlEncoder().withoutPadding()
    private val decoder = java.util.Base64.getUrlDecoder()

    fun encode(bytes: ByteArray): String = encoder.encodeToString(bytes)

    fun decode(s: String): ByteArray {
        require(s.length in 1..512) { "Base64url length out of range" }
        require(!s.contains('=')) { "Base64url must not contain padding" }
        return decoder.decode(s)
    }
}
```

**Razões:**
- `java.util.Base64` está disponível desde Android 8 (minSdk 26 do projeto).
- Funciona em testes JVM puros (sem Robolectric).
- A regra `require(!s.contains('='))` força ambos os lados (Android e backend) a falharem cedo se algum dia uma implementação acidentalmente reintroduzir padding.

**Refatorações necessárias:**
- `NfcTokenGenerator.kt:33-35` → trocar por `Base64UrlCodec.encode(...)`.
- `QrTokenGenerator.kt:42-43` → trocar por `Base64UrlCodec.encode(...)`.
- `Heimdall HmacValidator.kt:44-59` → remover o re-padding silencioso. Passar a usar `Base64UrlCodec.decode(...)` e propagar exceção se vier com padding.

#### Problema 2 — Verificação HMAC unificada

Centralizar em `core-credential` para os apps Huginn e fazer um clone exato em `heimdall_NFC` (Heimdall mantém seu próprio módulo `:core/crypto` por ser Clean Arch, mas adota o **mesmo algoritmo, mesma ordem de campos e mesmo encoding**):

```kotlin
object HmacUtils {
    fun sign(payload: String, keyUtf8: String): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(keyUtf8.toByteArray(Charsets.UTF_8), "HmacSHA256"))
        return Base64UrlCodec.encode(mac.doFinal(payload.toByteArray(Charsets.UTF_8)))
    }

    fun verify(payload: String, signature: String, keyUtf8: String): Boolean {
        val expected = sign(payload, keyUtf8).toByteArray(Charsets.US_ASCII)
        val received = signature.toByteArray(Charsets.US_ASCII)
        return MessageDigest.isEqual(expected, received)
    }
}
```

Pontos críticos:
- Comparação em `US_ASCII` (Base64url é subset) garante igualdade byte-a-byte.
- `MessageDigest.isEqual` é timing-safe.

#### Problema 3 — Geração de nonce padronizada

Atual: `SecureRandom().nextLong() and 0xFFFFFFL` (24 bits ≈ 16M valores).

Novo padrão:

```kotlin
// core-credential/security/NonceGenerator.kt
class NonceGenerator(private val random: SecureRandom = SecureRandom()) {
    fun generate(): String {
        val bytes = ByteArray(8) // 64 bits
        random.nextBytes(bytes)
        return Base64UrlCodec.encode(bytes) // 11 chars URL-safe
    }
}
```

- 64 bits ≈ 1.8×10^19 valores — colisão prática impossível dentro da janela anti-replay.
- `Base64UrlCodec.encode(8 bytes)` produz string de 11 caracteres — cabe sem expandir colunas do backend (que aceita até 20).
- Refatorar `NfcTokenGenerator`, `QrTokenGenerator` e qualquer ponto que gere nonce para usar essa classe (injetada via Hilt).

**Atenção à coordenação com o ecossistema corporativo:** o backend já em produção precisa aceitar nonces de 11 chars Base64url. Validar antes do release que a coluna `nonce` é `VARCHAR ≥ 20` e que a regra de validação no lado servidor aceita o formato. Se houver regex `^[0-9a-f]{6}$` em algum lugar, ela precisa ser relaxada **antes** do release do Android.

#### Problema 4 — Formato canônico do payload

Confirmado idêntico hoje entre Odin, Huginn (ambos) e Heimdall:

```
version|mode|issued_at|expires_at|nonce|employee.id|employee.name|card.system
```

Para o token dinâmico:

```
deviceId|employeeId|systemId|timestamp_unix|nonce
```

Centralizar a montagem em `TokenPayload.kt`:

```kotlin
data class TokenPayload(
    val deviceId: String,
    val employeeId: String,
    val systemId: String,
    val timestampSec: Long,
    val nonce: String
) {
    fun canonical(): String = "$deviceId|$employeeId|$systemId|$timestampSec|$nonce"
}
```

Tanto `NfcTokenGenerator` quanto `QrTokenGenerator` passam a usar `TokenPayload`. Elimina-se o risco de uma ponta mudar a ordem dos campos sem que a outra perceba.

#### Problema 5 — Fixtures de teste cross-platform

Criar `:core-credential/src/test/resources/test-vectors.json` com pares `(payload canônico, chave, assinatura esperada)`. Adicionar `HmacUtilsTest` que percorre todas as fixtures. Distribuir o mesmo arquivo para o time backend e para o Heimdall, para garantir paridade absoluta nas três pontas.

### 2.2 NFC — `IsoDep.transceive()` resiliente

#### Problema
`heimdall_NFC/.../NfcReaderHelper.kt:36` chama `isoDep.transceive(...)` sem timeout. Em tag NFC defeituosa ou ataque de "slow read", a chamada bloqueia a thread indefinidamente.

#### Solução

**Configurar timeout do `IsoDep` antes da transação:**

```kotlin
private const val ISO_DEP_TIMEOUT_MS = 2_000 // 2s — varia por dispositivo

suspend fun readToken(tag: Tag): NfcReadResult = withContext(Dispatchers.IO) {
    val isoDep = IsoDep.get(tag) ?: return@withContext NfcReadResult.NotIsoDep
    try {
        isoDep.timeout = ISO_DEP_TIMEOUT_MS
        isoDep.connect()
        withTimeout(ISO_DEP_TIMEOUT_MS.toLong() + 500) {
            val response = isoDep.transceive(SELECT_APDU)
            parseResponse(response)
        }
    } catch (tle: TagLostException) {
        NfcReadResult.TagLost
    } catch (toe: TimeoutCancellationException) {
        NfcReadResult.Timeout
    } catch (ioe: IOException) {
        NfcReadResult.IoError(ioe.message ?: "")
    } finally {
        runCatching { isoDep.close() }
    }
}
```

Pontos:
- `isoDep.timeout` é o timeout em nível de driver NFC.
- `withTimeout` em coroutine cobre o caso de o driver não respeitar o timeout (alguns OEMs).
- `finally` garante `close()` mesmo em exceção — corrige resource leak.
- Resultados explícitos via sealed class permitem UI dar feedback ao porteiro.

Adicionar testes em `NfcReaderHelperTest` cobrindo: tag perdida, timeout, IOException, SW_OK ausente.

### 2.3 Outros itens de resiliência

| Item | Onde | Ação |
|---|---|---|
| Captura local de campo `@Volatile` | `HuginnHCEService` (já feito) e `ReaderViewModel` | Verificar todos os pontos com múltiplos reads do mesmo volatile — capturar em `val` local |
| `WorkManager` `audit-sync` | `heimdall_NFC/data/sync/AuditSyncWorker.kt` | Confirmar `BackoffPolicy.EXPONENTIAL`, `setConstraints` com `NetworkType.CONNECTED`, e que payload inclui `client_event_id` único para idempotência no servidor |
| Room migrations | `heimdall_NFC/data/db/` | Garantir `Migration` declarado para cada bump de versão. Nunca usar `fallbackToDestructiveMigration` em release. |
| Camera lifecycle | `Hugginn_mobile`/`qr_code/OnboardingScreen.kt` (será no `:core-credential`) | Confirmar `ProcessCameraProvider.unbindAll()` no `DisposableEffect.onDispose` |

---

## 3. Checklist de Segurança Mobile (Pre-Release)

> Itens marcados ✋ **bloqueiam o release** se não corrigidos.

### 3.1 Certificate Pinning — Heimdall

- [ ] ✋ **Substituir hashes placeholder** em `heimdall_NFC/app/src/main/res/xml/network_security_config.xml:30-35`.
  - Hoje: `AAAA...` e `BBBB...`.
  - Substituir pelos hashes SHA-256 reais da cadeia de certificados do gateway corporativo (folha + intermediário/backup).
  - Procedimento: pedir ao time de infra o cert do `heimdall.corp.internal/`, rodar `openssl x509 -in cert.pem -pubkey -noout | openssl rsa -pubin -outform DER | openssl dgst -sha256 -binary | openssl enc -base64`, copiar resultado para o XML.
  - Manter **dois** pins (atual + backup) para sobreviver à rotação de certificado.
- [ ] Validar que `<base-config cleartextTrafficPermitted="false">` está presente.
- [ ] Validar que `HEIMDALL_BASE_URL` em release **não** contém `http://` ou IP interno sem TLS.

### 3.2 PIN — Heimdall

- [ ] ✋ **Remover `DEFAULT_PIN_HASH` hardcoded** em `heimdall_NFC/app/build.gradle.kts:29-32`.
  - Hoje existe fallback para o PIN `123456` (hash SHA-256 conhecido).
  - Alterar para: build de release **falha** se `HEIMDALL_DEFAULT_PIN_HASH` não estiver em `local.properties`/secret manager:

    ```kotlin
    val pinHash: String = providers
        .gradleProperty("HEIMDALL_DEFAULT_PIN_HASH")
        .orElse(providers.environmentVariable("HEIMDALL_DEFAULT_PIN_HASH"))
        .orNull
        ?: if (buildType == "release") error("HEIMDALL_DEFAULT_PIN_HASH é obrigatório em release")
        else "DEV_ONLY_FALLBACK_NEVER_RELEASE"
    ```
- [ ] Forçar troca de PIN no primeiro setup (já existe no fluxo — confirmar que não é pulável).
- [ ] Confirmar que o PIN persistido é `SHA-256(salt || PIN)` com salt de 16 bytes aleatórios — nunca SHA-256 puro.

### 3.3 Chaves HMAC

- [ ] ✋ **Remover fallbacks de chave em todos os 3 apps:**
  - `Hugginn_mobile/app/build.gradle:22-25`: `'SRBR_HUGINN_ODIN_SECRET_2024'` / `'SRBR_HEIMDALL_TOKEN_SECRET_2024'`
  - `Hugginn_mobile_qr_code/app/build.gradle:22-25`: idem
  - `heimdall_NFC/app/build.gradle.kts:24-32`: `HEIMDALL_TOKEN_HMAC_KEY` default
  - Padrão: build de release falha sem a variável; build de debug usa valor `DEV_ONLY_*` claramente marcado.
- [ ] Documentar formalmente em `:core-credential/README.md` a matriz: "qual chave assina o quê, e quem precisa conhecê-la":

  | Chave | Quem assina | Quem verifica | Onde fica |
  |---|---|---|---|
  | `QR_HMAC_KEY` | Odin Admin | Huginn (NFC + QR) | Secret manager corporativo |
  | `TOKEN_HMAC_KEY` | Huginn (NFC + QR) | Heimdall + Backend | Secret manager corporativo |

- [ ] Plano de rotação: incluir campo `kid` (key id) no payload do QR e do token; permitir backend manter chaves N e N-1 durante janela de rollover.

### 3.4 Logs e PII

- [ ] ✋ **Remover/mascarar `buildDebugInfo()`** em `heimdall_NFC/.../NfcReaderHelper.kt:46-71`.
  - Em build release: nunca logar payload ou hex bruto.
  - Em build debug: mascarar `employeeId` (ex.: `EMP***`).
- [ ] `OkHttpLoggingInterceptor` apenas em debug, com `Level.NONE` em release. Verificar `heimdall_NFC/.../NetworkModule.kt:35-50` — hoje já redige `Authorization` e `X-Hmac-Signature` mas ainda expõe URL e status; em release deve ser desligado.
- [ ] Pesquisar e remover todos os `Log.d`/`Log.i` que recebem payload de token, credencial ou nome de funcionário nos 3 apps.
- [ ] Habilitar regra `Timber.plant(Timber.DebugTree())` somente em `BuildConfig.DEBUG` — se Timber não estiver em uso, considerar adotá-lo para um único ponto de controle.

### 3.5 Biometria — Huginn

- [ ] ✋ **Substituir `BIOMETRIC_STRONG or DEVICE_CREDENTIAL`** por `BIOMETRIC_STRONG` puro em `Hugginn_mobile/.../MainActivity.kt:13` e `Hugginn_mobile_qr_code/.../MainActivity.kt` correspondente.
  - Confirmar que a UX trata o caso de "dispositivo sem biometria forte cadastrada" com mensagem clara — não permitir fallback para padrão/PIN do device.
- [ ] Considerar `setUserAuthenticationRequired(true)` no `MasterKey` (`androidx.security.crypto`) para que a chave do `EncryptedSharedPreferences` exija biometria a cada leitura. Avaliar impacto na UX antes.

### 3.6 NFC HCE — Huginn

- [ ] Confirmar `requireDeviceUnlock="true"` em `Hugginn_mobile/app/src/main/res/xml/apduservice.xml`. ✅ (já presente).
- [ ] Confirmar que todos os campos do `companion object` de `HuginnHCEService` são `@Volatile`. ✅
- [ ] Adicionar log de auditoria local (em `CardStorage`) de cada vez que o HCE responder a uma transação — útil para resolver disputas no campo.

### 3.7 FLAG_SECURE

- [ ] Verificar `window.setFlags(FLAG_SECURE, FLAG_SECURE)` em todas as `Activity` dos 3 apps (Huginn ✅, Heimdall ✅). Reforçar: se uma nova Activity for adicionada, hook obrigatório.
- [ ] Adicionar lint custom ou checagem de CI que falhe se uma `Activity` não chamar `FLAG_SECURE`.

### 3.8 ProGuard/R8

- [ ] Auditar `proguard-rules.pro` nos 3 apps:
  - `Hugginn_mobile`: confirmar `keep class com.srbr.huginn.core.security.HuginnHCEService` (HCE precisa do nome).
  - `heimdall_NFC`: confirmar regras Hilt + Room + Retrofit + Kotlinx Serialization.
- [ ] Habilitar `isMinifyEnabled = true` e `isShrinkResources = true` no build type release dos 3 apps. Validar com smoke test que nada quebra (Hilt/serialization frequentemente quebram silenciosamente).

### 3.9 Network e cleartext

- [ ] `android:usesCleartextTraffic="false"` no `<application>` dos 3 manifests.
- [ ] `HEIMDALL_BASE_URL` em release: domínio fechado, com TLS válido e cert pinning ativo.

### 3.10 Anti-tamper / Build hardening

- [ ] Habilitar `android:debuggable="false"` em release (default, mas confirmar).
- [ ] Habilitar `android:allowBackup="false"` para evitar `adb backup` exfiltrar `EncryptedSharedPreferences`.
- [ ] Considerar `android:extractNativeLibs="false"` (Heimdall usa SQLCipher native).
- [ ] Considerar Play Integrity API antes da publicação (se distribuição corporativa permitir).

### 3.11 Verificação end-to-end antes do release

```bash
# 1. Modularização
./gradlew :core-credential:testDebugUnitTest
./gradlew :app-nfc:assembleRelease :app-qr:assembleRelease
./gradlew :heimdall_NFC:app:assembleRelease

# 2. Lint + análise estática
./gradlew lint
./gradlew detekt   # se Detekt for adicionado

# 3. Tamanho de APK (regression)
./gradlew :app-nfc:bundleRelease
./gradlew :app-qr:bundleRelease

# 4. Suite cross-platform
./gradlew :core-credential:test --tests "*CrossPlatformVector*"

# 5. Smoke manual em devices reais
#    - Huginn NFC: onboarding via QR do Odin → biometria → aproximar do leitor Heimdall
#    - Huginn QR: onboarding via QR do Odin → biometria → câmera do Heimdall lê QR
#    - Heimdall: NFC e QR, com tag boa, tag ruim, tag expirada, tag de outro sistema
```

---

## 4. Ordem de execução recomendada

| Fase | Itens | Por quê primeiro |
|---|---|---|
| **Fase 1 — Modularização** | §1 inteira | Toda mudança posterior fica 2x mais barata. Bug fix entra em 1 lugar, não 2. |
| **Fase 2 — Padronização** | §2.1 (Base64, HMAC, nonce, payload, fixtures) + §2.2 (IsoDep timeout) | Garante contrato estável com o backend corporativo antes da homologação. |
| **Fase 3 — Hardening** | §3.1, §3.2, §3.3 (secrets), §3.5 (biometria), §3.4 (logs) | Bloqueios de release. Resolver em paralelo com a Fase 2. |
| **Fase 4 — Polimento** | §3.7–§3.10 | Pode acontecer durante a homologação corporativa. |

---

## 5. Próximo passo

Aguardo autorização para iniciar a **Fase 1 — Modularização** (criação do módulo `:core-credential` e migração das classes 100% idênticas, conforme §1.7 passos 1–4). Nenhum arquivo de código foi modificado até aqui.
