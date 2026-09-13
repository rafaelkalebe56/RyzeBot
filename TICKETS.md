# Tickets do RyzeBot

## Ativar na Railway

1. No Discord Developer Portal, abra o RyzeBot → Bot → Privileged Gateway Intents. Ative **Message Content Intent**, mantendo **Server Members Intent** ativo.
2. Na Railway, adicione um **Volume ao serviço do RyzeBot**, montado em **/data**. Ele guarda o banco SQLite e os históricos HTML entre reinícios e deploys. Mantenha apenas **uma réplica** do bot. Não execute outra cópia com o mesmo token.
3. Aplique as alterações e aguarde o deploy. Não é necessário configurar uma variável para ativar tickets. O bot usa automaticamente `RAILWAY_VOLUME_MOUNT_PATH`; não precisa definir DATA_DIR. Não remova o volume nem apague seu conteúdo. Faça backups dele.
4. Garanta ao bot **Ver canais**, **Enviar mensagens**, **Ler histórico**, **Anexar arquivos**, **Inserir links**, **Gerenciar canais** e **Gerenciar cargos**. Para avisar a equipe, deixe o cargo configurado mencionável ou conceda ao bot a permissão de mencionar cargos. Mantenha as permissões existentes das boas-vindas.
5. Deixe o canal de registros visível apenas à equipe e ao bot. Revise também permissões de outros cargos e membros nesse canal. Deixe o painel visível aos membros.
6. Ao iniciar, o bot procura o painel no canal configurado. Se já existir, não altera nem envia outro. Se estiver ausente ou for apagado, publica automaticamente. Também confere a cada ciclo de recuperação (aproximadamente 60 segundos), inclusive para recuperar exclusões ocorridas enquanto estava offline. O comando de publicação manual foi removido.

Os tickets iniciam automaticamente. Ative os dois intents antes do deploy para permitir a conexão do bot ao Discord. Na Railway, sem volume, o módulo de tickets recusa iniciar. Em execução local, os dados ficam em `data/`, ignorado pelo Git.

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
- O painel e a abertura do ticket informam que, das **12h às 13h** e das **23h às 8h**, no horário de Brasília, a equipe estará reduzida e o atendimento poderá demorar mais. O aviso é informativo e não bloqueia a abertura de tickets.
- Durante esses horários, o primeiro campo do formulário também mostra “Lembre-se: neste momento a equipe está reduzida e o atendimento pode demorar mais”, antes de enviar o modal. A confirmação de abertura repete o aviso se o horário continuar reduzido.
- Registros de encerramento, avaliações e falhas de DM usam Components V2 com destaque ciano. O HTML aparece como arquivo dentro do registro de encerramento.
- Um ticket ativo por pessoa. Autor e equipe configurada têm acesso. O bot menciona o autor na mensagem inicial e avisa a equipe em outra mensagem.
- Nome com estado, categoria e nick: `🟡・apoiador・rafa`, depois `🟢・apoiador・rafa` e `🔴・apoiador・rafa`. Caracteres incompatíveis do nick são normalizados.
- Somente a equipe assume ou encerra. O primeiro clique em Assumir ou a primeira mensagem de um atendente assume o ticket. O autor não assume seu próprio atendimento, mesmo que seja da equipe.
- Ao assumir por qualquer um desses caminhos, o bot publica um embed ciano com a menção “@atendente assumiu o ticket”. Quem apenas encerra não é identificado como atendente nos registros: sem responsável, o registro informa “Não assumido”.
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
6. Reinicie o serviço e confirme que o painel não é duplicado e os botões continuam funcionando. Apague o painel (também teste exclusão em lote) e confira a reposição automática.

## Limites

O Discord limita cada categoria a 50 canais. Libere espaço ou configure outra categoria quando necessário; o bot nunca exclui tickets automaticamente. Renomear canais pode sofrer espera imposta pelo Discord; a permissão e o estado são tratados separadamente e o nome é tentado novamente.

