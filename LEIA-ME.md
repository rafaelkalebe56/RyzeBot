# RyzeBot

Bot exclusivo do RyzeMC. Ao entrar uma pessoa, atribui Membro, envia boas-vindas no canal com menção real, cartão personalizado e botão de regras, e tenta enviar uma DM. Contas de bots recebem apenas o cargo de bot. Os emojis usados pertencem à aplicação RyzeBot: use o token dessa mesma aplicação.

## Configuração no Discord

1. No Developer Portal, abra o RyzeBot, entre em **Bot** e ative **Server Members Intent**. Para os tickets, ative também **Message Content Intent** e siga [TICKETS.md](TICKETS.md).
2. Instale a aplicação no servidor com os escopos **bot** e **applications.commands**. Permissões: **Ver canais**, **Enviar mensagens**, **Anexar arquivos** e **Gerenciar cargos**.
3. Na lista de cargos do servidor, coloque o cargo do RyzeBot **acima de Membro e do cargo de bot**. Garanta as permissões também no canal de boas-vindas.
4. Os IDs já estão preenchidos. Os links de regras usam o canal `1532183953489006786`.

## Railway

1. Extraia o ZIP e coloque o conteúdo da pasta RyzeBot na raiz de um repositório GitHub privado. Não envie um arquivo `.env`.
2. Na Railway, crie um projeto a partir desse repositório. O Dockerfile instala o necessário e inicia `python bot.py`.
3. Em **Variables**, adicione `DISCORD_TOKEN` com o token do RyzeBot. Os demais valores são opcionais, pois os IDs do seu servidor já estão definidos. Veja `.env.example`.
4. Aplique as alterações e acompanhe os logs até aparecer **RyzeBot conectado**. Mantenha **uma réplica**, sem suspensão automática e sem domínio público ou verificação HTTP: este serviço é um bot conectado ao Discord.
5. Use `/presenca` com uma conta administradora para abrir o painel privado em Components V2. Clique em **Editar pensamento**, preencha o texto e envie. O comando `/previa` foi removido.
6. Faça uma entrada de teste no servidor e confira a menção, cargo e DM. Notificações dependem também das preferências do destinatário; o bot permite somente a menção de quem entrou.

Não execute a cópia local e a Railway simultaneamente: isso pode duplicar boas-vindas. Pare o bot antigo ao migrar. Os comandos converter/voltar não existem nesta versão; a sincronização remove comandos antigos desta mesma aplicação, mas não de outro bot.

## Rodar no Windows

Instale Python 3.12 ou superior, copie `.env.example` para `.env`, preencha o token e execute nesta pasta:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe bot.py
```

## Comportamento e limites

- Só reage a novas entradas enquanto está conectado; não atribui cargos retroativamente.
- DM fechada não bloqueia as outras tarefas. Falta de permissão fica registrada nos logs.
- Se o cartão falhar, tenta enviar as boas-vindas em texto. O avatar padrão aparece se o download do avatar não estiver disponível.
- Nomes longos são reduzidos para caber. A fonte inclui acentos portugueses; alguns símbolos e emojis em nomes podem aparecer como quadrados.
- Canais, cargos e emojis podem ser ajustados em config.py; imagens e fonte ficam em assets.
- O avatar e o banner da aplicação são definidos no Developer Portal; este bot não troca essas imagens automaticamente.
- A integração com Minecraft fica para uma próxima versão.

Documentação consultada: [Components V2 / discord.py](https://discordpy.readthedocs.io/en/stable/interactions/api.html), [Railway — início do serviço](https://docs.railway.com/deployments/start-command), [Railway — variáveis](https://docs.railway.com/variables).


## Presença do bot

`/presenca` é restrito a administradores. O painel é privado; o pensamento configurado fica visível no perfil do bot. O botão **Editar pensamento** abre o formulário com até 128 caracteres. Você pode escrever um emoji comum junto ao texto (por exemplo, `💭 Preparando novidades para o RyzeMC!`). Campo vazio remove o pensamento. Aguarde 15 segundos entre alterações.

O texto é salvo em `presence.json` no diretório de dados, usando o volume da Railway para sobreviver a deploys. A apresentação exata do balão depende do aplicativo do Discord. É uma presença personalizada do bot, não uma edição de perfil de usuário. Não requer novas variáveis.
