# RyzeBot

O bot oficial do servidor **RyzeMC** no Discord. Ele recebe os novos membros, organiza o atendimento por tickets, deixa cada pessoa escolher quais avisos quer receber e ajuda a equipe com registros e moderação.

## O que ele faz

**Boas-vindas**
- Quando alguém entra, o bot envia um cartão de boas-vindas com a foto da pessoa no canal do servidor e também uma mensagem no privado.
- Dá automaticamente o cargo de membro (ou o cargo de bot, se quem entrou for outro bot).
- Reage com um aceno 👋 na mensagem de boas-vindas.

**Tickets de atendimento**
- Um painel onde o membro escolhe o assunto: Denunciar, Dúvidas, Parceria, Reportar bug, Seja um criador ou Seja um apoiador.
- Cada pessoa pode ter um ticket aberto por vez, e só ela e a equipe veem o canal.
- A equipe assume e encerra o atendimento. Ao encerrar, o bot guarda a conversa inteira em um arquivo HTML, arquiva o canal e pede uma avaliação de 1 a 5 estrelas no privado.
- Avisa nos horários em que a equipe está reduzida (12h às 13h e 23h às 8h, horário de Brasília).

**Escolha de notificações (pings)**
- Um painel onde cada membro escolhe quais cargos de aviso quer receber, e pode adicionar ou remover quando quiser.

**Restauração de cargos**
- Se alguém sai do servidor e volta depois, o bot devolve os cargos que a pessoa tinha.

**Registros (logs)**
- Anota no canal da equipe quem entrou e saiu, convites usados, mensagens editadas e apagadas, mudanças de cargos e de canais, banimentos e castigos (com quem fez e o motivo, quando o Discord informa).

**Comandos**

| Comando | Para quem | O que faz |
| --- | --- | --- |
| `/limpar` | Apenas pessoas autorizadas | Apaga mensagens do canal e salva uma cópia da conversa nos registros antes |
| `/estatisticas` | Apenas o fundador | Mostra quantas pessoas têm cada cargo de aviso e permite enviar lembretes |
| `/presenca` | Administradores | Muda o "pensamento" (status) que aparece no perfil do bot |

## Como funciona por dentro

O bot é feito em **Python**, com a biblioteca **discord.py**. Os dados (tickets, cargos salvos, avaliações) ficam guardados em um volume permanente, então nada se perde quando o bot reinicia.

| Arquivo | Para que serve |
| --- | --- |
| `bot.py` | Arquivo principal, liga tudo e responde aos eventos do servidor |
| `config.py` | Configurações do servidor (canais, cargos, cores) |
| `messages.py` | Mensagens de boas-vindas |
| `cards.py` | Cria o cartão de imagem de boas-vindas |
| `tickets.py`, `ticket_views.py`, `ticket_data.py`, `transcripts.py` | Sistema de tickets e histórico em HTML |
| `pings.py` | Painel de notificações e estatísticas |
| `cleanup.py` | Comando `/limpar` |
| `role_restore.py` | Restauração de cargos |
| `logs.py` | Registros completos do servidor |
| `presence.py` | Status do bot |
| `discord_rate_limits.py` | Correção para esperas indevidas do Discord |
| `assets/` | Imagens usadas pelo bot (cartão de boas-vindas e painéis) e a fonte |
| `identidade/` | Imagens principais do bot (avatar e banner) |
| `tests/` | Testes automáticos |

Cada parte maior tem um guia próprio com mais detalhes: [TICKETS.md](TICKETS.md), [LOGS.md](LOGS.md), [PINGS.md](PINGS.md) e [LIMPAR.md](LIMPAR.md).

## Como rodar

Você precisa de Python 3.12 e de um bot criado no [Discord Developer Portal](https://discord.com/developers/applications).

1. No portal, abra o seu bot → **Bot** e ative **Server Members Intent** e **Message Content Intent**.
2. Instale as dependências:

   ```
   pip install -r requirements.txt
   ```

3. Copie o arquivo `.env.example` para `.env` e preencha o `DISCORD_TOKEN` e os IDs do seu servidor (canais, cargos e categorias).
4. Inicie o bot:

   ```
   python bot.py
   ```

Também dá para rodar com Docker (já tem um `Dockerfile` pronto). Em um servidor de hospedagem, como a Railway, use um **volume permanente** montado em `/data`: sem ele, tickets e notificações não iniciam, para não perder dados.

**Nunca publique o seu token.** O arquivo `.env` já está no `.gitignore` para isso.

## Testes

O projeto tem testes automáticos que simulam o Discord para conferir tickets, notificações, registros, limpeza, restauração de cargos e outros pontos. **Os testes foram feitos pelo Claude.**

```
python -m unittest discover -s tests -v
```

## Como foi feito

A maior parte do bot foi feita por mim, estudando a documentação do discord.py e as bibliotecas de Discord.

Para algumas partes eu usei ajuda de IA: o **GPT Plus** e o **Claude Free**. Elas me ajudaram principalmente com o que eu não domino, como a transcrição dos tickets em HTML, e com outros detalhes pontuais. Os testes automáticos foram feitos pelo Claude, a IA da Anthropic.

Documentação que usei para estudar:
- discord.py: https://discordpy.readthedocs.io

## Créditos

- Feito para o servidor RyzeMC.
- A fonte DejaVu Sans usada nos cartões tem licença própria, em `assets/FONT-LICENSE.txt`.
