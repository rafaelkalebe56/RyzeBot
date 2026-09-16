"""Restricted channel cleanup with an archive written before any deletion."""
import asyncio
import json
import logging
from collections import defaultdict

import discord
import config as c
from transcripts import CSS, esc, message_html, MEDIA_HOSTS

ALLOWED_USERS = {1462597159433277627, 1549538234789527583}
SCAN_LIMIT = 1000
log = logging.getLogger('ryzebot.cleanup')


def container(text, filename=None):
    view = discord.ui.LayoutView(timeout=None)
    items = [discord.ui.TextDisplay(text)]
    if filename:
        items.append(discord.ui.File(f'attachment://{filename}'))
    view.add_item(discord.ui.Container(*items, accent_colour=c.CYAN))
    return view


def render(channel, actor, messages, states):
    hosts = ' '.join('https://' + h for h in MEDIA_HOSTS)
    content = [f'''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src {hosts}; media-src {hosts}; base-uri 'none'; form-action 'none'">
<title>Transcrição de limpeza</title><style>{CSS}</style></head><body><div class="app">
<aside><h2>RyzeMC</h2><div class="channel">#{esc(channel.name)}</div><small>Registro de limpeza</small></aside>
<main><section class="intro"><h1>Transcrição de limpeza</h1>
<p>Responsável: {esc(actor.display_name)} · {actor.id}</p><p>Canal: {channel.id}</p>
<p>Cópia anterior à exclusão. O estado acima de cada mensagem informa o resultado confirmado.</p></section>''']
    labels = {'pending': 'Pendente — ainda não apagada', 'deleted': 'Exclusão confirmada',
              'missing': 'Já não estava disponível', 'failed': 'Exclusão não confirmada'}
    previous = None
    for message in reversed(messages):
        content.append(f'<div class="summary">{labels[states[str(message.id)]]} · ID {message.id}</div>')
        content.append(message_html(message, previous, channel.guild))
        previous = message
    content.append('<footer>Horários em UTC−3. Anexos, avatares e emojis usam links do Discord que podem expirar; arquivos anexados não são armazenados nesta cópia. Conteúdo e formatação representam a captura anterior à limpeza.</footer></main></div></body></html>')
    return ''.join(content)