O HTML reproduz o tema escuro de conversa do Discord, avatares, cores dos nomes, horários em UTC−3, mensagens agrupadas, respostas, Markdown básico, emojis próprios, reações, imagens, vídeos, arquivos, embeds e os componentes utilizados pelo RyzeBot. Os botões são representações visuais, sem executar ações no bot. É uma aproximação visual, não o aplicativo oficial do Discord; algumas formatações avançadas podem diferir.

O histórico inclui as respostas completas dos formulários em uma seção expansível. Textos longos aparecem resumidos no painel para respeitar o limite dos componentes. Mensagens apagadas anteriormente não podem ser recuperadas. Avatares, emojis e mídias são carregados dos domínios de mídia do Discord e precisam de internet; links de anexos podem expirar. O canal original permanece arquivado. Arquivos HTML maiores que o limite de envio do servidor deixam o encerramento pendente e exigem intervenção da equipe no volume. O HTML não é publicado em um site. Históricos já exportados são preservados; o novo visual vale para novos encerramentos.

Um painel já existente é preservado sem edição automática, conforme definido. Para aplicar novos textos e o aviso de horários a um painel antigo, apague apenas a mensagem do painel: o bot a repõe com o modelo atual.

Verificação automatizada local: `python -m unittest discover -s tests -v`. Os testes usam Discord simulado; a conferência acima valida o funcionamento no servidor real.

Referências: [Volumes da Railway](https://docs.railway.com/volumes), [Interações do discord.py](https://discordpy.readthedocs.io/en/stable/interactions/api.html).


## Limite temporário de criação do Discord

Quando a API retorna `RateLimited`, o bot salva o prazo `retry_after` no banco e mantém o formulário na fila. Novos pedidos podem entrar na fila, limitados a um por pessoa; a criação ocorre em sequência. O bot não tenta novamente antes do prazo, mesmo após deploy. Após o prazo, a recuperação automática retoma os pedidos (normalmente no próximo ciclo de 60 segundos).

O membro recebe uma mensagem com o horário relativo da próxima tentativa. Consultar novamente pelo painel informa a espera sem pedir outro formulário. O bot não pode retirar o bloqueio imposto pelo Discord; o prazo pode ser renovado se a API devolver outro limite. O erro de 30333,06 segundos corresponde a aproximadamente 8h25 de espera a partir daquele registro, não a uma espera fixa para todos os tickets.

### Correção da espera indevida

Em discord.py 2.7.1, `Ratelimit.acquire` verifica o tamanho da janela antes de verificar se ainda existem requisições disponíveis. Com `max_ratelimit_timeout=30`, isso pode produzir `RateLimited` localmente mesmo com saldo positivo. `discord_rate_limits.py` corrige apenas a reserva de tokens disponíveis; quando o saldo acaba, o tratamento original e as respostas HTTP 429 continuam sendo respeitados. A dependência está fixada em 2.7.1; ao atualizar, revise essa compatibilidade.

No primeiro início após essa correção, o prazo antigo é invalidado uma única vez para revalidar o pedido pelo limitador HTTP normal. Prazos novos continuam persistidos. O log `ryzebot.http` mostra o código da resposta de criação e os cabeçalhos de limite/restantes/tempo, sem registrar token ou conteúdo do ticket. Os registros antigos, por si só, não contêm o saldo disponível e não comprovam esgotamento real no Discord.

## Emojis de carregamento e horário

- `relogio` (`1548690461982466078`): painel, mensagem inicial dos tickets, lembrete de equipe reduzida após criar e avisos de fila/espera.
- `aguardando` (`1548691281193205861`, animado): mensagem privada em Components V2 “Criando seu ticket…” após enviar o formulário e “Encerrando o ticket e preparando o histórico…” após confirmar o encerramento.
- A mensagem de carregamento é substituída pelo resultado, erro ou aviso de espera. O GIF não permanece girando em uma fila com prazo longo.
- Descrições dos campos do modal mantêm o lembrete em texto, sem código de emoji próprio, pois esse campo não renderiza emojis customizados.
- O painel antigo com o relógio Unicode é atualizado uma única vez para o relógio próprio. Demais painéis existentes continuam preservados.
