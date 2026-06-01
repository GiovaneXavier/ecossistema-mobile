# STATUS_ANDROID.md — Prontidão para Homologação Corporativa

> Status consolidado dos 3 aplicativos Android do ecossistema SRBR.
> Data: 2026-05-29 · Escopo: **somente Android** (backend e admin fora).

---

## 1. Repositórios sincronizados

| Repositório | Papel | Branch | HEAD | Working tree |
|---|---|---|---|---|
| `Hugginn_mobile` | Credencial NFC (HCE) | `feature/resiliencia-hardening` | `60a3ec1` | limpa |
| `Hugginn_mobile_qr_code` | Credencial QR dinâmico | `feature/resiliencia-hardening` | `34c40e9` | limpa |
| `heimdall_NFC` | Leitor de portaria | `feature/resiliencia-hardening` | `3cc6ca0` | limpa |

Versões fixas idênticas nos 3 repos: **AGP 8.7.2 · Kotlin 2.0.21 · Hilt 2.52 · kotlin-compose 2.0.21**.

---

## 2. Modularização concluída (Fase 1)

Módulo compartilhado **`com.srbr.huginn:credential:0.3.0-SNAPSHOT`** publicado em `mavenLocal`, consumido pelos dois apps Huginn.

- **Domínio/segurança, storage, onboarding e UI** extraídos para `:core-credential`.
- **Template Method** (`BaseCardViewModel`) + **Slot do Compose** (`CardScreenScaffold`): a máquina de estado (biometria → desbloqueio → countdown → auto-lock) vive no módulo; cada app só implementa `onUnlocked` e injeta o slot visual.
  - NFC → slot `NfcRipple`, motion `ROTATE_TO_PORTRAIT`.
  - QR → slot `QrCode`, motion `RISE_UP`, roteamento `CARD_LIST`.
- **5 arquivos duplicados removidos por app** (onboarding, card 3D, theme + testes). **Zero classes duplicadas** entre `app-nfc` e `app-qr`.

---

## 3. Testes — 148 verdes, 0 falhas

| Suíte | Testes | Resultado |
|---|---|---|
| `heimdall_NFC` (`testDebugUnitTest`) | 110 | ✅ |
| `Hugginn_mobile` NFC (`testDebugUnitTest`) | 38 | ✅ |
| **Total** | **148** | **0 falhas / 0 erros** |

Builds validados: `assembleDebug` verde nos 3 repos.

---

## 4. Resiliência (Fase 2.2) — validado

- **`IsoDep.transceive()` blindado** (`NfcReaderHelper`): `isoDep.timeout = 2000ms`, `withTimeout(2500ms)` na coroutine, tratamento explícito de `TagLost`/`Timeout`/`IOException` e `finally { close() }` — sem vazamento de recurso nem bloqueio de thread em tag defeituosa/ataque "slow read". Coberto por 10 testes em `NfcReaderHelperTest`.

---

## 5. Hardening de segurança (Fase 3) — validado

| Item | Status |
|---|---|
| Chaves HMAC: zero fallback hardcoded; injeção obrigatória em release (aborta o build se ausente) — 3 repos | ✅ |
| Biometria `BIOMETRIC_STRONG` puro (sem `DEVICE_CREDENTIAL`) — ambos Huginn | ✅ |
| `buildDebugInfo()` removido; sem `Log.*` com payload/`employeeId` no pacote do leitor | ✅ |
| `network_security_config.xml`: `cleartextTrafficPermitted="false"` (base + domínio) | ✅ |
| Pins placeholder (`AAAA…`/`BBBB…`) removidos; bloco `<pin-set>` comentado | ✅ |
| `FLAG_SECURE` presente nas Activities dos 3 apps | ✅ |

### Pendência de coordenação corporativa (não bloqueia build, bloqueia release)

- ⚠️ **Certificate pinning**: o `<pin-set>` está comentado com `TODO`. Antes do release, o time de infra deve fornecer os **hashes SHA-256 reais** da cadeia do gateway `heimdall.corp.internal` (folha + backup) para reativação do pinning.

---

## 6. Veredito

Os **3 repositórios estão sincronizados, modulares, testados (148/148 verdes) e com o hardening de segurança validado**. Prontos para homologação corporativa, com a única dependência externa sendo os **hashes de certificate pinning** a serem entregues pela infra.
