# BUILD_CICD.md — Guia de Build e CI/CD

> Como compilar os 3 apps Android e o módulo compartilhado na esteira corporativa.
> Foco: **injeção de segredos HMAC**, **publicação do módulo compartilhado** e **reativação do certificate pinning**.
> Fonte de verdade: os `build.gradle`/`build.gradle.kts` atuais dos repositórios. Última revisão: 2026-05-29.

---

## 1. Pré-requisitos da esteira

| Item | Versão / valor | Observação |
|---|---|---|
| JDK | **17** | `sourceCompatibility`/`targetCompatibility` = 17 |
| Android Gradle Plugin | **8.7.2** | fixado; **não** subir sem revalidar (AGP 9.x quebra Hilt) |
| Kotlin | **2.0.21** | igual ao `kotlin-compose` |
| Hilt | **2.52** | artefato `hilt-android-compiler` (não `hilt-compiler`) |
| Gradle heap | `-Xmx4g -XX:MaxMetaspaceSize=1g` | merge de dex com ML Kit/Room/SQLCipher estoura com menos |
| compileSdk | 34 (Huginn) / 35 (Heimdall) | minSdk 26 (Huginn) / 28 (Heimdall) |

No Windows com Android Studio, aponte o `JAVA_HOME` para o JBR empacotado:

```
JAVA_HOME="C:\Program Files\Android\Android Studio1\jbr"
```

---

## 2. Passo 0 da esteira — publicar o módulo compartilhado

Os dois apps Huginn dependem de `com.srbr.huginn:credential:0.3.0-SNAPSHOT`, consumido via **`mavenLocal`**. Esse artefato **precisa existir no repositório Maven antes** de compilar os apps, senão a resolução de dependência falha.

```bash
# No repo huginn-core-credential:
./gradlew :core-credential:publishToMavenLocal
```

Isso publica em `~/.m2/repository/com/srbr/huginn/credential/0.3.0-SNAPSHOT/` (com `withSourcesJar()`). Os apps Huginn declaram `mavenLocal()` na resolução de repositórios e resolvem o artefato a partir daí.

> Em CI efêmero, este passo deve rodar **toda build** (o `~/.m2` não persiste entre runners). Trate o `huginn-core-credential` como um job upstream cujo artefato é consumido pelos jobs `app-nfc`/`app-qr`. O `heimdall_NFC` **não** depende do módulo (mantém o próprio `:core/crypto`), então pode compilar em paralelo.

---

## 3. Injeção de chaves HMAC

### 3.1 Matriz de chaves

| Variável | Repo(s) | Assina | Verifica | Onde fica |
|---|---|---|---|---|
| `HUGINN_QR_HMAC_KEY` | Hugginn_mobile, Hugginn_mobile_qr_code | Odin Admin | Huginn (onboarding) | Secret manager corporativo |
| `HUGINN_TOKEN_HMAC_KEY` | Hugginn_mobile, Hugginn_mobile_qr_code | Huginn | Heimdall + Backend | Secret manager corporativo |
| `HEIMDALL_TOKEN_HMAC_KEY` | heimdall_NFC | Huginn | Heimdall | Secret manager corporativo |

