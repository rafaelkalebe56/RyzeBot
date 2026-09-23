"""Central destination for Discord audit records and rotating runtime logs."""
import asyncio
import logging
import time
import os
import contextlib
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
        self.audit_seen = set()
        self.worker = None
        self.since = discord.utils.utcnow()
        self.announced = False

    async def start(self, guild):
        if not self.announced:
            revision = os.getenv('RAILWAY_GIT_COMMIT_SHA', 'não informado')[:12]
            allowed = guild.me.guild_permissions.view_audit_log
            await self.emit('⚙️ Sistema de logs iniciado', f'**Versão:** auditoria-v3\n**Deploy:** `{revision}`\n**Ver registro de auditoria:** {"Permitido" if allowed else "SEM PERMISSÃO — ative no cargo do bot"}\nCargos e canais usam o responsável fornecido pela auditoria do Discord.')
            get_logger('ryzebot.logs').info('auditoria-v3 deploy=%s acesso_auditoria=%s', revision, allowed)
            self.announced = True
        if self.worker is None or self.worker.done():
            self.worker = asyncio.create_task(self.poll(guild))

    async def poll(self, guild):
        # Recover events missed by the gateway; use entry IDs to avoid duplicates.
        while True:
            if guild.me and guild.me.guild_permissions.view_audit_log:
                try:
                    checkpoint = discord.utils.utcnow()
                    async for entry in guild.audit_logs(limit=None, after=self.since, oldest_first=True):
                        await self.audit_entry(entry)
                    from datetime import timedelta
                    self.since = checkpoint - timedelta(seconds=60)
                except (discord.HTTPException, discord.RateLimited):
                    get_logger('ryzebot.logs').exception('Consulta da auditoria falhou; nova tentativa em 30 segundos')
            await asyncio.sleep(30)

    async def stop(self):
        if self.worker:
            self.worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self.worker

    async def audit_entry(self, entry):
        titles = {
            'ban': '🔨 Membro banido', 'unban': '🔓 Banimento removido', 'kick': '📤 Membro expulso',
            'member_role_update': '🏷️ Cargos do membro alterados', 'member_update': '👤 Membro atualizado',
            'channel_create': '➕ Canal criado', 'channel_delete': '➖ Canal excluído', 'channel_update': '⚙️ Canal alterado',
            'role_create': '➕ Cargo criado', 'role_delete': '➖ Cargo excluído', 'role_update': '⚙️ Cargo alterado',
            'overwrite_create': '🔐 Permissão adicionada', 'overwrite_update': '🔐 Permissão alterada',
            'overwrite_delete': '🔐 Permissão removida',
            'message_delete': '🛡️ Exclusão registrada na auditoria', 'message_bulk_delete': '🛡️ Limpeza registrada na auditoria',
        }
        action = entry.action.name
        if action not in titles or entry.id in self.audit_seen:
            return
        # /limpar already publishes its own authoritative actor and transcript.
        if action.startswith('message_') and entry.user_id == getattr(self.bot.user, 'id', None):
            return
        self.audit_seen.add(entry.id)
        if len(self.audit_seen) > 2000:
            self.audit_seen = set(sorted(self.audit_seen)[-1000:])
        uid = entry.user_id
        target_id = getattr(entry.target, 'id', None)
        actor = f'<@{uid}> (`{uid}`)' if uid else 'Não fornecido pelo Discord'
        target = f'{safe(entry.target,150)} (`{target_id}`)' if target_id else 'Não fornecido'
        details = [f'**Responsável:** {actor}', f'**Alvo:** {target}', f'**Motivo:** {safe(entry.reason or "Não informado",400)}']
        labels = {'roles':'Cargos', 'timed_out_until':'Castigo até', 'nick':'Apelido', 'name':'Nome',
                  'permissions':'Permissões', 'allow':'Permissões permitidas', 'deny':'Permissões negadas', 'topic':'Descrição'}
        def display(value):
            if isinstance(value, list):
                return ', '.join(f'{safe(v,70)} (`{getattr(v,"id","?")}`)' for v in value)[:700] or 'Nenhum'
            return safe(value,400)
        old, new = dict(entry.before), dict(entry.after)
        if action == 'member_role_update':
            role_mentions = lambda roles: ', '.join(f'<@&{role.id}>' for role in roles) or 'Nenhum'
            member = f'<@{target_id}> (`{target_id}`)' if target_id else 'Não fornecido'
            await self.emit('🏷️ Cargos alterados',
                            f'**Membro:** {member}\n'
                            f'**Adicionados:** {role_mentions(new.get("roles", []))}\n'
                            f'**Removidos:** {role_mentions(old.get("roles", []))}\n'
                            f'**Responsável:** {actor}')
            return
        for key in sorted(old.keys() | new.keys()):
            if old.get(key) != new.get(key):
                details.append(f'**{labels.get(key,key)}:** {display(old.get(key))} → {display(new.get(key))}')
        if action.startswith('message_'):
            extra = entry.extra
            details.append(f'**Canal:** <#{getattr(getattr(extra,"channel",None),"id","?")}>\n**Quantidade:** {getattr(extra,"count","Não disponível")}\n-# O Discord não fornece os IDs das mensagens nesta entrada; ela não é atribuída a uma mensagem específica.')
        details.append(f'-# Auditoria `{entry.id}`')
        await self.emit(titles[action], '\n'.join(details))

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
