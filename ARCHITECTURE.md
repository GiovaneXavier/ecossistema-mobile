# ARCHITECTURE.md — Arquitetura do Ecossistema Android

> Visão geral da arquitetura dos 3 apps Android, do módulo compartilhado `:core-credential` e do design system unificado.
> Para o contrato de comunicação ver [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md); para build/CI ver [BUILD_CICD.md](BUILD_CICD.md).
> Última revisão: 2026-05-29.

---

## 1. Mapa do ecossistema

```
                         assina QR cadastro (QR_HMAC_KEY)
   ┌───────────────┐    ┌───────────────────────────────────────────────┐
   │  Odin Admin   │───▶│                                                 │
   │  (web/admin)  │    ▼                                                 │
   └───────────────┘  ┌──────────────────────┐   ┌──────────────────────┐│
                      │ Hugginn_mobile (NFC)  │   │ Hugginn_mobile_qr_code││
                      │ credencial via HCE    │   │ credencial via QR din.││
                      └───────────┬───────────┘   └───────────┬──────────┘│
                                  │ depend(mavenLocal)         │           │
                                  ▼                            ▼           │
                            ┌─────────────────────────────────────┐       │
                            │  :core-credential  (huginn-core-...) │       │
                            │  domínio · storage · onboarding · UI │       │
                            └─────────────────────────────────────┘       │
                                  │ token dinâmico (TOKEN_HMAC_KEY)        │
                                  ▼                                        │
                            ┌──────────────┐   POST /validate  ┌──────────▼─┐
                            │  heimdall_NFC │ ─────────────────▶│  Backend   │
                            │  (portaria)   │   /audit-sync     │  REST      │
                            └──────────────┘                    └────────────┘
```

| Repositório | Papel | Stack | Pacote raiz |
|---|---|---|---|
| `Hugginn_mobile` | Credencial **NFC HCE** | Kotlin + Compose + Hilt + MVVM | `com.srbr.huginn` |
| `Hugginn_mobile_qr_code` | Credencial **QR dinâmico** | idem | `com.srbr.huginn` (`applicationId .qr`) |
| `huginn-core-credential` | Módulo Android Library compartilhado | Compose + Hilt (lib) | `com.srbr.huginn.credential` |
| `heimdall_NFC` | **Leitor de portaria** (NFC + QR) | Clean Arch + MVVM + Hilt + Room/SQLCipher + Retrofit | `br.com.corp.heimdall` |

Versões fixas idênticas: **AGP 8.7.2 · Kotlin 2.0.21 · Hilt 2.52 · kotlin-compose 2.0.21 · JDK 17**.

---

## 2. Módulo compartilhado `:core-credential`

### 2.1 Distribuição

O módulo vive no repositório **separado** `huginn-core-credential` e é publicado como artefato Maven:

- Coordenada: **`com.srbr.huginn:credential:0.3.0-SNAPSHOT`**
- Publicado em **`mavenLocal`** via `maven-publish` (`publishToMavenLocal`, com `withSourcesJar()`).
- Consumido pelos dois apps Huginn: `implementation 'com.srbr.huginn:credential:0.3.0-SNAPSHOT'`.

