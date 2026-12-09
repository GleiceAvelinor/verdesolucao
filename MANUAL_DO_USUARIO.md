# Manual do Usuário — Verde Soluções

Este manual explica como prestadores registram serviços e como administradores autorizam contas e consultam os dados do sistema.

**Sistema desenvolvido por Gleice Avelino.**

## 1. Acesso ao sistema

Abra o endereço web fornecido pela empresa. O sistema funciona em celular e computador; no celular, o fluxo foi pensado para uso na vertical.

### Criar uma conta de prestador

1. Na tela de acesso, selecione **Criar uma conta**.
2. Informe seu e-mail e uma senha com pelo menos 8 caracteres.
3. Após o cadastro, aguarde a autorização do administrador. A criação da conta não libera o acesso imediatamente.
4. Depois de autorizado, entre com o mesmo e-mail e senha.

Se tentar entrar antes da autorização, o sistema informa que a conta está pendente. Não é necessário criar outro cadastro. Contas administrativas configuradas pela empresa são autorizadas automaticamente.

### Recuperar a senha

1. Na tela de acesso, selecione **Esqueci minha senha**.
2. Informe o e-mail cadastrado e solicite as instruções.
3. Em produção, abra o e-mail recebido e siga o link para definir uma nova senha.

Por segurança, o sistema não revela se um endereço está ou não cadastrado.

No desenvolvimento local, se o Resend não estiver configurado com ambos `VERDE_RESEND_API_KEY` e `VERDE_EMAIL_FROM`, nenhum e-mail é enviado: o token de recuperação aparece no terminal do backend. Para enviar e-mails localmente, preencha `VERDE_RESEND_API_KEY` e `VERDE_EMAIL_FROM` em `backend/.env` com uma chave e um remetente verificado no Resend; mantenha `VERDE_FRONTEND_URL=http://localhost:5173` e reinicie o backend.

## 2. Guia do prestador

### Cadastrar ou selecionar um cliente

1. Entre na conta e selecione **Novo relatório**.
2. Escolha um cliente da lista; ou abra **Cadastrar novo cliente**.
3. Para um novo cliente, informe o nome e, se desejar, o telefone. Selecione **Adicionar** e confirme que ele ficou selecionado no formulário.

Os clientes ficam associados à conta do prestador que os cadastrou.

### Criar um relatório

1. Informe o cliente e o título do serviço.
2. Preencha **Local / Área** (opcional), por exemplo: “Jardim frontal” ou “Área da piscina”.
3. Escreva uma descrição curta do serviço, se necessário.
4. Selecione **Continuar para fotos**. O relatório será criado como rascunho.

### Registrar fotos Antes e Depois

1. Ao abrir um rascunho sem fotos, a **Etapa 1** já é exibida pronta para preenchimento. Adicione uma foto em **ANTES** e outra em **DEPOIS**.
2. Use **Legenda / Identificação da foto** para explicar o que aparece na imagem. Exemplo: “Canteiro da entrada antes da poda”.
3. Se o serviço tiver outros locais ou etapas, selecione **Adicionar etapa** e repita o processo.
4. Selecione **Salvar fotos** para enviar as imagens. As legendas são enviadas junto com cada foto.

São aceitas imagens JPEG, PNG ou WebP de até 12 MB cada. As imagens são corrigidas pela orientação da câmera, redimensionadas e comprimidas durante o envio.

O botão **Salvar alterações** grava o título, a descrição, o Local / Área e as legendas das fotos que já foram enviadas, preservando as legendas digitadas para fotos ainda não enviadas. Para fotos novas ou substituídas, selecione **Salvar fotos**; a legenda é salva com o arquivo.

### Revisar e gerar o PDF

