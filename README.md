# Verde Soluções — Relatórios de Campo

MVP mobile-first para registrar serviços com fotos comparativas Antes/Depois e gerar relatórios PDF.

Consulte o [Manual do Usuário](./MANUAL_DO_USUARIO.md) para as instruções de uso do prestador e do administrador.

## Estrutura

```text
backend/
  app/
    main.py
    domain/
      entities.py            # User, Client, ServiceReport, ReportPhoto, ReportPair e regras
      errors.py              # Erros de domínio
    application/
      ports.py               # Interfaces de repositórios e gateways
      use_cases.py           # Relatórios, fotos, PDF e autenticação
      admin_use_cases.py     # Administração e autorização
      admin_dtos.py          # DTOs do painel administrativo
    adapters/
      api.py                 # Rotas FastAPI, schemas HTTP e conversão de erros
      security.py            # Cabeçalhos de segurança e cache da API
    infrastructure/
      models.py              # Modelos SQLAlchemy
      repositories.py        # Implementações de repositórios e Unit of Work
      database.py            # Conexão, sessão e migrações
      media.py               # Storage, Pillow e geração de PDF com ReportLab
      notifications.py       # Console local e Resend
      security.py            # Hash de senha e tokens
      config.py              # Configuração por ambiente
  tests/
    test_account_approval.py
    test_admin_api.py
    test_config.py
    test_database_migrations.py
    test_domain.py
    test_pdf_generator.py
    test_security.py
    test_use_cases.py
frontend/
  src/
    App.tsx                   # Fluxo mobile-first do prestador
    AdminPanel.tsx            # Painel administrativo
    api.ts                    # Cliente HTTP e contratos TypeScript
    styles.css
```

### Camadas e dependências

```mermaid
flowchart LR
  UI["Frontend React + Vite"] --> HTTP["FastAPI + CORS / middleware de segurança"]
  WEBSEC["Headers CSP / Vercel"] -. aplica .-> UI
  HTTP --> UC["Casos de uso"]
  UC --> DOMAIN["Domínio"]
  UC --> PORTS["Portas da aplicação"]
  INFRA["Infraestrutura"] -. implementa .-> PORTS
  INFRA --> DB["SQLite local / PostgreSQL"]
  INFRA --> MEDIA["Storage + Pillow + ReportLab"]
  INFRA --> EMAIL["Console local / Resend"]
```

- **Domínio:** entidades e regras puras. Não depende de FastAPI, SQLAlchemy, storage ou ReportLab.
- **Aplicação:** casos de uso coordenam regras de domínio por meio das portas definidas em `ports.py`.
- **Adaptadores:** traduzem HTTP para chamadas de casos de uso, validam schemas e mapeiam erros para respostas HTTP.
- **Infraestrutura:** implementa persistência, storage, processamento de imagens, notificações e PDF.
- **Frontend:** apresenta os fluxos e consome a API; as regras de negócio permanecem no backend.

O fluxo normal é **Frontend → API → Caso de uso → Domínio/Portas → Implementações de infraestrutura**. As dependências de código apontam para dentro: o domínio não conhece as camadas externas.

### Camada de segurança

- **Autenticação e autorização:** senhas são armazenadas com Argon2; tokens JWT separam acesso e recuperação de senha, e as rotas verificam identidade, propriedade dos dados e allowlist administrativa. No frontend, respostas `401` em rotas autenticadas encerram a sessão local e retornam à tela de login.
- **API:** CORS aceita somente origens configuradas, métodos `GET`, `POST`, `PATCH` e `DELETE`, e headers `Authorization` e `Content-Type`. Credenciais por cookie ficam desativadas porque o frontend usa Bearer token. Respostas `/api` usam `Cache-Control: no-store`; também são enviados headers contra MIME sniffing e clickjacking e uma política restritiva de permissões. HSTS é enviado apenas em produção.
- **Frontend:** `frontend/vercel.json` aplica CSP, HSTS e headers de segurança. A CSP permite chamadas à API hospedada em `*.onrender.com`; se a API usar domínio próprio, atualize `connect-src`.
- **Configuração de produção:** `VERDE_FRONTEND_URL` e cada origem de `VERDE_CORS_ORIGINS` devem usar HTTPS explícito. Origens wildcard não são aceitas.
- **Limite operacional:** não há rate limiting distribuído para login e recuperação. Um limitador apenas em memória perderia estado em reinicializações e divergiria entre instâncias; para reduzir brute-force, configure limites no WAF/edge ou um serviço compartilhado antes de ampliar o tráfego público.

