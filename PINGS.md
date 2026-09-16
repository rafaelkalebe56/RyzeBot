# Preferências de notificações

O painel de Components V2 aparece automaticamente no canal `1549558692658024559`.
O bot procura seu próprio painel, preserva uma cópia e remove duplicatas na primeira
conferência após iniciar. Se o painel for apagado, ele é reconstruído. A conferência
periódica recupera também exclusões ocorridas enquanto o bot estava desconectado.
Mensagens de outros autores não são apagadas. Não há menção a everyone.

Adicionar lista apenas cargos que o membro ainda não tem; Remover lista apenas
os que ele tem. Os menus são privados e aceitam múltiplas escolhas. Receber todos
e Remover todos afetam somente os seis cargos de ping configurados em `pings.py`.
Outros cargos do membro são preservados.

## Estatísticas e lembretes

`/estatisticas` autoriza somente o usuário `1462597159433277627`, inclusive nos
botões de consulta e confirmação. A permissão padrão do comando é Administrador;
a verificação do ID impede outros administradores de usá-lo. A resposta é privada.

Todos os membros são consultados, excluindo bots. A contagem por cargo pode se
sobrepor. Cada grupo possui uma lista paginada. O grupo sem preferências contém
pessoas que não possuem nenhum dos seis cargos.

Preparar lembretes recalcula os destinatários. A confirmação mostra quantas
pessoas podem receber a DM. Somente após confirmar começa o envio, espaçado em
dois segundos e sujeito aos limites do Discord. Antes de cada envio, o bot confere
novamente os cargos. Pessoas que saíram ou já escolheram pings são ignoradas.
Tentativas são persistidas antes do envio e não se repetem automaticamente após
reiniciar. Um novo envio confirmado pode alcançar quem já recebeu um painel e
continua sem cargos: o painel anterior do bot é apagado antes do novo envio, sem
apagar outras mensagens. O ID da mensagem fica salvo; para envios da versão antiga,
o bot procura o último painel próprio no histórico da DM. Falhas e tentativas de
resultado incerto não são repetidas. Uma interrupção não retoma a campanha automaticamente;
é possível preparar outra para pessoas ainda não processadas. Ao terminar, a
confirmação privada é atualizada com o resultado. O último resumo também aparece
em `/estatisticas` e é salvo antes do envio ao canal de logs. Falhas de publicação
nos logs são tentadas novamente a cada minuto, inclusive após reiniciar, sem
reenviar as DMs. Se a confirmação expirar, o resumo continua disponível no comando.

Os controles na DM continuam funcionando após reiniciar. Eles consultam o membro
no servidor para alterar seus cargos. O registro da primeira aquisição via este
sistema informa a origem (DM ou painel do canal), sem marcar ninguém. Se a pessoa
já tinha algum cargo de ping antes da operação, nenhum registro é criado. Uma
aquisição já registrada também não é repetida após remover e readicionar cargos.
Mudanças feitas diretamente pelo onboarding não geram esses registros.

Logs: `1541537942416400595`. Banco persistente: `DATA_DIR/pings.sqlite3`, no mesmo
volume usado pelos tickets. Banner: `assets/ping-panel.png`.

## Permissões

O bot precisa de Gerenciar cargos e estar acima dos seis cargos de ping. Precisa
ver, enviar mensagens, anexar arquivos e ler o histórico no canal do painel, além
de enviar mensagens no canal de logs. Server Members Intent já é usado pelo bot.
Na Railway, mantenha o volume persistente configurado. Sem volume, tickets e
pings não são iniciados para evitar perder registros e repetir envios.

## Tickets

O painel mantém o rodapé com os horários e mostra um aviso adicional com o emoji
`relogio` durante 12h–13h e 23h–8h de Brasília. A conferência a cada minuto atualiza
a mensagem somente quando o estado muda. O painel preserva uma cópia e remove
duplicatas próprias na busca inicial ou quando precisa recuperar seu ID.