> Optou-se por **repos separados + artefato Maven** (e não monorepo). Isso mantém os apps desacoplados ao custo de um passo de publicação na esteira (ver [BUILD_CICD.md §2](BUILD_CICD.md#2-passo-0-da-esteira--publicar-o-módulo-compartilhado)).

### 2.2 O que vive no módulo

| Pacote | Conteúdo |
|---|---|
| `…credential.security` | `HuginnCard`, `DeviceIdentity`, `QRValidator`, **`HmacUtils`**, **`Base64UrlCodec`**, **`NonceGenerator`**, **`TokenPayload`** |
| `…credential.storage` | `CardStorage` (EncryptedSharedPreferences), `CardRepository` |
| `…credential.onboarding` | `OnboardingViewModel`, `OnboardingScreen` (câmera + ML Kit) |
| `…credential.ui` | `HuginnCard` (card 3D), `CardUnlockMotion`, `theme/` |
| `…credential.card` | **`BaseCardViewModel`**, **`CardScreenScaffold`**, `CardUiState` |

### 2.3 O que **fica em cada app** (não é compartilhável)

- `MainActivity` (registro NFC HCE vs setup de câmera), `HuginnApp` (`@HiltAndroidApp`), `NavGraph`.
- `CardViewModel` concreto (herda `BaseCardViewModel`) e `CardScreen` (consome o scaffold).
- Gerador de token específico: `NfcTokenGenerator` (app NFC) / `QrTokenGenerator` (app QR).
- `HuginnHCEService` + `apduservice.xml` (só app NFC).
- Slot visual específico: `NfcRippleComposable` (NFC) / `QrCodeComposable` (QR).
- `di/AppModule` que injeta as chaves HMAC do `BuildConfig` via `@Named`.

### 2.4 Por que o módulo não lê `BuildConfig`

O `:core-credential` **não** acessa `BuildConfig` diretamente — cada app injeta as chaves por Hilt (`@Named("qrHmacKey")`, `@Named("tokenHmacKey")`). Isso evita acoplamento ao `BuildConfig` de um app específico e torna o `QRValidator`/`HmacUtils` testáveis com chaves arbitrárias.

> Exceção: `NfcTokenGenerator` lê `BuildConfig.TOKEN_HMAC_KEY` diretamente, porque o `HuginnHCEService` (um `HostApduService`) é instanciado **fora** do grafo do Hilt — limitação do framework Android, não escolha de design.

---

## 3. Design system unificado — arquitetura de **Slots** do Compose

O coração da deduplicação de UI é a combinação **Template Method (ViewModel)** + **Slot (Composable)**. A máquina de estado e o "chrome" da tela vivem no módulo; cada app injeta apenas suas partes específicas.

### 3.1 `BaseCardViewModel` (Template Method)

`abstract class BaseCardViewModel(repository, deviceIdentity, savedStateHandle)` concentra o que é **idêntico**:

- carregamento do cartão (`loadCard`),
- janela de 30 s com `countdown`/`countdownPct`,
- auto-bloqueio ao expirar (`onExpire`) e ao ir para background (`onAppBackground`),
- ponto de entrada da biometria (`onBiometricSuccess`).

E deixa **ganchos abstratos/abertos** para o que diverge:

| Gancho | NFC implementa | QR implementa |
|---|---|---|
| `onUnlocked(card)` *(abstract)* | autoriza o `HuginnHCEService` | gera o `qrToken` via `QrTokenGenerator` |
| `onCardLoaded(card)` *(open)* | publica o cartão no serviço HCE | — |
| `onLockedCleanup()` *(open)* | revoga o HCE | cancela o refresh do token |
| `loadCard()` *(open)* | IO no init | encapsula em `withContext(IO)` |

O estado é publicado num único `CardUiState` via `StateFlow`, com emissão atômica (`setUnlocked { … }`) — o QR anexa `qrToken` na mesma emissão.

### 3.2 `CardScreenScaffold` (Slots)

`@Composable fun CardScreenScaffold(...)` desenha o chrome compartilhado: `BackHandler`, observador de ciclo de vida (`ON_STOP → onAppBackground`), guard de carregamento, label, o `HuginnCard` animado, bloco de status e o controle (botão de biometria ↔ barra de countdown).

As partes específicas entram por **dois slots**:

```kotlin
background: @Composable BoxScope.(cardTopFraction: Float) -> Unit = {}  // atrás do conteúdo
belowCard:  @Composable ColumnScope.() -> Unit = {}                     // logo abaixo do cartão
```

- **App NFC** passa `NfcRippleComposable` no slot `background` (a fração vertical do topo do cartão é repassada para centrar as ondas) e usa `CardUnlockMotion.ROTATE_TO_PORTRAIT`.
- **App QR** passa o QR Code dinâmico no slot `belowCard` e usa `CardUnlockMotion.RISE_UP`.

| Aspecto | App NFC | App QR |
|---|---|---|
| Slot usado | `background` → ondas | `belowCard` → QR Code |
| `CardUnlockMotion` | `ROTATE_TO_PORTRAIT` | `RISE_UP` |
| Saída do token | `HuginnHCEService` (HCE) | Bitmap renderizado na tela |
| Renovação | a cada leitura NFC | a cada 10 s enquanto desbloqueado |

> Resultado: **zero classes duplicadas** entre os apps NFC e QR — cada app contém só `MainActivity`, `HuginnApp`, `NavGraph`, o `CardViewModel`/`CardScreen` finos, o gerador de token e o slot visual.

---

## 4. Heimdall — Clean Architecture

O leitor de portaria segue Clean Architecture + MVVM (uma tela = um ViewModel):

```
domain/      lógica pura, sem Android
  model/       Token (New/Legacy/Invalid), ValidationResult, DenialReason, EmployeeInfo
  usecase/     ParseTokenUseCase, ValidateNewTokenUseCase (pipeline de 4 etapas + rate limit),
               ValidateLegacyTokenUseCase
  repository/  interfaces (ValidationRepository, AuditLogRepository)

data/        implementações
  remote/      Retrofit (HeimdallApi, LegacyApi, AuditSyncApi) + DTOs (snake_case)
  local/db/    Room + SQLCipher (AccessLog), chave gerada em runtime
  sync/        AuditSyncWorker (WorkManager)
  repository/  *Impl

presentation/ Compose + ViewModels
  reader/      ReaderScreen + ReaderViewModel + nfc/NfcReaderHelper + qr/QrAnalyzer
  setup/ result/ maintenance/
```

- **NFC**: leitura via `IsoDep` (AID `F0 53 52 42 52 00`), blindada com timeout de 2 s + `withTimeout` + `close()` no `finally`.
- **Crypto**: `core/crypto/HmacValidator` re-verifica o token com `TOKEN_HMAC_KEY` (mesmo algoritmo do `:core-credential`, clonado por o Heimdall ser Clean Arch e não consumir o módulo Huginn).
- **Rede**: OkHttp com logging **apenas em debug** (`Level.HEADERS`, redigindo `Authorization` e `X-Hmac-Signature`); em release o interceptor não é instalado.

---

## 5. Segurança transversal

| Mecanismo | Onde | Detalhe |
|---|---|---|
| `FLAG_SECURE` | Activities dos 3 apps | bloqueia screenshot/gravação de tela |
| `EncryptedSharedPreferences` (AES-256-GCM) | `CardStorage` (Huginn), `SecurePreferences` (Heimdall) | credenciais e chaves nunca em claro |
| SQLCipher | Heimdall (Room) | chave de 32 bytes `SecureRandom`, guardada em EncryptedSharedPreferences |
| Biometria `BIOMETRIC_STRONG` | Huginn `MainActivity` | sem fallback para `DEVICE_CREDENTIAL` |
| HMAC timing-safe | `HmacUtils` / `HmacValidator` | `MessageDigest.isEqual` |
| `requireDeviceUnlock="true"` | `apduservice.xml` (NFC) | HCE só responde com device desbloqueado |
| Injeção obrigatória de segredos | `build.gradle` dos 3 apps | release aborta sem a chave HMAC |

Pendências de segurança que ainda bloqueiam o release de produção (PIN hash hardcoded, certificate pinning inativo, BASE_URL default, plano de rotação de chave) estão consolidadas em [BUILD_CICD.md §7](BUILD_CICD.md#7-pendências-que-bloqueiam-o-release).
