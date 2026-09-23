# Logs centralizados

Na inicialização, o canal recebe a versão `auditoria-v3`, o commit informado pela
Railway e o estado de Ver registro de auditoria. Se a versão não aparecer, confira
o deploy ativo e as permissões de envio ao canal. Registros antigos não são editados.
A consulta à auditoria a cada 30 segundos recupera eventos não recebidos pelo
gateway desde a conexão atual. IDs de entradas evitam duplicatas entre os dois caminhos.

`logs.py` centraliza o envio e a atualização dos registros no Discord, o logger
dos módulos do bot e o acompanhamento dos eventos. Destino atual:
`TICKET_LOG_ID`, padrão `1541537942416400595`.

Tickets, avaliações, falhas de DM de avaliação, primeira escolha de pings,
resumos de campanhas e transcrições de /limpar agora passam por esse módulo.
Seus mecanismos existentes de persistência e recuperação continuam nos serviços.

Novos eventos: entradas/saídas, convites, mensagens editadas/apagadas, exclusões
em lote, mudanças de cargos e castigos de membros, canais e cargos criados,
alterados ou excluídos. Banimentos, desbanimentos e expulsões usam eventos reais
do registro de auditoria para informar responsável e motivo. Mudanças de cargos,
castigos, canais e permissões também usam diretamente entradas de auditoria,
sem atribuir ações por coincidência de horário. Ver registro de auditoria é necessário.

Todos usam containers ciano sem notificações. Mensagens do canal de logs e
edições/exclusões individuais de mensagens de bots são ignoradas. Exclusões por
/limpar são suprimidas nos logs individuais durante cinco minutos; a transcrição
e o registro da limpeza continuam sendo enviados normalmente.

Conteúdo anterior de mensagens depende do cache em memória. Se estiver ausente,
o registro informa a limitação. Não há recuperação retroativa de mensagens.
Os novos eventos que falham no envio ficam em `DATA_DIR/logs/eventos-nao-enviados.jsonl`
para consulta, sem reenvio automático. Os registros técnicos ficam em
`DATA_DIR/logs/bot.log`, com rotação de 2 MB e quatro arquivos de reserva, além
do console da Railway. Exceções técnicas completas não são publicadas no Discord.

## Convites

Na conexão o bot captura os usos atuais dos convites. Em cada entrada compara
essa captura com a nova listagem. Só associa um criador quando exatamente um
convite conhecido aumenta exatamente um uso. É uma inferência por contadores,
não um vínculo fornecido pelo Discord. Entradas simultâneas, convites temporários
que desaparecem, links personalizados e ausência de referência/permissão podem
resultar em Convite não identificado. A captura é reiniciada após reconectar;
entradas durante a desconexão não são atribuídas retroativamente.

Permissões: Gerenciar servidor para consultar usos; Gerenciar canais para eventos
de criação/exclusão de convites; Ver registro de auditoria para ações de moderação.
Server Members Intent e Message Content Intent já devem estar ativados.
O canal de logs deve ser privado e permitir ver/enviar mensagens e anexar arquivos.

## Cargos na reentrada

`role_restore.py` salva cargos na saída em `DATA_DIR/member-roles.sqlite3`.
Ignora @everyone, Membros, bots e cargos automáticos gerenciados pelo Discord.
Saídas apenas com Membros não geram snapshot e removem snapshots antigos para
evitar devolver cargos revogados. Membros continua sendo atribuído pelo fluxo normal.

Na reentrada, consulta os cargos atuais e devolve os ausentes individualmente,
preservando cargos do onboarding. O log Membro reentrou e recebeu seus cargos de
volta lista os cargos realmente devolvidos. Cargos inexistentes/gerenciados são
informados como indisponíveis. Cargos acima do bot e falhas ficam pendentes no
banco para recuperação na próxima conexão enquanto o membro estiver presente.
Requer Gerenciar cargos e posição superior aos cargos devolvidos.

Só são conhecidas saídas observadas com o bot conectado e membro em cache;
não há recuperação de saídas anteriores à instalação. Requer volume persistente.

Exclusões feitas por moderadores têm uma entrada separada de auditoria com
responsável, canal e quantidade. O Discord não fornece os IDs das mensagens nessa
entrada, portanto o bot não atribui exclusões individuais por suposição.
