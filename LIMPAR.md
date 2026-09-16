# /limpar

Uso: `/limpar quantidade:20` ou `/limpar quantidade:20 membro:@Pessoa`.
A quantidade aceita 1 a 100. Sem membro, usa as mensagens mais recentes; com
membro, procura até essa quantidade dentre as últimas 1.000 mensagens do canal.
A seleção termina no instante do comando: mensagens novas não entram na limpeza.
Mensagens antigas também podem ser apagadas, individualmente, respeitando os
limites de requisições do Discord. Mensagens fixadas entram na seleção normal.

Somente os usuários `1462597159433277627` e `1549538234789527583` podem executar.
Outros usuários, inclusive administradores, são recusados pelo código.
O comando é registrado desabilitado por padrão para membros comuns. Em
Configurações do servidor → Integrações → RyzeBot → /limpar, permita esses dois
usuários. O Discord permite que administradores vejam comandos mesmo quando
restritos; não é possível garantir ocultação para outros administradores. O
bloqueio de execução pelo ID continua valendo independentemente dessa configuração.

O bot precisa ver o canal, ler o histórico e gerenciar mensagens. Nos logs precisa
ver o canal, enviar mensagens e anexar arquivos. DMs e o próprio canal de logs
não aceitam a limpeza. O comando depende do volume persistente, como os tickets.

Antes de apagar, o bot salva HTML e JSON em `DATA_DIR/cleanups` e envia o HTML ao
canal de logs `1541537942416400595`. Se essa publicação falhar, nada é apagado.
O resultado de cada exclusão é salvo em disco. Ao terminar, o mesmo registro recebe
a transcrição atualizada, com estados individuais: exclusão confirmada, já
indisponível, falha não confirmada ou pendente. O resumo efêmero usa Components V2
com container e link para o registro.

Falhas interrompem as próximas exclusões; nunca são contadas como sucesso. Se a
atualização final do log falhar, o resumo avisa e os arquivos finais permanecem no
volume. Em queda abrupta, o log inicial preserva o conteúdo e o JSON permite
consultar até onde o processo avançou. Não há repetição automática das exclusões.
Anexos são representados por links do Discord e podem expirar; não são baixados
integralmente para o HTML. A transcrição captura as mensagens antes da operação.