### Fluxos principais

1. **Criar e registrar:** `CreateReportUseCase` salva o relatório como `draft`; `UploadReportPhotoUseCase` valida o proprietário, processa a imagem com Pillow e persiste foto e metadados.
2. **Concluir:** `GenerateReportPdfUseCase` exige pelo menos um par completo Antes/Depois, gera o PDF A4 e só então persiste o estado `completed`. Se algum arquivo de foto estiver ausente no storage, a rota retorna `404`.
3. **Corrigir:** `POST /api/reports/{report_id}/reopen` devolve um relatório concluído a `draft`. O prestador pode editar título, descrição, local e legendas (inclusive via `PATCH /api/reports/{report_id}` parcial, preservando `location_label` quando omitido), substituir fotos ou removê-las individualmente por `DELETE /api/reports/{report_id}/photos/{photo_id}`. A remoção exige que o relatório esteja em rascunho e que pertença ao usuário autenticado. Ao gerar o PDF novamente, o relatório volta a `completed`.
4. **Isolamento:** operações de relatório e foto verificam o `user_id` do proprietário antes de ler ou alterar dados.

O backend expõe a API REST em `/api`; em desenvolvimento, o Vite encaminha essas chamadas para o FastAPI. Em produção, o frontend pode ser hospedado na Vercel e a API no Render, com PostgreSQL, storage compatível com S3 e Resend conforme a seção de publicação.

## Funcionalidades

- Cadastro, login e recuperação de acesso (Resend em produção ou quando `VERDE_RESEND_API_KEY` e `VERDE_EMAIL_FROM` estão definidos; token no console local caso contrário); novos cadastros aguardam autorização antes do primeiro login.
- Cadastro e seleção de clientes; criação de relatórios em rascunho.
- Campo Local / Área no relatório e legendas por foto; fotos podem ser substituídas ou removidas individualmente durante a edição. Relatórios concluídos podem ser reabertos para correções e nova geração do PDF.
- Upload de fotos por etapa, com comparação Antes/Depois e geração de PDF A4 com a logo oficial.
- Interface mobile-first; tabelas do painel administrativo se reorganizam em cartões em telas estreitas.
- Painel administrativo acessível apenas às contas em `VERDE_ADMIN_EMAILS` (comparação case-insensitive). Permite autorizar novas contas; os dados de clientes e relatórios permanecem somente para consulta, com filtros e exportação CSV (com neutralização de fórmulas para `=`, `+`, `-`, `@`, `\t` e `\r`). Fotos e PDFs não são exibidos nem exportados.

## Execução local

Requer Python 3.11+ e Node.js 20+.

Backend, a partir de `backend/`:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Frontend, a partir de `frontend/`:

```powershell
npm install
npm run dev
```

Abra `http://localhost:5173`. A API fica em `http://localhost:8000` e a documentação OpenAPI em `/docs`. O frontend encaminha `/api` para o backend.

## Configuração

As variáveis usam o prefixo `VERDE_` (por exemplo, `VERDE_DATABASE_URL`, `VERDE_JWT_SECRET` e `VERDE_CORS_ORIGINS`). O padrão usa SQLite e armazenamento local. Configure segredos fortes e credenciais próprias antes de publicar.

Para desenvolvimento local, crie `backend/.env` a partir do exemplo, se ainda não existir, e configure `VERDE_ADMIN_EMAILS` com o e-mail de uma conta cadastrada. Para permitir mais de um administrador, separe os endereços por vírgulas. A comparação ignora diferenças entre maiúsculas e minúsculas.

Cadastros comuns não recebem sessão automaticamente: o usuário vê uma confirmação e precisa aguardar um administrador autorizar a conta no painel. Após a autorização, poderá entrar com o e-mail e a senha cadastrados. Endereços presentes em `VERDE_ADMIN_EMAILS` são autorizados automaticamente no cadastro para permitir o primeiro acesso administrativo.