class Cleanup:
    def __init__(self, bot, folder=None):
        self.bot = bot
        self.folder = (folder or c.DATA_DIR) / 'cleanups'
        self.folder.mkdir(parents=True, exist_ok=True)
        self.locks = defaultdict(asyncio.Lock)

    async def result(self, interaction, text):
        view = container(text)
        if interaction.response.is_done():
            await interaction.edit_original_response(view=view, allowed_mentions=discord.AllowedMentions.none())
        else:
            await interaction.response.send_message(view=view, ephemeral=True, allowed_mentions=discord.AllowedMentions.none())

    async def run(self, interaction, quantity, member=None):
        if interaction.guild_id != c.GUILD_ID or interaction.user.id not in ALLOWED_USERS:
            return await self.result(interaction, 'Você não tem autorização para usar /limpar.')
        channel = interaction.channel
        if not isinstance(channel, (discord.TextChannel, discord.Thread)):
            return await self.result(interaction, 'Use este comando em um canal de texto ou tópico do servidor.')
        if not 1 <= quantity <= 100:
            return await self.result(interaction, 'Escolha uma quantidade de 1 a 100.')
        if channel.id == c.TICKET_LOG_ID:
            return await self.result(interaction, 'O canal de registros é preservado para não apagar as transcrições.')
        if self.locks[channel.id].locked():
            return await self.result(interaction, 'Já existe uma limpeza em andamento neste canal.')
        await interaction.response.defer(ephemeral=True, thinking=True)
        async with self.locks[channel.id]:
            try:
                await self.execute(interaction, quantity, member)
            except Exception:
                log.exception('Falha na limpeza %s; confira o arquivo de estado', interaction.id)
                await self.result(interaction, 'A limpeza foi interrompida. Confira o registro de auditoria antes de repetir o comando.')

    async def execute(self, interaction, quantity, member):
        channel, guild = interaction.channel, interaction.guild
        permissions = channel.permissions_for(guild.me)
        logs = guild.get_channel(c.TICKET_LOG_ID)
        if not all(getattr(permissions, p) for p in ('view_channel', 'read_message_history', 'manage_messages')):
            return await self.result(interaction, 'O bot precisa ver o canal, ler o histórico e gerenciar mensagens.')
        if logs is None:
            return await self.result(interaction, 'Canal de logs indisponível. Nenhuma mensagem foi apagada.')
        lp = logs.permissions_for(guild.me)
        if not all(getattr(lp, p) for p in ('view_channel', 'send_messages', 'attach_files')):
            return await self.result(interaction, 'Faltam permissões para salvar a transcrição nos logs. Nada foi apagado.')
        messages = []
        async for message in channel.history(limit=SCAN_LIMIT if member else quantity, before=discord.Object(id=interaction.id)):
            if member is None or message.author.id == member.id:
                messages.append(message)
            if len(messages) >= quantity:
                break
        if not messages:
            return await self.result(interaction, 'Nenhuma mensagem encontrada para este filtro nas últimas mensagens do canal.')
        states = {str(m.id): 'pending' for m in messages}
        path = self.folder / f'limpeza-{interaction.id}.html'
        state_path = path.with_suffix('.json')
        def save():
            data = dict(channel_id=channel.id, actor_id=interaction.user.id, requested=quantity, states=states)
            tmp = state_path.with_suffix('.tmp')
            tmp.write_text(json.dumps(data), encoding='utf-8')
            tmp.replace(state_path)
        path.write_text(render(channel, interaction.user, messages, states), encoding='utf-8')
        save()
        if path.stat().st_size > guild.filesize_limit:
            return await self.result(interaction, 'A transcrição excede o limite de anexos. Use uma quantidade menor; nada foi apagado.')
        heading = f'### 🧹 Limpeza de mensagens\n**Responsável:** <@{interaction.user.id}>\n**Canal:** <#{channel.id}>\n**Filtro:** ' + (f'<@{member.id}>' if member else 'Todos os membros')
        attachment = discord.File(path)
        try:
            record = await logs.send(view=container(heading + f'\n**Em andamento:** {len(messages)} mensagens selecionadas. A transcrição contém a cópia anterior à exclusão.', path.name),
                                     file=attachment, allowed_mentions=discord.AllowedMentions.none())
        finally:
            attachment.close()
        try:
            for message in messages:
                try:
                    await message.delete(reason=f'/limpar por {interaction.user.id}; registro {record.id}')
                except discord.NotFound:
                    states[str(message.id)] = 'missing'
                except (discord.HTTPException, discord.RateLimited):
                    states[str(message.id)] = 'failed'
                    save()
                    break
                else:
                    states[str(message.id)] = 'deleted'
                save()
        finally:
            counts = {state: list(states.values()).count(state) for state in ('deleted', 'missing', 'failed', 'pending')}
            summary = (f'**Apagadas:** {counts["deleted"]}\n**Já indisponíveis:** {counts["missing"]}\n'
                       f'**Falhas/não confirmadas:** {counts["failed"]}\n**Não processadas:** {counts["pending"]}')
            path.write_text(render(channel, interaction.user, messages, states), encoding='utf-8')
            attachment = discord.File(path)
            published = True
            try:
                await record.edit(view=container(heading + '\n' + summary, path.name), attachments=[attachment], allowed_mentions=discord.AllowedMentions.none())
            except (discord.HTTPException, discord.RateLimited):
                published = False
                log.exception('Resultado final salvo em %s; log inicial %s', path, record.id)
            finally:
                attachment.close()
            note = '' if published else '\n⚠️ Não consegui atualizar o log. O resultado final está salvo no volume do bot; o log contém a cópia anterior.'
            scan = '\n-# Com filtro por membro, a busca considera até 1.000 mensagens recentes.' if member else ''
            await self.result(interaction, '### 🧹 Resultado da limpeza\n' + summary + f'\n[Ver registro]({record.jump_url})' + note + scan)