1. Confira o Local / Área, as fotos e as legendas no detalhe do relatório.
2. No rascunho, corrija o título, a descrição, o Local / Área e as legendas. Toque em uma foto salva para substituí-la ou use **Excluir foto Antes/Depois** para removê-la; o sistema pedirá confirmação e a exclusão será imediata. Use **Salvar alterações** para gravar os textos e **Salvar fotos** para enviar fotos novas ou substituídas.
3. É necessário ter ao menos um par completo, com uma foto Antes e uma Depois. Fotos ainda não enviadas não entram no relatório.
4. Selecione **Gerar PDF**. O relatório será concluído e o arquivo será baixado.
5. Para um relatório concluído, use **Baixar PDF** para obter outra cópia ou **Compartilhar PDF pelo WhatsApp** para compartilhá-lo. Se encontrar um erro, selecione **Editar relatório** para reabri-lo, faça as correções e gere o PDF novamente.

O PDF apresenta os dados do serviço, a logo da empresa e os pares Antes/Depois. Se uma legenda estiver vazia, ela não aparece no documento.

**Importante:** ao reabrir um relatório concluído, ele volta para rascunho até que o novo PDF seja gerado. Os arquivos PDF já baixados não são alterados; baixe ou compartilhe novamente a versão atualizada.

### Consultar relatórios

Na tela **Relatórios**, selecione um item para abrir seus detalhes. O status indica se ele está como **Rascunho** ou **Concluído**.

## 3. Guia do administrador

O painel é restrito às contas administrativas configuradas pela empresa. Se o botão **Painel admin** não aparecer, solicite ao responsável técnico que confira a configuração de `VERDE_ADMIN_EMAILS`.

### Autorizar um prestador

1. Entre com a conta administrativa.
2. Abra **Painel admin** na tela de relatórios ou pela navegação inferior.
3. Na seção **Contas e autorizações**, localize o e-mail com status **Pendente**.
4. Selecione **Autorizar**. O status será atualizado para **Autorizada**.
5. O prestador poderá entrar usando o e-mail e a senha escolhidos no cadastro.

O painel não envia uma notificação automática ao prestador após a autorização; avise-o pelo canal habitual da empresa.

### Consultar dados

O painel mostra totais de prestadores, contas pendentes, clientes, relatórios, rascunhos e relatórios concluídos. Também permite:

- Filtrar relatórios e clientes por prestador.
- Filtrar relatórios por cliente.
- Navegar pelas páginas de resultados de relatórios.
- Atualizar os dados com **Atualizar**.
- Baixar um arquivo CSV usando **Exportar CSV**.
- Consultar dados de contato dos clientes e o status dos relatórios.

O painel administrativo é de consulta para clientes e relatórios: não permite editar ou excluir esses registros. Fotos e PDFs não são exibidos nem incluídos na exportação CSV.

## 4. Dúvidas e problemas comuns

- **“A conta aguarda autorização”**: solicite a liberação ao administrador e tente entrar novamente depois.
- **Sessão expirada**: por segurança, o acesso expira após 12 horas; quando isso acontecer, o sistema retorna automaticamente à tela de login para você entrar novamente.
- **Não consigo gerar o PDF**: confirme que enviou pelo menos um par completo de fotos Antes/Depois e salvou todas as fotos selecionadas.
- **A imagem foi recusada**: use JPEG, PNG ou WebP e mantenha o arquivo abaixo de 12 MB.
- **Compartilhamento no WhatsApp**: em celulares compatíveis, o sistema abre o menu de compartilhamento nativo com o PDF pronto; em navegadores sem suporte ao envio de arquivos, o PDF é baixado e o WhatsApp é aberto para você anexar o arquivo manualmente.
- **Preciso corrigir um relatório concluído**: abra o relatório, selecione **Editar relatório**, salve as alterações e gere um novo PDF.
- **Não vejo o painel administrativo**: somente e-mails autorizados pela configuração administrativa têm acesso.

## 5. Boas práticas

- Confirme o cliente e o Local / Área antes de gerar o PDF.
- Tire fotos nítidas, com enquadramento semelhante para Antes e Depois.
- Evite incluir pessoas, placas ou informações pessoais nas fotos sem necessidade.
- Confira as legendas e a descrição do serviço antes de concluir.
- Mantenha sua senha em segurança e não compartilhe sua sessão.
