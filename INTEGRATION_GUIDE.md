# INTEGRATION_GUIDE.md — Contrato de Integração (Backend ↔ Mobile)

> Guia oficial do **contrato de comunicação** do ecossistema de controle de acesso SRBR.
> Público-alvo: time de **Backend** e **Odin Admin** que precisa assinar/validar credenciais e tokens.
> Fonte de verdade: o código atual dos repositórios Android (`huginn-core-credential`, `Hugginn_mobile`, `Hugginn_mobile_qr_code`, `heimdall_NFC`).
> Última revisão: 2026-05-29.

---

## 1. Visão do fluxo

```
┌────────────┐  QR de cadastro   ┌──────────────────────┐  token dinâmico   ┌────────────┐  POST /validate  ┌──────────┐
│ Odin Admin │ ────────────────▶ │ Huginn Mobile        │ ────────────────▶ │ Heimdall   │ ───────────────▶ │ Backend  │
│ (assina)   │  assinado c/      │ (NFC HCE  /  QR din.) │  NFC ou QR Code   │ (portaria) │  re-valida HMAC  │ REST     │
└────────────┘  QR_HMAC_KEY      └──────────────────────┘  assinado c/      └────────────┘  + anti-replay   └──────────┘
                                                            TOKEN_HMAC_KEY
```

Há **dois artefatos assinados distintos**, com **duas chaves distintas**:

| Artefato | Quem **assina** | Quem **verifica** | Chave | Canal |
|---|---|---|---|---|
| **QR de cadastro** (onboarding) | Odin Admin | Huginn (NFC + QR) | `QR_HMAC_KEY` | Câmera (uso único, on-device) |
| **Token dinâmico** (acesso) | Huginn (NFC + QR) | Heimdall **e** Backend | `TOKEN_HMAC_KEY` | NFC HCE / QR Code dinâmico |

