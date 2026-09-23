# Logs centralizados

`logs.py` centraliza o envio e a atualização dos registros no Discord, o logger
dos módulos do bot e o acompanhamento dos eventos. Destino atual:
`TICKET_LOG_ID`, padrão `1541537942416400595`.

Tickets, avaliações, falhas de DM de avaliação, primeira escolha de pings,
resumos de campanhas e transcrições de /limpar agora passam por esse módulo.
Seus mecanismos existentes de persistência e recuperação continuam nos serviços.

Novos eventos: entradas/saídas, convites, mensagens editadas/apagadas, exclusões
em lote, mudanças de cargos e castigos de membros, canais e cargos criados,
alterados ou excluídos. Banimentos, desbanimentos e expulsões usam eventos reais
do registro de auditoria para informar responsável e motivo. Outros eventos
não atribuem responsáveis por coincidência: exibem Não identificado.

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
