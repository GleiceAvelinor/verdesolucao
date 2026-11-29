# Verde Soluções — Relatórios de Campo

MVP mobile-first para registrar serviços com fotos comparativas Antes/Depois e gerar relatórios PDF.

## Estrutura

- `backend/app/domain`: entidades e regras sem dependência de framework, ORM ou PDF.
- `backend/app/application`: portas e casos de uso explícitos.
- `backend/app/adapters`: endpoints REST, autenticação HTTP, schemas e mapeamento de erros.
- `backend/app/infrastructure`: SQLAlchemy/SQLite, armazenamento local, Pillow e ReportLab.
- `frontend`: aplicação React + TypeScript responsiva, servida por Vite.
- `backend/tests`: testes unitários de regras de domínio.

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

O painel administrativo é somente leitura e protegido no backend por uma allowlist. Defina `VERDE_ADMIN_EMAILS` com um ou mais e-mails separados por vírgula; somente contas cadastradas com esses endereços terão acesso. O painel mostra cadastros, clientes e metadados dos relatórios, permite filtrar por prestador/cliente e exportar CSV; não expõe fotos nem PDFs. Em produção, configure essa variável diretamente no provedor de hospedagem.

## Publicação (Vercel + Render + Supabase + Resend)

Os arquivos `frontend/vercel.json` e `backend/render.yaml` preparam o frontend estático e a API. Para manter dados entre reinicializações, a produção exige PostgreSQL, storage compatível com S3 e e-mail transacional; a API recusa iniciar em produção se essas configurações estiverem ausentes. Use Supabase para PostgreSQL e Storage, e Resend para recuperação por e-mail.

1. Publique o código em um repositório Git e conecte-o ao Render usando `backend/render.yaml`; conclua as variáveis marcadas `sync: false` no painel. O endpoint S3 do Supabase tem o formato `https://<project-ref>.supabase.co/storage/v1/s3`; use as chaves S3 do bucket privado.
2. Crie/conecte o projeto Vercel apontando o Root Directory para `frontend`. Configure `VITE_API_URL` com a URL pública do serviço Render.
3. No Render, configure `VERDE_FRONTEND_URL` com o endereço Vercel e `VERDE_CORS_ORIGINS` com a mesma origem. Configure no Resend um remetente cujo domínio esteja verificado e salve-o em `VERDE_EMAIL_FROM`.
4. Espere o health check em `/api/health` e teste cadastro, upload, download de PDF e recuperação de senha.

O workspace precisa estar em um repositório remoto para o fluxo Git-based do Render. O plano gratuito pode suspender a API e o banco; conte com cold start e limites de retenção/uso do provedor, ou escolha instâncias pagas para operação contínua. Não coloque credenciais no código nem no Git: use apenas os campos de ambiente dos painéis.

## Decisões do MVP

- Um relatório só é concluído quando existe pelo menos um par completo; pares incompletos não entram no PDF. A geração do PDF precede a persistência de `completed`, para não marcar como concluído se a montagem falhar.
- Fotos são processadas individualmente, corrigidas pela orientação EXIF e reduzidas para no máximo 1280×1280 em JPEG.
- Banco e storage não compartilham transação. No upload, falha de persistência desfaz a transação e tenta remover o arquivo gravado.
- A recuperação responde de modo neutro para e-mails existentes ou não. O adaptador inicial imprime o token no console para desenvolvimento; substitua-o por um provedor de e-mail antes de uso público. O fluxo `/auth/reset` consome o token.
- Para testar a recuperação localmente, copie o token exibido no terminal e abra `http://localhost:5173/?reset_token=<TOKEN>`.
- O PDF é retornado diretamente para download, sem salvar uma segunda cópia no servidor. WhatsApp abre o compartilhamento e o usuário anexa o PDF baixado.

## Testes

Na pasta `backend/`: `python -m pytest`.