> `HUGINN_TOKEN_HMAC_KEY` (apps Huginn) e `HEIMDALL_TOKEN_HMAC_KEY` (Heimdall) **são a mesma chave lógica** (`TOKEN_HMAC_KEY`) — só têm nomes de propriedade diferentes por repositório. Devem ter **valor idêntico**, junto com o backend. Ver matriz completa de assinatura em [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md#1-visão-do-fluxo).

### 3.2 Precedência de resolução

Cada `build.gradle` resolve cada chave nesta ordem (primeiro não-vazio vence):

```
1. Gradle property  (-P<NOME>=...  ou  gradle.properties)
2. local.properties (na raiz do repo)
3. Variável de ambiente  ($NOME)
```

Implementação (idêntica nos 3 repos; Groovy nos Huginn, Kotlin DSL no Heimdall):

```groovy
def value = project.findProperty(propName)
          ?: localProps.getProperty(propName)
          ?: System.getenv(propName)
```

### 3.3 Comportamento quando a chave está ausente

A build detecta se a task é de **release** (`*release*`, `build`, `assemble`, `bundle`):

- **Release sem a chave → o build ABORTA** com `GradleException`:

  ```
  Build release abortado: a chave 'HUGINN_TOKEN_HMAC_KEY' nao foi encontrada.
  Defina-a em local.properties ou como variavel de ambiente antes de gerar o release.
  ```

- **Debug sem a chave →** usa o valor explícito `DEV_ONLY_FALLBACK_NEVER_RELEASE` (jamais apto a produção; serve só para compilar/testar localmente).

A chave é injetada como `buildConfigField` (`BuildConfig.QR_HMAC_KEY`, `BuildConfig.TOKEN_HMAC_KEY`) e fornecida ao runtime via Hilt (`@Named("qrHmacKey")` / `@Named("tokenHmacKey")`). **Não há fallback hardcoded de produção em nenhum dos 3 apps** — confirmado no código atual.

### 3.4 Exemplos de injeção

**Via `-P` (ad hoc / linha de comando):**

```bash
./gradlew :app:assembleRelease \
  -PHUGINN_QR_HMAC_KEY="$QR_KEY" \
  -PHUGINN_TOKEN_HMAC_KEY="$TOKEN_KEY"
```

**Via `local.properties` (dev local — nunca commitar):**

```properties
HUGINN_QR_HMAC_KEY=...
HUGINN_TOKEN_HMAC_KEY=...
# Heimdall:
HEIMDALL_TOKEN_HMAC_KEY=...
HEIMDALL_BASE_URL=https://heimdall.corp.internal/
```

**Via variável de ambiente (CI corporativo — recomendado):**

```yaml
# exemplo genérico de pipeline
env:
  HUGINN_QR_HMAC_KEY:    ${{ secrets.HUGINN_QR_HMAC_KEY }}
  HUGINN_TOKEN_HMAC_KEY: ${{ secrets.HUGINN_TOKEN_HMAC_KEY }}
steps:
  - run: ./gradlew :app:assembleRelease
```

> Injete segredos **somente** via secret manager do CI (variáveis de ambiente) ou `local.properties` local. Nunca em `gradle.properties` versionado nem no código.

---

## 4. Comandos por repositório

| Ação | Huginn (NFC e QR) | Heimdall |
|---|---|---|
| Build debug | `./gradlew assembleDebug` | `./gradlew assembleDebug` |
| Build release | `./gradlew assembleRelease` | `./gradlew assembleRelease` |
| Bundle (AAB) | `./gradlew bundleRelease` | `./gradlew bundleRelease` |
| Testes unitários | `./gradlew testDebugUnitTest` | `./gradlew testDebugUnitTest` |
| Lint | `./gradlew lint` | `./gradlew lint` |
| Módulo: testes | `./gradlew :core-credential:testDebugUnitTest` (repo huginn-core-credential) | — |

Release dos apps já habilita `minifyEnabled` + `shrinkResources` (R8). Após qualquer mudança de release, rodar smoke test — Hilt/serialization podem quebrar silenciosamente sob R8.

---

## 5. Ordem recomendada do pipeline corporativo

```
┌─ Job A: huginn-core-credential ─────────────────────────┐
│  ./gradlew :core-credential:testDebugUnitTest           │
│  ./gradlew :core-credential:publishToMavenLocal         │  ← produz o artefato consumido por B e C
└──────────────────────────────┬──────────────────────────┘
                               │ (artefato em ~/.m2)
        ┌──────────────────────┼──────────────────────┐
        ▼                      ▼                       ▼
┌─ Job B: app-nfc ──┐  ┌─ Job C: app-qr ──┐   ┌─ Job D: heimdall_NFC ─┐  (independente)
│ test + assemble   │  │ test + assemble  │   │ test + assemble       │
│ Release (chaves!) │  │ Release (chaves!)│   │ Release (chave!)      │
└───────────────────┘  └──────────────────┘   └───────────────────────┘
```

Regras:
- **Nenhum artefato de release sem as chaves HMAC** (o próprio build garante isso — §3.3).
- **Nenhum commit/merge sem testes verdes** (o pré-commit hook do Heimdall já bloqueia).
- Validar o **vetor cross-platform** (§5 do [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md#5-vetores-de-teste-cross-platform)) como gate da fase de padronização.

---

## 6. Certificate Pinning — injeção futura dos hashes SHA-256

### 6.1 Estado atual

Em `heimdall_NFC/app/src/main/res/xml/network_security_config.xml`:

- `cleartextTrafficPermitted="false"` ativo (base-config **e** domain-config) — HTTP em claro bloqueado em todos os ambientes.
- O bloco `<pin-set>` está **comentado** com placeholders (`SUBSTITUIR_PELO_SPKI_HASH_REAL_*`). Os hashes falsos antigos (`AAAA…`/`BBBB…`) foram removidos — pinar valor falso quebraria 100% das conexões TLS.
- `<debug-overrides>` permite cert de usuário **apenas em debug** (lab/emulador).

> O pinning permanece **desativado** até a infra fornecer os SPKI hashes reais. Isso **não bloqueia o build**, mas **bloqueia o release** de produção (ver §7).

### 6.2 Passo a passo da reativação

**1. Obter o SPKI hash da folha** (servidor de produção):

```bash
openssl s_client -connect heimdall.corp.internal:443 2>/dev/null \
  | openssl x509 -pubkey -noout \
  | openssl pkey -pubin -outform der \
  | openssl dgst -sha256 -binary \
  | base64
```

**2. Obter um hash de backup** — extrair o SPKI de um **certificado/CA intermediário** ou de um par de chaves de backup ainda não em uso. Manter **dois** pins (folha + backup) é obrigatório para sobreviver à rotação de certificado sem derrubar a portaria.

**3. Descomentar e preencher** o `<pin-set>` no `network_security_config.xml`:

```xml
<domain-config cleartextTrafficPermitted="false">
    <domain includeSubdomains="true">heimdall.corp.internal</domain>
    <trust-anchors>
        <certificates src="system" />
    </trust-anchors>
    <pin-set expiration="2027-01-01">
        <pin digest="SHA-256">HASH_REAL_DA_FOLHA=</pin>
        <pin digest="SHA-256">HASH_REAL_DE_BACKUP=</pin>
    </pin-set>
</domain-config>
```

**4. Definir `expiration`** alinhado à validade do certificado (e antes dela), e agendar a renovação dos pins antes dessa data.

**5. Validar** com um build de release apontando para o ambiente real, confirmando que a conexão TLS é aceita e que um cert divergente é rejeitado.

> Se o domínio de produção diferir de `heimdall.corp.internal`, ajustar também o `HEIMDALL_BASE_URL` (§3.4) e o `<domain>` do XML.

---

## 7. Pendências que bloqueiam o release

Itens que **não impedem compilar**, mas **devem ser resolvidos com infra/segurança antes do release de produção**. Refletem o estado **real** do código em 2026-05-29.

| # | Pendência | Onde | Risco |
|---|---|---|---|
| 1 | `<pin-set>` comentado — **certificate pinning inativo** | `heimdall_NFC/.../network_security_config.xml` | MITM se o TLS corporativo for comprometido. Reativar via §6. |
| 2 | **`DEFAULT_PIN_HASH` com fallback hardcoded** = SHA-256 de `123456` | `heimdall_NFC/app/build.gradle.kts` (`buildConfigField "DEFAULT_PIN_HASH"`) | PIN de manutenção padrão conhecido. Tornar `HEIMDALL_DEFAULT_PIN_HASH` obrigatório em release (abortar build se ausente, como já se faz com a chave HMAC) e forçar troca no 1º setup. |
| 3 | **`BASE_URL` com default hardcoded** `https://heimdall.corp.internal/` | `heimdall_NFC/app/build.gradle.kts` (`buildConfigField "BASE_URL"`) | Release pode subir apontando para domínio errado. Exigir `HEIMDALL_BASE_URL` explícito em release. |
| 4 | **Plano de rotação de `TOKEN_HMAC_KEY`** ausente | ecossistema | Rotação derruba todos os tokens em voo. Avaliar campo `kid` (key id) no payload para permitir o backend manter chaves N e N-1 durante o rollover. |
| 5 | **Coordenação do formato de nonce com o backend** | backend | Confirmar coluna `nonce` `VARCHAR ≥ 20` e ausência de regex hex legada (ver [INTEGRATION_GUIDE.md §2.2](INTEGRATION_GUIDE.md#22-nonce-de-64-bits)). |

> Itens **já resolvidos** (não são pendências): injeção obrigatória das chaves HMAC com abort em release, remoção de fallback HMAC de produção, `cleartextTrafficPermitted="false"`, biometria `BIOMETRIC_STRONG`, `FLAG_SECURE`, remoção de logs com payload, blindagem do `IsoDep.transceive()`.

---

## 8. Nota sobre documentação interna desatualizada

Os arquivos `CLAUDE.md` de cada repo Huginn ainda descrevem o **formato antigo** de nonce (6 hex / 24 bits / 43 chars) e o **fallback de chave antigo** (`SRBR_..._2024`). O comportamento **real do código** é o descrito neste guia e no [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md): nonce de **64 bits / 11 chars Base64Url** e **sem fallback de produção**. Em caso de divergência, **o código e estes guias prevalecem** sobre os `CLAUDE.md`.
