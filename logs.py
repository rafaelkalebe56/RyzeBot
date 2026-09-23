"""Central destination for Discord audit records and rotating runtime logs."""
import asyncio
import logging
import time
from logging.handlers import RotatingFileHandler
import discord
import config as c

_deletions = {}


def suppress_delete(message_id):
    now = time.monotonic()
    for mid in list(_deletions):
        if _deletions[mid] < now:
            _deletions.pop(mid, None)
    _deletions[message_id] = now + 300


def consume_delete(message_id):
    return _deletions.pop(message_id, 0) > time.monotonic()


def get_logger(name='ryzebot'):
    return logging.getLogger(name)


def configure():
    folder = c.DATA_DIR / 'logs'
    folder.mkdir(parents=True, exist_ok=True)
    logger = get_logger()
    if not any(getattr(h, '_ryze_file', False) for h in logger.handlers):
        handler = RotatingFileHandler(folder / 'bot.log', maxBytes=2_000_000, backupCount=4, encoding='utf-8')
        handler._ryze_file = True
        handler.setFormatter(logging.Formatter('%(asctime)s [%(levelname)s] %(name)s: %(message)s'))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)


def view(text):
    result = discord.ui.LayoutView(timeout=None)
    result.add_item(discord.ui.Container(discord.ui.TextDisplay(text[:3900]), accent_colour=c.CYAN))
    return result


async def send(channel, *, text=None, view=None, **kwargs):
    if channel is None:
        raise ValueError('Canal de registros indisponível')
    return await channel.send(view=view if view is not None else globals()['view'](text),
                              allowed_mentions=discord.AllowedMentions.none(), **kwargs)


async def edit(message, **kwargs):
    return await message.edit(allowed_mentions=discord.AllowedMentions.none(), **kwargs)


def safe(value, limit=1200):
    return discord.utils.escape_mentions(discord.utils.escape_markdown(str(value)))[:limit]


def invite_delta(before, current):
    if before is None:
        return None
    changes = [(invite, (invite.uses or 0) - before.get(invite.code, invite.uses or 0)) for invite in current]
    increases = [(invite, delta) for invite, delta in changes if delta > 0]
    # Multi-use jumps or multiple changed invites cannot identify a specific join.
    return increases[0][0] if len(increases) == 1 and increases[0][1] == 1 else None


