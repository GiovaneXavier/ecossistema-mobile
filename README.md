# Ecossistema Credencial Digital — SRBR

Sistema de controle de acesso corporativo composto por 3 apps Android e 1 módulo compartilhado.

```
Odin Admin (web) → Huginn NFC ──┐
                                 ├─[NFC / QR]─→ Heimdall → Backend REST
                  Huginn QR  ───┘
```

---

## Repositórios

| Diretório | Papel |
|---|---|
| `huginn-core-credential/` | Módulo Android Library compartilhado — domínio, crypto, storage, UI |
| `Hugginn_mobile/` | App credencial NFC HCE (funcionário) |
| `Hugginn_mobile_qr_code/` | App credencial QR dinâmico (funcionário) |
| `heimdall_NFC/` | App leitor de portaria (NFC + QR) |

---

## Documentação técnica

| Documento | Conteúdo |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Mapa do ecossistema, módulo `:core-credential`, design system de Slots |
| [INTEGRATION_GUIDE.md](INTEGRATION_GUIDE.md) | Contrato de comunicação: token, Base64Url, nonce, HMAC, vetores de teste cross-platform |
| [BUILD_CICD.md](BUILD_CICD.md) | Build, injeção de chaves HMAC, CI/CD, certificate pinning |
| [STATUS_ANDROID.md](STATUS_ANDROID.md) | Prontidão para homologação: branches, testes, hardening |
| [PLANO_INTEGRACAO_ANDROID.md](PLANO_INTEGRACAO_ANDROID.md) | Plano completo das 4 fases de preparação |

Versão consolidada (Word): [`Especificacao_Credencial_Digital.docx`](Especificacao_Credencial_Digital.docx)

---

## Como começar

**1.** Publique o módulo compartilhado (passo 0 — obrigatório antes de compilar os apps Huginn):

```bash
cd huginn-core-credential
./gradlew :core-credential:publishToMavenLocal
./gradlew :core-credential:testDebugUnitTest
```

**2.** Configure as chaves em cada app (copie `local.properties.example` → `local.properties`):

```bash
cp Hugginn_mobile/local.properties.example Hugginn_mobile/local.properties
cp Hugginn_mobile_qr_code/local.properties.example Hugginn_mobile_qr_code/local.properties
cp heimdall_NFC/local.properties.example heimdall_NFC/local.properties
# Edite cada arquivo com as chaves reais do secret manager corporativo
```

**3.** Compile e teste:

```bash
cd Hugginn_mobile        && ./gradlew assembleDebug testDebugUnitTest
cd Hugginn_mobile_qr_code && ./gradlew assembleDebug testDebugUnitTest
cd heimdall_NFC          && ./gradlew assembleDebug testDebugUnitTest
```

> Build de **release** sem as chaves HMAC **aborta intencionalmente**. Ver [BUILD_CICD.md §3.3](BUILD_CICD.md#33-comportamento-quando-a-chave-está-ausente).

---

## Status atual

148 testes unitários verdes · 3 repos na branch `feature/resiliencia-hardening`
Pendência de release: certificate pinning SHA-256 (aguardando hashes da infra).
Ver [STATUS_ANDROID.md](STATUS_ANDROID.md) para detalhes completos.
