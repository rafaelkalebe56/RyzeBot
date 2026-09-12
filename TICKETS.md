# Tickets do RyzeBot

## Ativar na Railway

1. No Discord Developer Portal, abra o RyzeBot → Bot → Privileged Gateway Intents. Ative **Message Content Intent**, mantendo **Server Members Intent** ativo.
2. Na Railway, adicione um **Volume ao serviço do RyzeBot**, montado em **/data**. Ele guarda o banco SQLite e os históricos HTML entre reinícios e deploys. Mantenha apenas **uma réplica** do bot. Não execute outra cópia com o mesmo token.
3. Nas variáveis desse serviço, adicione **TICKETS_ENABLED=true** e aplique as alterações. O bot usa automaticamente `RAILWAY_VOLUME_MOUNT_PATH`; não precisa definir DATA_DIR. Não remova o volume nem apague seu conteúdo. Faça backups dele.
4. Garanta ao bot **Ver canais**, **Enviar mensagens**, **Ler histórico**, **Anexar arquivos**, **Inserir links**, **Gerenciar canais** e **Gerenciar cargos**. Para avisar a equipe, deixe o cargo configurado mencionável ou conceda ao bot a permissão de mencionar cargos. Mantenha as permissões existentes das boas-vindas.
5. Deixe o canal de registros visível apenas à equipe e ao bot. Revise também permissões de outros cargos e membros nesse canal. Deixe o painel visível aos membros.
6. Após o deploy, use **/painel_tickets** com uma conta que tenha **Gerenciar servidor**. O painel aparece no canal configurado. Repetir o comando atualiza o painel salvo.

Os tickets ficam desativados por padrão para permitir preparar volume e intent antes de ativar. As boas-vindas continuam funcionando. Na Railway, sem volume, o módulo de tickets recusa iniciar. Em execução local, os dados ficam em `data/`, ignorado pelo Git.

## IDs configurados

| Uso | ID |
| --- | --- |
| Painel | 1541537702107676672 |
| Categoria de abertos | 1541537672063881266 |
| Categoria de arquivados | 1541631057718411284 |
| Cargo da equipe | 1541640875887697970 |
| Registros e avaliações | 1541537942416400595 |

Podem ser alterados pelas variáveis de `.env.example`. Vários cargos da equipe podem ser separados por vírgulas em STAFF_ROLE_IDS. Os emojis próprios estão em `ticket_data.py`.

## Fluxo

- Painel em Components V2, destaque ciano, banner e seleção de Denunciar, Dúvidas, Parceria, Reportar bug, Seja um criador ou Seja um apoiador. Cada opção abre seu formulário.
- Um ticket ativo por pessoa. Autor e equipe configurada têm acesso. O bot menciona o autor na mensagem inicial e avisa a equipe em outra mensagem.
- Nome com estado, categoria e nick: `🟡・apoiador・rafa`, depois `🟢・apoiador・rafa` e `🔴・apoiador・rafa`. Caracteres incompatíveis do nick são normalizados.
- Somente a equipe assume ou encerra. O primeiro clique em Assumir ou a primeira mensagem de um atendente assume o ticket. O autor não assume seu próprio atendimento, mesmo que seja da equipe.
- Encerrar pede motivo e confirmação. O bot bloqueia novas mensagens, gera HTML, envia aos registros e move o canal para os arquivados. O autor perde acesso; a equipe pode ler o canal arquivado. Administradores e dono do servidor mantêm os acessos inerentes ao Discord.
- Na DM, o autor recebe cinco botões, com a estrela própria e notas de 1 a 5. Cada botão abre um comentário obrigatório. Cada atendimento aceita uma avaliação, enviada aos registros. Um botão do Discord comporta um emoji próprio; por isso a nota é o número ao lado da estrela.
- Ver transcript entrega um arquivo HTML para baixar e abrir no navegador. Só o autor pode solicitar essa cópia pela DM. O acesso ao canal arquivado permanece restrito à equipe.
- DM bloqueada é registrada e não impede o arquivamento. Falhas temporárias de criação, encerramento ou envio são tentadas novamente após reinícios e periodicamente.

## Conferência no servidor

1. Abra um ticket com uma conta de membro e confirme que outro membro não consegue vê-lo.
2. Tente abrir um segundo ticket; deve ser recusado.
3. Envie uma mensagem com a equipe e confira o atendente. Teste também Assumir em um novo atendimento.
4. Encerre com motivo: confira HTML nos registros, canal arquivado sem acesso do autor e avaliação na DM.
5. Envie uma nota e comentário; confirme o registro e a recusa de uma segunda avaliação.
6. Reinicie o serviço e confirme que o painel e os botões continuam funcionando.

## Limites

O Discord limita cada categoria a 50 canais. Libere espaço ou configure outra categoria quando necessário; o bot nunca exclui tickets automaticamente. Renomear canais pode sofrer espera imposta pelo Discord; a permissão e o estado são tratados separadamente e o nome é tentado novamente.

O HTML é uma cópia do histórico disponível no momento do encerramento, incluindo respostas completas dos formulários. Textos longos aparecem resumidos no painel para respeitar o limite dos componentes. Mensagens apagadas anteriormente não podem ser recuperadas. Anexos aparecem como links que podem expirar; o canal original permanece arquivado. Arquivos HTML maiores que o limite de envio do servidor deixam o encerramento pendente e exigem intervenção da equipe no volume. O HTML não é publicado em um site.

Verificação automatizada local: `python -m unittest discover -s tests -v`. Os testes usam Discord simulado; a conferência acima valida o funcionamento no servidor real.

Referências: [Volumes da Railway](https://docs.railway.com/volumes), [Interações do discord.py](https://discordpy.readthedocs.io/en/stable/interactions/api.html).