```powershell
Set-Location backend
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

O backend revalida a allowlist a cada requisição administrativa; esconder o link na interface não concede nem protege acesso por si só. Os endpoints administrativos são `GET /api/admin/overview`, `GET /api/admin/reports.csv` e `POST /api/admin/users/{user_id}/approve`. Em produção, configure `VERDE_ADMIN_EMAILS` diretamente no provedor de hospedagem, nunca no Git.

## Publicação (Vercel + Render + Supabase + Resend)

Os arquivos `frontend/vercel.json` e `render.yaml` preparam o frontend estático e a API. Para manter dados entre reinicializações, a produção exige PostgreSQL, storage compatível com S3 e e-mail transacional; a API recusa iniciar em produção se essas configurações estiverem ausentes. Use Supabase para PostgreSQL e Storage, e Resend para recuperação por e-mail.

1. Publique o código em um repositório Git e conecte-o ao Render usando `render.yaml`; conclua as variáveis marcadas `sync: false` no painel. O endpoint S3 do Supabase tem o formato `https://<project-ref>.supabase.co/storage/v1/s3`; use as chaves S3 do bucket privado.
2. Crie/conecte o projeto Vercel apontando o Root Directory para `frontend`. Configure `VITE_API_URL` com a URL pública do serviço Render.
3. No Render, configure `VERDE_FRONTEND_URL` com o endereço Vercel e `VERDE_CORS_ORIGINS` com a mesma origem. Configure no Resend um remetente cujo domínio esteja verificado e salve-o em `VERDE_EMAIL_FROM`.
4. Configure também `VERDE_ADMIN_EMAILS` no Render com os e-mails das contas administrativas cadastradas.
5. Espere o health check em `/api/health` e teste cadastro, upload, download de PDF, recuperação de senha e acesso ao painel administrativo.

O workspace precisa estar em um repositório remoto para o fluxo Git-based do Render. O plano gratuito pode suspender a API e o banco; conte com cold start e limites de retenção/uso do provedor, ou escolha instâncias pagas para operação contínua. Não coloque credenciais no código nem no Git: use apenas os campos de ambiente dos painéis.

## Decisões do MVP

- Um relatório só é concluído quando existe pelo menos um par completo; pares incompletos não entram no PDF. A geração do PDF precede a persistência de `completed`, para não marcar como concluído se a montagem falhar.
- Novos usuários ficam pendentes até um administrador aprová-los; e-mails da allowlist administrativa são aprovados no cadastro para evitar bloqueio do primeiro administrador. A migração adiciona o estado sem desativar contas existentes.
- Fotos são processadas individualmente, corrigidas pela orientação EXIF e reduzidas para no máximo 1280×1280 em JPEG (imagens PNG/WebP com canal alfa têm a transparência composta sobre fundo branco). Arquivos corrompidos ou inválidos retornam erro de validação (`422`).
- Local / Área e legenda pertencem ao domínio do relatório/foto e são persistidos no banco; migrações adicionam as colunas sem remover os registros existentes. Timestamps armazenados sem fuso horário no SQLite são normalizados para UTC na leitura.
- O PDF A4 usa quadros compactos de proporção preservada, mantendo cada par Antes/Depois junto; o layout é otimizado para pelo menos seis fotos por página com legendas curtas ou médias. Textos longos podem ocupar espaço adicional. O rodapé informa a página atual e o total. A logo oficial é carregada de `backend/app/infrastructure/assets/logo_ji.jpg` e pode ser omitida sem impedir a geração se o arquivo não estiver disponível. A data usa `completed_at`, com fallback para `created_at`.
- Banco e storage não compartilham transação. No upload, falha de persistência desfaz a transação e tenta remover o arquivo gravado. Na exclusão, o registro é removido do banco antes do arquivo no storage para evitar referências quebradas; se a limpeza do storage falhar, pode restar um arquivo órfão.
- A recuperação responde de modo neutro para e-mails existentes ou não. O envio via Resend só é ativado quando `VERDE_RESEND_API_KEY` e `VERDE_EMAIL_FROM` estão preenchidos; caso contrário, o adaptador local imprime o token no console para desenvolvimento. O fluxo `/auth/reset` valida o token JWT de recuperação sem aprovar contas pendentes.
- Para testar a recuperação localmente, copie o token exibido no terminal e abra `http://localhost:5173/?reset_token=<TOKEN>`.
- O PDF é retornado diretamente para download, sem salvar uma segunda cópia no servidor. WhatsApp abre o compartilhamento e o usuário anexa o PDF baixado.

## Testes

Na pasta `backend/`: `python -m pytest`.

Na pasta `frontend/`, valide a compilação de produção com `npm run build`.