class Logs:
    def __init__(self, bot):
        self.bot = bot
        self.invites = None
        self.lock = asyncio.Lock()

    async def emit(self, title, text):
        content = f'### {title}\n{text}\n-# <t:{int(discord.utils.utcnow().timestamp())}:f>'
        try:
            channel = self.bot.get_channel(c.TICKET_LOG_ID)
            await send(channel, text=content)
        except Exception:
            get_logger('ryzebot.logs').exception('Não consegui publicar o registro: %s', title)
            # Keep the event text available locally when Discord delivery fails.
            folder = c.DATA_DIR / 'logs'
            folder.mkdir(parents=True, exist_ok=True)
            with (folder / 'eventos-nao-enviados.jsonl').open('a', encoding='utf-8') as output:
                import json
                output.write(json.dumps({'content': content}, ensure_ascii=False) + '\n')

    async def snapshot(self, guild):
        async with self.lock:
            try:
                self.invites = {i.code: i.uses or 0 for i in await guild.invites()}
            except (discord.HTTPException, discord.RateLimited):
                self.invites = None
                get_logger('ryzebot.logs').warning('Convites indisponíveis: confira Gerenciar servidor; entradas serão não identificadas.')

    async def joined(self, member):
        async with self.lock:
            try:
                current = await member.guild.invites()
                invite = invite_delta(self.invites, current)
                self.invites = {i.code: i.uses or 0 for i in current}
            except (discord.HTTPException, discord.RateLimited):
                invite = None
                self.invites = None
        attribution = 'Convite não identificado'
        if invite is not None:
            inviter = getattr(invite, 'inviter', None)
            attribution = (f'<@{inviter.id}> (`{inviter.id}`)' if inviter else 'Criador não disponível') + f'\n**Código:** `{safe(invite.code,80)}`'
        await self.emit('📥 Membro entrou', f'**Membro:** <@{member.id}> (`{member.id}`)\n**Convidado por:** {attribution}\n**Conta criada:** <t:{int(member.created_at.timestamp())}:f>')

    async def invite_created(self, invite):
        async with self.lock:
            if self.invites is not None:
                self.invites[invite.code] = invite.uses or 0

    async def invite_deleted(self, invite):
        async with self.lock:
            if self.invites is not None:
                self.invites.pop(invite.code, None)

    async def left(self, member):
        joined = f'<t:{int(member.joined_at.timestamp())}:R>' if member.joined_at else 'Não disponível'
        await self.emit('📤 Membro saiu', f'**Membro:** {safe(member)} (`{member.id}`)\n**Entrada no servidor:** {joined}\n-# Saída não é atribuída automaticamente a uma expulsão.')

    async def member_updated(self, before, after):
        old, new = {r.id for r in before.roles}, {r.id for r in after.roles}
        if old != new:
            added = ', '.join(f'<@&{r}>' for r in sorted(new-old)) or 'Nenhum'
            removed = ', '.join(f'<@&{r}>' for r in sorted(old-new)) or 'Nenhum'
            await self.emit('🏷️ Cargos alterados', f'**Membro:** <@{after.id}> (`{after.id}`)\n**Adicionados:** {added}\n**Removidos:** {removed}\n**Responsável:** Não identificado')
        if before.timed_out_until != after.timed_out_until:
            until = f'<t:{int(after.timed_out_until.timestamp())}:f>' if after.timed_out_until else 'Removido'
            await self.emit('⏳ Castigo alterado', f'**Membro:** <@{after.id}> (`{after.id}`)\n**Até:** {until}\n**Responsável:** Não identificado')

    async def deleted(self, payload):
        if payload.channel_id == c.TICKET_LOG_ID or consume_delete(payload.message_id):
            return
        message = payload.cached_message
        if message and message.author.bot:
            return
        details = (f'**Autor:** <@{message.author.id}> (`{message.author.id}`)\n**Conteúdo:**\n{safe(message.content) or "Sem texto"}\n**Anexos:** {len(message.attachments)}'
                   if message else 'Conteúdo e autor não disponíveis no cache.')
        await self.emit('🗑️ Mensagem apagada', f'**Canal:** <#{payload.channel_id}>\n**Mensagem:** `{payload.message_id}`\n{details}\n**Responsável pela exclusão:** Não identificado')

    async def edited(self, payload):
        if payload.channel_id == c.TICKET_LOG_ID or 'content' not in payload.data:
            return
        old = payload.cached_message
        if (old and old.author.bot) or payload.data.get('author', {}).get('bot'):
            return
        new = payload.data['content']
        if old and old.content == new:
            return
        await self.emit('✏️ Mensagem editada', f'**Canal:** <#{payload.channel_id}>\n**Mensagem:** `{payload.message_id}`\n**Antes:**\n{safe(old.content) if old else "Não disponível no cache"}\n**Depois:**\n{safe(new)}')

    async def structure(self, kind, item, before=None):
        details = f'**Nome:** {safe(item.name)}\n**ID:** `{item.id}`'
        if before:
            changes = []
            for attribute in ('name', 'topic', 'position', 'slowmode_delay', 'nsfw', 'permissions', 'colour', 'mentionable', 'hoist'):
                old, new = getattr(before, attribute, None), getattr(item, attribute, None)
                if old != new:
                    changes.append(f'**{attribute}:** {safe(old,250)} → {safe(new,250)}')
            if getattr(before, 'overwrites', None) != getattr(item, 'overwrites', None):
                changes.append('**Permissões específicas do canal:** alteradas')
            if not changes:
                return
            details += '\n' + '\n'.join(changes)
        await self.emit(kind, details + '\n**Responsável:** Não identificado')
