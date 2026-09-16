import asyncio
import json
import logging
import re
import sqlite3
import unicodedata
import time
import math
from collections import defaultdict
import discord
import config as c
from ticket_data import Store, CATEGORIES, now, CLOCK
from ticket_views import Panel, TicketView, RatingView, LogView, safe, reply, reduced_staff, REDUCED_NOW
from transcripts import export_html


class CreationDelayed(Exception):
    def __init__(self, until):
        self.until = until
        super().__init__(f'Criação em espera até {until}')


class Tickets:
    def __init__(self, bot, folder=None):
        self.bot = bot
        self.log = logging.getLogger('ryzebot.tickets')
        self.folder = folder or c.DATA_DIR
        self.store = Store(self.folder)
        if self.store.setting('creation_cooldown_version') != '2':
            # Old deadlines can originate from the available-token bug. Revalidate
            # once through the normal HTTP limiter; never discard a new confirmed wait.
            self.store.setting('creation_retry_at',0)
            self.store.setting('creation_cooldown_version','2')
        (self.folder / 'transcripts').mkdir(exist_ok=True)
        self.locks = defaultdict(asyncio.Lock)
        self.users = defaultdict(asyncio.Lock)
        self.panel_lock = asyncio.Lock()
        self.creation_lock = asyncio.Lock()
        self.worker = None
        self.panel_audited = False
        self.renames = {}
        self.pending_refresh = {t['id'] for t in self.store.rows() if t['state'] in ('open','claimed','closed')}

    def register(self):
        for view in (Panel(self), TicketView(self), RatingView(self)):
            self.bot.add_view(view)

    def is_staff(self, member):
        return (isinstance(member, discord.Member) and member.guild.id == c.GUILD_ID
                and not member.bot and any(r.id in c.STAFF_ROLE_IDS for r in member.roles))

    def transcript_path(self, ticket_id):
        return self.folder / 'transcripts' / f'ticket-{int(ticket_id):04d}.html'

    def creation_wait_message(self):
        until = float(self.store.setting('creation_retry_at') or 0)
        if time.time() < until:
            return f'{CLOCK} O Discord limitou temporariamente a criação de tickets. Seu pedido foi salvo e tentarei novamente <t:{math.ceil(until)}:R>. Não precisa preencher outro formulário.'
        return f'{CLOCK} Seu pedido já está na fila de criação. Vou recuperar o ticket automaticamente; não precisa preencher outro formulário.'

    def channel_name(self, ticket):
        name = unicodedata.normalize('NFKD',ticket['owner_name']).encode('ascii','ignore').decode().lower()
        name = re.sub(r'[^a-z0-9_-]', '-', name).strip('-')[:36] or str(ticket['owner_id'])
        marker = '🔴' if ticket['state']=='closed' else '🟢' if ticket['assignee_id'] else '🟡'
        return f"{marker}・{ticket['category']}・{name}"

    def overwrites(self, guild, owner=None, archived=False, locked=False):
        result = {guild.default_role: discord.PermissionOverwrite(view_channel=False)}
        bot = guild.me
        result[bot] = discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True,
                                                  attach_files=True,embed_links=True,manage_channels=True,manage_messages=True)
        for role_id in c.STAFF_ROLE_IDS:
            role = guild.get_role(role_id)
            if role is None or role.is_default():
                raise ValueError('Cargo da equipe inválido')
            result[role] = discord.PermissionOverwrite(view_channel=True,send_messages=not (archived or locked),
                    read_message_history=True,attach_files=True,embed_links=True,create_public_threads=False,create_private_threads=False)
        if owner:
            result[owner] = discord.PermissionOverwrite(view_channel=not archived,send_messages=not (archived or locked),
                    read_message_history=not archived,attach_files=not archived,embed_links=not archived,
                    create_public_threads=False,create_private_threads=False,send_messages_in_threads=False)
        return result

    async def channel(self, guild, channel_id):
        return guild.get_channel(channel_id) or await guild.fetch_channel(channel_id)

    async def preflight(self, guild):
        roles = [guild.get_role(x) for x in c.STAFF_ROLE_IDS]
        if not roles or any(r is None or r.is_default() for r in roles):
            raise ValueError('Configure os cargos da equipe')
        if not self.bot.intents.message_content:
            raise ValueError('Message Content Intent necessário para o histórico')
        if not guild.me.guild_permissions.manage_channels:
            raise ValueError('Falta Gerenciar canais')
        for cat_id in (c.TICKET_OPEN_CATEGORY_ID,c.TICKET_ARCHIVE_CATEGORY_ID):
            cat = await self.channel(guild,cat_id)
            if not isinstance(cat,discord.CategoryChannel):
                raise ValueError('Categoria configurada inválida')
            if len(cat.channels)>=50:
                raise ValueError('Categoria lotada; libere espaço ou configure outra categoria')
        logs = await self.channel(guild,c.TICKET_LOG_ID)
        p = logs.permissions_for(guild.me)
        if not (p.view_channel and p.send_messages and p.attach_files and p.read_message_history):
            raise ValueError('Faltam permissões no canal de registros')
        if logs.permissions_for(guild.default_role).view_channel:
            raise ValueError('O canal de registros precisa ser privado para a equipe')

    def is_panel(self, message):
        def matches(components):
            return any(item.get('custom_id') == 'ryze:tickets:category:v1'
                       or matches(item.get('components', [])) for item in components)
        return message.author.id == self.bot.user.id and matches([x.to_dict() for x in message.components])

    async def ensure_panel(self):
        guild = self.bot.get_guild(c.GUILD_ID)
        if guild is None:
            return
        async with self.panel_lock:
            channel = await self.channel(guild, c.TICKET_PANEL_ID)
            permissions = channel.permissions_for(guild.me)
            if not (permissions.view_channel and permissions.read_message_history):
                raise ValueError('Preciso ver o canal e ler o histórico para localizar o painel sem duplicá-lo')
            saved = self.store.setting('panel_message')
            if saved and self.panel_audited:
                try:
                    message = await channel.fetch_message(int(saved))
                    if self.is_panel(message):
                        await self.upgrade_panel_clock(message)
                        return
                except discord.NotFound:
                    pass
            # Search all history when the saved ID is absent/stale, including after a crash.
            kept = None
            async for message in channel.history(limit=None, oldest_first=True):
                if self.is_panel(message):
                    if kept is None:
                        kept = message
                    else:
                        try:
                            await message.delete()
                        except discord.NotFound:
                            pass
            self.panel_audited = True
            if kept is not None:
                await self.upgrade_panel_clock(kept)
                self.store.setting('panel_message', kept.id)
                return
            attachment = discord.File(c.BASE / 'assets' / 'ticket-panel.png')
            try:
                message = await channel.send(view=Panel(self), file=attachment,
                                             allowed_mentions=discord.AllowedMentions.none())
            finally:
                attachment.close()
            self.store.setting('panel_message', message.id)
            self.log.info('Painel de tickets publicado automaticamente: %s', message.id)

    async def check_panel(self):
        try:
            await self.ensure_panel()
        except Exception:
            self.log.exception('Não consegui conferir o painel; tentarei novamente automaticamente')

    async def upgrade_panel_clock(self,message):
        # Upgrade only panels containing the previous Unicode clock, once.
        content = str([x.to_dict() for x in message.components])
        if '🕒' in content or ('Staff reduzida agora' in content) != reduced_staff():
            await message.edit(view=Panel(self),allowed_mentions=discord.AllowedMentions.none())

    async def on_panel_delete(self, guild_id, channel_id):
        if guild_id == c.GUILD_ID and channel_id == c.TICKET_PANEL_ID:
            await self.check_panel()

    async def create(self, interaction, category, answers):
        if interaction.guild_id!=c.GUILD_ID or category not in CATEGORIES or interaction.user.bot:
            return await reply(interaction,'Use o painel oficial do RyzeMC.')
        if len(answers)!=len(CATEGORIES[category][3]) or not all(a.strip() for a in answers):
            return await reply(interaction,'Preencha todas as respostas.')
        async with self.users[interaction.user.id]:
            current = self.store.active(c.GUILD_ID,interaction.user.id)
            if current:
                if current['state']=='creating':
                    return await reply(interaction,self.creation_wait_message())
                return await reply(interaction,f"Você já tem um atendimento em andamento{': <#'+str(current['channel_id'])+'>' if current['channel_id'] else '.'}")
            try:
                await self.preflight(interaction.guild)
                ticket = self.store.create(c.GUILD_ID,interaction.user.id,interaction.user.display_name,category,answers)
            except sqlite3.IntegrityError:
                return await reply(interaction,'Você já tem um ticket em andamento.')
            try:
                await self.finish_create(ticket, interaction.guild, interaction.user)
                ticket = self.store.get(ticket['id'])
                notice = f'\n{REDUCED_NOW}' if reduced_staff() else ''
                await reply(interaction,f"Seu ticket foi criado: <#{ticket['channel_id']}>{notice}")
            except CreationDelayed as error:
                await reply(interaction,self.creation_wait_message())
            except Exception:
                self.log.exception('Criação pendente: ticket %s',ticket['id'])
                await reply(interaction,'A criação ficou pendente. Vou tentar recuperar o ticket automaticamente; não é necessário enviar outro formulário.')

    async def finish_create(self, ticket, guild, owner=None):
        # The cooldown is persisted so a deploy cannot reset Discord's deadline.
        async with self.creation_lock:
            until = float(self.store.setting('creation_retry_at') or 0)
            if time.time() < until:
                raise CreationDelayed(until)
            try:
                await self._finish_create(ticket,guild,owner)
            except discord.RateLimited as error:
                until = time.time() + math.ceil(error.retry_after) + 1
                self.store.setting('creation_retry_at',until)
                self.log.warning('Criação pausada por limite do Discord por %.0f segundos; ticket %s salvo na fila.',error.retry_after,ticket['id'])
                raise CreationDelayed(until) from error

    async def _finish_create(self, ticket, guild, owner=None):
        marker = f"RyzeBot ticket:{ticket['id']} owner:{ticket['owner_id']}"
        channel = guild.get_channel(ticket['channel_id']) if ticket['channel_id'] else None
        if channel is None:
            channels = await guild.fetch_channels()
            channel = next((ch for ch in channels if getattr(ch,'topic',None)==marker),None)
        if owner is None:
            try:
                owner = guild.get_member(ticket['owner_id']) or await guild.fetch_member(ticket['owner_id'])
            except discord.NotFound:
                self.store.update(ticket['id'],state='failed')
                return
        if channel is None:
            cat = await self.channel(guild,c.TICKET_OPEN_CATEGORY_ID)
            channel = await guild.create_text_channel(self.channel_name(ticket),category=cat,topic=marker,
                        overwrites=self.overwrites(guild,owner),reason='Novo atendimento RyzeBot')
        self.store.update(ticket['id'],channel_id=channel.id)
        message = None
        async for old in channel.history(limit=20):
            if old.author.id==self.bot.user.id and any(a.filename=='ticket-open.png' for a in old.attachments):
                message=old
                break
        ready = dict(ticket,state='open',channel_id=channel.id)
        if message is None:
            message = await channel.send(view=TicketView(self,ready),file=discord.File(c.BASE/'assets'/'ticket-open.png'),
                        allowed_mentions=discord.AllowedMentions(users=[owner],roles=False,everyone=False))
            mentions = ' '.join(f'<@&{role_id}>' for role_id in c.STAFF_ROLE_IDS)
            await channel.send(f'{mentions} Novo atendimento aguardando a equipe.',
                        allowed_mentions=discord.AllowedMentions(users=False,roles=[discord.Object(id=x) for x in c.STAFF_ROLE_IDS],everyone=False))
        self.store.update(ticket['id'],state='open',message_id=message.id)

    async def refresh(self,ticket):
        self.pending_refresh.add(ticket['id'])
        guild = self.bot.get_guild(ticket['guild_id'])
        channel = await self.channel(guild,ticket['channel_id'])
        if ticket['message_id']:
            try:
                message=await channel.fetch_message(ticket['message_id'])
                await message.edit(view=TicketView(self,ticket),allowed_mentions=discord.AllowedMentions.none())
            except discord.NotFound:
                message=await channel.send(view=TicketView(self,ticket),file=discord.File(c.BASE/'assets'/'ticket-open.png'),allowed_mentions=discord.AllowedMentions.none())
                self.store.update(ticket['id'],message_id=message.id)
        self.schedule_name(ticket['id'])
        self.pending_refresh.discard(ticket['id'])

    def schedule_name(self,ticket_id):
        if ticket_id in self.renames and not self.renames[ticket_id].done():
            return
        async def rename():
            try:
                ticket=self.store.get(ticket_id)
                guild=self.bot.get_guild(ticket['guild_id'])
                channel=await self.channel(guild,ticket['channel_id'])
                target=self.channel_name(ticket)
                if channel.name!=target:
                    await channel.edit(name=target,reason='Estado do atendimento')
            except (discord.HTTPException,discord.RateLimited):
                self.log.warning('Nome do ticket %s pendente; nova tentativa automática.',ticket_id)
        self.renames[ticket_id]=asyncio.create_task(rename())

    async def claim(self,ticket_id,staff):
        if not self.is_staff(staff):
            return False
        async with self.locks[ticket_id]:
            ticket=self.store.get(ticket_id)
            if ticket['owner_id']==staff.id:
                return False
            if not self.store.claim(ticket_id,staff.id):
                return False
            try:
                guild=self.bot.get_guild(ticket['guild_id'])
                channel=await self.channel(guild,ticket['channel_id'])
                await channel.send(embed=discord.Embed(description=f'<@{staff.id}> assumiu o ticket.',colour=c.CYAN),
                                   allowed_mentions=discord.AllowedMentions.none())
            except (discord.HTTPException, discord.RateLimited):
                self.log.exception('Atendimento assumido, mas não consegui enviar o aviso no canal')
            try:
                await self.refresh(self.store.get(ticket_id))
            except (discord.HTTPException, discord.RateLimited):
                self.pending_refresh.add(ticket_id)
                self.log.exception('Atendimento assumido; painel será atualizado na recuperação')
            return True

    async def on_message(self,message):
        if message.author.bot or not message.guild or message.guild.id!=c.GUILD_ID or not self.is_staff(message.author):
            return
        ticket=self.store.find('channel_id',message.channel.id)
        if ticket and ticket['state']=='open' and ticket['owner_id']!=message.author.id:
            await self.claim(ticket['id'],message.author)

    async def close_ticket(self,ticket_id,staff,reason):
        if not self.is_staff(staff):
            raise ValueError('Somente a equipe pode encerrar')
        async with self.locks[ticket_id]:
            ticket=self.store.get(ticket_id)
            if ticket['state']=='closed':
                return
            if ticket['state'] not in ('open','claimed','closing'):
                raise ValueError('Ticket indisponível')
            if ticket['state']!='closing':
                self.store.update(ticket_id,state='closing',reason=reason,closed_by=staff.id,closed_at=now())
            await self.finish_close(self.store.get(ticket_id))

    async def finish_close(self,ticket):
        guild=self.bot.get_guild(ticket['guild_id'])
        channel=await self.channel(guild,ticket['channel_id'])
        archive=await self.channel(guild,c.TICKET_ARCHIVE_CATEGORY_ID)
        if not isinstance(archive,discord.CategoryChannel) or (channel.category_id!=archive.id and len(archive.channels)>=50):
            raise ValueError('Categoria de arquivados indisponível ou cheia')
        owner=guild.get_member(ticket['owner_id'])
        if owner is None:
            try: owner=await guild.fetch_member(ticket['owner_id'])
            except discord.NotFound: pass
        # Freeze conversation before exporting. Owner still can read until archival succeeds.
        await channel.edit(overwrites=self.overwrites(guild,owner,locked=True),reason='Preparando encerramento')
        await self.refresh(ticket)
        path=self.transcript_path(ticket['id'])
        if not path.exists():
            await export_html(channel,ticket,path)
        logs=await self.channel(guild,c.TICKET_LOG_ID)
        if logs.permissions_for(guild.default_role).view_channel:
            raise ValueError('Canal de registros não pode ser público')
        if not ticket['log_message_id']:
            if path.stat().st_size>guild.filesize_limit:
                raise ValueError('HTML excede limite de envio do Discord; equipe precisa exportá-lo do volume')
            attachment=discord.File(path)
            try:
                msg=await logs.send(view=LogView(ticket,filename=path.name),file=attachment,allowed_mentions=discord.AllowedMentions.none())
            finally:
                attachment.close()
            self.store.update(ticket['id'],log_message_id=msg.id)
        await channel.edit(category=archive,overwrites=self.overwrites(guild,owner,archived=True),sync_permissions=False,reason='Ticket arquivado — somente equipe')
        self.store.update(ticket['id'],state='closed')
        ticket=self.store.get(ticket['id'])
        await self.refresh(ticket)
        await self.deliver_dm(ticket)

    async def deliver_dm(self,ticket):
        if ticket['dm_message_id'] or ticket['dm_failed']:
            return
        try:
            user=self.bot.get_user(ticket['owner_id']) or await self.bot.fetch_user(ticket['owner_id'])
            dm=await user.create_dm()
            # Reuse an already delivered rating after a crash in the send/save window.
            async for old in dm.history(limit=50):
                if old.author.id==self.bot.user.id and f"#{ticket['id']:04d}" in str([x.to_dict() for x in old.components]):
                    self.store.update(ticket['id'],dm_message_id=old.id)
                    return
            message=await dm.send(view=RatingView(self,ticket),allowed_mentions=discord.AllowedMentions.none())
            self.store.update(ticket['id'],dm_message_id=message.id)
        except discord.Forbidden:
            self.store.update(ticket['id'],dm_failed=1)
            guild=self.bot.get_guild(ticket['guild_id'])
            logs=await self.channel(guild,c.TICKET_LOG_ID)
            await logs.send(view=LogView(ticket,kind='dm_failed'),allowed_mentions=discord.AllowedMentions.none())
        except discord.HTTPException:
            self.log.exception('Avaliação pendente de envio por DM')

    async def deliver_rating(self,ticket_id):
        async with self.locks[ticket_id]:
            ticket=self.store.get(ticket_id)
            if ticket['rating'] is None:
                return
            guild=self.bot.get_guild(ticket['guild_id'])
            if not ticket['rating_logged']:
                try:
                    logs=await self.channel(guild,c.TICKET_LOG_ID)
                    await logs.send(view=LogView(ticket,kind='rating'),allowed_mentions=discord.AllowedMentions.none())
                    self.store.update(ticket_id,rating_logged=1)
                except discord.HTTPException:
                    self.log.exception('Avaliação salva, envio ao canal de registros pendente')
            try:
                user=self.bot.get_user(ticket['owner_id']) or await self.bot.fetch_user(ticket['owner_id'])
                dm=await user.create_dm()
                message=await dm.fetch_message(ticket['dm_message_id'])
                await message.edit(view=RatingView(self,ticket))
            except discord.HTTPException:
                self.log.warning('Não consegui atualizar a mensagem de avaliação')

    async def recover(self):
        guild=self.bot.get_guild(c.GUILD_ID)
        if not guild: return
        for ticket in self.store.rows():
            try:
                if ticket['state']=='creating':
                    if time.time() < float(self.store.setting('creation_retry_at') or 0):
                        continue
                    async with self.users[ticket['owner_id']]:
                        fresh=self.store.get(ticket['id'])
                        if fresh['state']=='creating': await self.finish_create(fresh,guild)
                elif ticket['state']=='closing':
                    async with self.locks[ticket['id']]:
                        fresh=self.store.get(ticket['id'])
                        if fresh['state']=='closing': await self.finish_close(fresh)
                elif ticket['state']=='closed':
                    async with self.locks[ticket['id']]:
                        await self.deliver_dm(self.store.get(ticket['id']))
                    if ticket['rating'] is not None and not ticket['rating_logged']:
                        await self.deliver_rating(ticket['id'])
                if ticket['state'] in ('open','claimed','closed') and ticket['channel_id']:
                    await self.channel(guild,ticket['channel_id'])
                    if ticket['id'] in self.pending_refresh:
                        async with self.locks[ticket['id']]:
                            await self.refresh(self.store.get(ticket['id']))
                    self.schedule_name(ticket['id'])
            except CreationDelayed:
                pass
            except discord.NotFound:
                # A manually removed channel must not permanently block new tickets.
                try: await guild.fetch_channel(ticket['channel_id'])
                except discord.NotFound: self.store.update(ticket['id'],state='missing')
                except discord.HTTPException: pass
            except Exception:
                self.log.exception('Recuperação pendente do ticket %s',ticket['id'])

    def start(self):
        if self.worker and not self.worker.done(): return
        async def run():
            while not self.bot.is_closed():
                await self.check_panel()
                await self.recover()
                await asyncio.sleep(60)
        self.worker=asyncio.create_task(run())

    async def stop(self):
        tasks=[t for t in [self.worker,*self.renames.values()] if t]
        for task in tasks: task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        self.store.db.close()