> ⚠️ As duas chaves **não se misturam**. O backend só precisa conhecer `TOKEN_HMAC_KEY` (para re-verificar o token dinâmico). `QR_HMAC_KEY` é compartilhada apenas entre Odin e os apps Huginn. Ver matriz completa em [BUILD_CICD.md](BUILD_CICD.md#3-injeção-de-chaves-hmac).

---

## 2. Primitivas criptográficas comuns

Toda assinatura no ecossistema usa as mesmas três primitivas, centralizadas no módulo `:core-credential`:

### 2.1 Base64Url **sem padding**

- Alfabeto URL-safe: `A–Z a–z 0–9 - _` (nunca `+` nem `/`).
- **Sem padding**: o caractere `=` **nunca** aparece.
- Implementação Android: `java.util.Base64.getUrlEncoder().withoutPadding()`.
- O decode no lado Huginn (`Base64UrlCodec.decode`) **rejeita** qualquer string que contenha `=` e exige comprimento `1..512` — uma implementação que reintroduza padding falha cedo, em vez de propagar um token quebrado.
- Uma assinatura HMAC-SHA256 tem sempre **32 bytes → 43 caracteres** Base64Url sem padding.

> **Nota de interoperabilidade**: o verificador do Heimdall (`HmacValidator.decodeBase64Url`) é **tolerante** a padding na entrada (re-pad automático) e também rejeita `+`/`/`. Mesmo assim, **o backend deve sempre emitir/comparar sem padding** para manter paridade byte-a-byte com os apps Huginn.

### 2.2 Nonce de 64 bits

- Gerado por `SecureRandom` com **8 bytes (64 bits)** e codificado em Base64Url sem padding → **11 caracteres**.
- Espaço de ~1.8×10¹⁹ valores: colisão é praticamente impossível dentro da janela anti-replay.
- **Requisito de schema no backend**: a coluna `nonce` deve ser `VARCHAR ≥ 20`. Se existir qualquer regra de validação no servidor no formato antigo (ex.: `^[0-9a-f]{6}$`, 6 hex), ela **precisa ser relaxada antes do release** — o formato atual é Base64Url de 11 chars, não hexadecimal.

### 2.3 HMAC-SHA256

Algoritmo único para os dois artefatos (apenas a chave e o payload canônico mudam):

```
assinatura = Base64Url_sem_padding( HMAC_SHA256( chave_utf8, payload_canônico_utf8 ) )
```

Passo a passo (idêntico em `HmacUtils.sign` no `:core-credential` e em `HmacValidator` no Heimdall):

1. Codifique a **chave** em bytes UTF-8.
2. Codifique o **payload canônico** em bytes UTF-8.
3. Calcule `HMAC-SHA256(key, payload)` → 32 bytes.
4. Codifique os 32 bytes em **Base64Url sem padding** → 43 chars.

Comparação: sempre **tempo constante** (`MessageDigest.isEqual` sobre os bytes US-ASCII das duas strings Base64Url). Nunca usar `==` de String para comparar assinaturas (vulnerável a *timing attack*).

---

## 3. Contrato do **Token Dinâmico** (Huginn → Heimdall/Backend)

Este é o artefato que o backend mais precisa validar.

### 3.1 Payload canônico

Ordem fixa, separador `|` (de `TokenPayload.canonical()`):

```
deviceId|employeeId|systemId|timestampSec|nonce
```

### 3.2 String transmitida

O que trafega pelo NFC/QR é o canônico **seguido de `.` e da assinatura**:

```
<canônico>.<assinatura-base64url>
        ▲
        └─ exatamente UM ponto separa payload e assinatura
```

Exemplo real (ver §5.2):

```
SRBR-7F3A-2B19|EMP001|SRBR_EXIT|1700000000|q1Wf3K0a8zY.KP5HaXlTHIMSK1JztRDxTpOhHVevwf191PehUfe8f8k
```

### 3.3 Campos

| Campo | Tipo | Semântica | Restrições |
|---|---|---|---|
| `deviceId` | String | Identidade do dispositivo emissor (`SRBR-XXXX-YYYY`, derivado de SHA-256(salt+ANDROID_ID)) | não vazio; sem `|` nem `.` |
| `employeeId` | String | Matrícula do funcionário | não vazio |
| `systemId` | String | Sistema de controle de acesso alvo (ex.: `SRBR_EXIT`) | não vazio; deve casar com o ponto de acesso |
| `timestampSec` | Long | Emissão em **segundos** Unix (UTC) | janela ±30 s na validação |
| `nonce` | String | 11 chars Base64Url (64 bits) | único por janela anti-replay |
| `assinatura` | String | HMAC-SHA256 do canônico, Base64Url sem padding | 43 chars; chave = `TOKEN_HMAC_KEY` |

### 3.4 Como o Heimdall faz o parse (referência para o backend)

`ParseTokenUseCase` aceita o token **novo** se, e somente se:

1. Há **exatamente um** `.` na string.
2. O payload (antes do `.`) tem **exatamente 5 campos** separados por `|`.
3. Todos os 5 campos são **não vazios**.
4. `timestampSec` é um Long válido.
5. A parte após o `.` (a assinatura) é não vazia.

Caso contrário, tenta o **formato legado** `^(CORP|PART)\.(\d+)$` (ex.: `CORP.12345`). Se nenhum casar → token inválido.

---

## 4. Contrato do **QR de cadastro** (Odin → Huginn)

O Odin gera um QR JSON assinado que o Huginn valida **offline** no onboarding (`QRValidator`).

### 4.1 Estrutura JSON

```json
{
  "version": 1,
  "mode": "REG",
  "issued_at": 1700000000,
  "expires_at": 1700003600,
  "nonce": "q1Wf3K0a8zY",
  "employee": { "id": "SRBR-0042", "name": "Ana Lima", "area": "Pesquisa", "role": "" },
  "card": { "system": "SRBR_EXIT", "system_name": "Saída SRBR", "card_color": "#1428A0" },
  "signature": "<hmac-base64url>"
}
```

### 4.2 Payload canônico assinado

A assinatura cobre **apenas** estes 8 campos, nesta ordem (de `QRValidator.buildCanonical`):

```
version|mode|issued_at|expires_at|nonce|employee.id|employee.name|card.system
```

> Atenção: `employee.area`, `employee.role`, `card.system_name` e `card.card_color` **não entram** no canônico — viajam no JSON mas não são cobertos pela assinatura.

### 4.3 Validações no Huginn (em ordem)

1. JSON parseável.
2. `version == 1`.
3. `mode == "REG"`.
4. `expires_at > agora` (segundos Unix).
5. `signature` presente e HMAC válido (`QR_HMAC_KEY`).

Qualquer falha → mensagem de erro amigável; o cartão **não** é persistido.

---

## 5. Vetores de Teste Cross-Platform

Use estes vetores para validar a implementação HMAC do backend **antes** da homologação. Eles estão fixados nos testes unitários verdes dos apps — qualquer divergência indica bug no lado backend.

### 5.1 Vetor canônico oficial (QR de cadastro)

Este é o vetor de referência presente em `HmacValidatorTest` (Heimdall) e `QRValidatorTest` (Huginn):

| Item | Valor |
|---|---|
| **Chave** | `TEST_SECRET_KEY` |
| **Payload canônico** | `1\|REG\|1700000000\|1700003600\|fixed-nonce\|EMP001\|Test User\|SYS001` |
| **Assinatura esperada** | `eSJdyv9cvTX3kst9JbzhJJoiD_P60Svb2UhaXPgVbBE` |

### 5.2 Vetor de exemplo (token dinâmico)

Mesmo algoritmo, payload de 5 campos (gerado e conferido para este guia):

| Item | Valor |
|---|---|
| **Chave** | `TOKEN_TEST_KEY` |
| **Payload canônico** | `SRBR-7F3A-2B19\|EMP001\|SRBR_EXIT\|1700000000\|q1Wf3K0a8zY` |
| **Assinatura esperada** | `KP5HaXlTHIMSK1JztRDxTpOhHVevwf191PehUfe8f8k` |
| **Token completo** | `SRBR-7F3A-2B19\|EMP001\|SRBR_EXIT\|1700000000\|q1Wf3K0a8zY.KP5HaXlTHIMSK1JztRDxTpOhHVevwf191PehUfe8f8k` |

### 5.3 Reprodução por linguagem

**Node.js** (a fonte canônica dos vetores acima):

```bash
node -e "const c=require('crypto'); \
  console.log(c.createHmac('sha256','TEST_SECRET_KEY') \
  .update('1|REG|1700000000|1700003600|fixed-nonce|EMP001|Test User|SYS001') \
  .digest('base64').replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,''))"
# eSJdyv9cvTX3kst9JbzhJJoiD_P60Svb2UhaXPgVbBE
```

**PHP** (Laravel backend):

```php
$key     = 'TEST_SECRET_KEY';
$payload = '1|REG|1700000000|1700003600|fixed-nonce|EMP001|Test User|SYS001';
$raw     = hash_hmac('sha256', $payload, $key, true);          // bytes
$sig     = rtrim(strtr(base64_encode($raw), '+/', '-_'), '=');  // Base64Url s/ padding
// $sig === 'eSJdyv9cvTX3kst9JbzhJJoiD_P60Svb2UhaXPgVbBE'

// Comparação timing-safe:
hash_equals($sig, $assinaturaRecebida);
```

**Python**:

```python
import hmac, hashlib, base64
key = b'TEST_SECRET_KEY'
payload = b'1|REG|1700000000|1700003600|fixed-nonce|EMP001|Test User|SYS001'
raw = hmac.new(key, payload, hashlib.sha256).digest()
sig = base64.urlsafe_b64encode(raw).rstrip(b'=').decode()  # 'eSJdyv9cvTX3kst9JbzhJJoiD_P60Svb2UhaXPgVbBE'
```

> Pontos que mais quebram paridade: (1) usar Base64 **padrão** (`+/`) em vez de URL-safe; (2) **manter** o padding `=`; (3) assinar o JSON inteiro em vez do **canônico** com a ordem exata de campos; (4) codificar a chave em algo diferente de UTF-8.

---

## 6. Contrato HTTP: Heimdall → Backend

Base URL configurável por build (`HEIMDALL_BASE_URL`, default `https://heimdall.corp.internal/`). Serialização: `kotlinx.serialization`, JSON `snake_case`.

### 6.1 `POST /api/v1/validate` — token dinâmico

Request (`ValidateRequestDto`):

```json
{
  "device_id": "SRBR-7F3A-2B19",
  "employee_id": "EMP001",
  "system_id": "SRBR_EXIT",
  "timestamp": 1700000000,
  "nonce": "q1Wf3K0a8zY",
  "hmac": "KP5HaXlTHIMSK1JztRDxTpOhHVevwf191PehUfe8f8k"
}
```

Response (`ValidateResponseDto`):

```json
{
  "approved": true,
  "employee": { "id": "EMP001", "name": "Ana Lima", "photo_url": "https://.../ana.jpg" },
  "denial_reason": null
}
```

**Responsabilidades do backend** nesta rota (o Heimdall já fez HMAC + janela temporal + systemId localmente, mas o backend é a autoridade final):

1. **Re-verificar o HMAC** com `TOKEN_HMAC_KEY` (defense-in-depth).
2. **Whitelist de dispositivos** — `device_id` autorizado?
3. **Anti-replay de nonce** — `nonce` já consumido nesta janela? (rejeitar reuso)
4. **Existência do funcionário** — `employee_id` ativo?
5. Retornar `employee` se aprovado; senão `approved=false` + `denial_reason`.

### 6.2 `POST /api/v1/legacy-validate` — crachá legado

Request (`LegacyValidateRequestDto`): `{ "prefix": "CORP", "code": "12345" }` → mesma `ValidateResponseDto`.

### 6.3 `POST /api/v1/audit-sync` — sincronização de auditoria

O Heimdall registra **localmente** (Room/SQLCipher) cada tentativa de acesso e sincroniza em lote via WorkManager.

Request (`AuditSyncRequestDto`):

```json
{
  "device_id": "SRBR-7F3A-2B19",
  "entries": [
    {
      "id": 184,
      "timestamp_ms": 1700000000123,
      "employee_id": "EMP001",
      "employee_name": "Ana Lima",
      "channel": "NFC",
      "result": "APPROVED",
      "denial_reason": ""
    }
  ]
}
```

Response: `{ "received": 1 }`.

> **Idempotência**: cada entry carrega um `id` estável do dispositivo. Em falha 4xx/5xx o worker reenvia no próximo ciclo — o backend deve **deduplicar por (`device_id`, `id`)** para não inflar a auditoria em retransmissões.

---

## 7. Pipeline de validação e mapa de negações

O Heimdall valida em 4 etapas, abortando na primeira falha (`ValidateNewTokenUseCase`):

| # | Etapa | Onde | Falha → motivo |
|---|---|---|---|
| 1 | HMAC-SHA256 | local | `INVALID_HMAC` |
| 2 | Janela temporal `|ts − agora| ≤ 30 s` | local | `EXPIRED` (passado) / `FUTURE_TOKEN` (futuro) |
| 3 | `system_id` == ponto de acesso | local | `WRONG_SYSTEM` |
| 4 | Backend (whitelist, anti-replay, funcionário) | rede | `DEVICE_NOT_WHITELISTED`, `NONCE_REPLAY`, `EMPLOYEE_NOT_FOUND` |

Além disso: **rate limiting local** — 5 falhas consecutivas bloqueiam novas tentativas por 30 s (`RATE_LIMITED`); falha de rede vira `SERVER_UNAVAILABLE`.

Enum `DenialReason` → mensagem de UI (o `denial_reason` retornado pelo backend deve usar estes mesmos identificadores quando aplicável):

| `denial_reason` | Mensagem na portaria |
|---|---|
| `INVALID_HMAC` | Assinatura inválida |
| `EXPIRED` | Token expirado |
| `FUTURE_TOKEN` | Token do futuro |
| `WRONG_SYSTEM` | Sistema incorreto |
| `DEVICE_NOT_WHITELISTED` | Dispositivo não autorizado |
| `NONCE_REPLAY` | Token já utilizado |
| `EMPLOYEE_NOT_FOUND` | Funcionário não encontrado |
| `SERVER_UNAVAILABLE` | Servidor indisponível |
| `INVALID_FORMAT` | Formato inválido |
| `RATE_LIMITED` | Muitas tentativas. Aguarde. |

---

## 8. Detalhe de transporte NFC (informativo)

O canal NFC HCE não muda o contrato do token, mas a equipe de infra/portaria deve saber:

- AID proprietário: **`F0 53 52 42 52 00`** (não é Web NFC).
- O Heimdall envia o SELECT APDU via `IsoDep.transceive()`; os 2 bytes finais `90 00` (SW_OK) são descartados, e o restante é a string do token (§3.2).
- Leitura blindada com timeout (`IsoDep.timeout = 2000ms` + `withTimeout`) — tags defeituosas ou ataque "slow read" não travam a portaria.

---

## 9. Checklist de prontidão do Backend

- [ ] `TOKEN_HMAC_KEY` provisionada no secret manager e idêntica à injetada nos apps.
- [ ] HMAC reproduz **exatamente** os vetores §5.1 e §5.2.
- [ ] Base64Url **sem padding** em toda a stack; sem `+`/`/`.
- [ ] Coluna `nonce` é `VARCHAR ≥ 20`; nenhuma regra exige hex de 6 chars.
- [ ] Anti-replay de nonce implementado por janela.
- [ ] Whitelist de `device_id`.
- [ ] `/api/v1/validate`, `/legacy-validate`, `/audit-sync` no ar com os contratos da §6.
- [ ] Dedup de auditoria por (`device_id`, `id`).
- [ ] Plano de **rotação de chave** acordado (ver pendências em [BUILD_CICD.md](BUILD_CICD.md#7-pendências-que-bloqueiam-o-release)).
