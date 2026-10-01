"""Persistent notification preferences, private owner statistics and DM reminders."""
import asyncio
import contextlib
import logs as audit
import sqlite3
from collections import defaultdict

import discord
import config as c

OWNER_ID = 1462597159433277627
PANEL_ID = 1549558692658024559
LOG_ID = 1541537942416400595
ROLES = {
    1541936647522750615: ('Eventos', '🎉'),
    1541936903518027828: ('Atualizações', '🆕'),
    1541936963655966810: ('Loja', '🛒'),
    1541937027379888248: ('Avisos', '📣'),
    1549578170234183770: ('Sorteios', '🎁'),
    1549578405018607716: ('Spoilers', '👀'),
}
log = audit.get_logger('ryzebot.pings')


def held(member):
    return {r.id for r in member.roles} & ROLES.keys()


def summarize(members):
    groups = {rid: [] for rid in ROLES}
    groups[0] = []
    for member in members:
        if member.bot:
            continue
        selected = held(member)
        for rid in selected or {0}:
            groups[rid].append(member.id)
    return groups


async def respond(interaction, text=None, view=None):
    kwargs = dict(ephemeral=True, allowed_mentions=discord.AllowedMentions.none())
    if text is not None:
        kwargs['content'] = text
    if view is not None:
        kwargs['view'] = view
    if interaction.response.is_done():
        await interaction.followup.send(**kwargs)
    else:
        await interaction.response.send_message(**kwargs)


class Layout(discord.ui.LayoutView):
    def __init__(self, service, *, owner=False, timeout=600):
        super().__init__(timeout=timeout)
        self.service, self.owner = service, owner

    async def interaction_check(self, interaction):
        if self.owner and interaction.user.id != OWNER_ID:
            await respond(interaction, 'Somente o fundador pode usar este painel.')
            return False
        if interaction.guild_id not in (None, c.GUILD_ID):
            await respond(interaction, 'Use o painel do RyzeMC.')
            return False
        return True

    async def on_error(self, interaction, error, item):
        log.error('Falha na interação de pings', exc_info=error)
        await respond(interaction, 'Não consegui concluir. Confira se o bot pode gerenciar os cargos e tente novamente.')


class Action(discord.ui.Button):
    def __init__(self, service, action, label, emoji):
        super().__init__(label=label, emoji=emoji, custom_id=f'ryze:pings:{action}:v1',
                         style=discord.ButtonStyle.secondary)
        self.service, self.action = service, action

    async def callback(self, interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        member = await self.service.member(interaction.user.id)
        if member is None:
            return await respond(interaction, 'Você precisa estar no RyzeMC para escolher seus pings.')
        current = held(member)
        if self.action in ('add', 'remove'):
            options = set(ROLES) - current if self.action == 'add' else current
            if not options:
                return await respond(interaction, 'Você já tem todos os pings.' if self.action == 'add' else 'Você não tem cargos de ping para remover.')
            view = Layout(self.service)
            view.add_item(discord.ui.Container(
                discord.ui.TextDisplay('### Adicionar notificações' if self.action == 'add' else '### Remover notificações'),
                discord.ui.ActionRow(Choice(self.service, self.action, options, interaction.user.id)), accent_colour=c.CYAN))
            return await respond(interaction, view=view)
        await self.service.change(interaction, set(ROLES), self.action == 'all')


class Choice(discord.ui.Select):
    def __init__(self, service, action, options, user_id):
        self.service, self.action, self.user_id = service, action, user_id
        self.allowed = set(options)
        super().__init__(placeholder='Escolha os cargos', min_values=1, max_values=len(options),
                         options=[discord.SelectOption(label=name, emoji=emoji, value=str(rid))
                                  for rid, (name, emoji) in ROLES.items() if rid in options])

    async def callback(self, interaction):
        if interaction.user.id != self.user_id:
            return await respond(interaction, 'Abra o seu próprio menu no painel.')
        await interaction.response.defer(ephemeral=True, thinking=True)
        selected = {int(value) for value in self.values}
        if not selected <= self.allowed:
            return await respond(interaction, 'Seleção inválida. Abra o menu novamente.')
        await self.service.change(interaction, selected, self.action == 'add')


class Panel(Layout):
    def __init__(self, service, *, dm=False):
        super().__init__(service, timeout=None)
        items = []
        if not dm and (c.BASE / 'assets' / 'ping-panel.png').exists():
            items.append(discord.ui.MediaGallery(discord.MediaGalleryItem('attachment://ping-panel.png')))
        items.extend([
            discord.ui.TextDisplay('### Pegue seu pings\nEscolha seus pings no **RyzeMC** para você não perder as novidades!\nVocê pode adicionar ou remover suas preferências quando quiser.'),
            discord.ui.TextDisplay('\n'.join(f'{emoji} **{name}**' for name, emoji in ROLES.values())),
            discord.ui.Separator(),
            discord.ui.ActionRow(Action(service, 'add', 'Adicionar', '🔔'), Action(service, 'remove', 'Remover', '🔕')),
            discord.ui.ActionRow(Action(service, 'all', 'Receber todos', '✅'), Action(service, 'none', 'Remover todos', '✖️')),
            discord.ui.TextDisplay('-# Os menus mostram somente os cargos disponíveis para você. Escolher notificações é opcional.'),
        ])
        self.add_item(discord.ui.Container(*items, accent_colour=c.CYAN))


class PeopleButton(discord.ui.Button):
    def __init__(self, service, title, ids):
        super().__init__(label='Ver pessoas', style=discord.ButtonStyle.secondary)
        self.service, self.title, self.ids = service, title, ids

    async def callback(self, interaction):
        await respond(interaction, view=People(self.service, self.title, self.ids))


class PageButton(discord.ui.Button):
    def __init__(self, target, page, label, disabled):
        super().__init__(label=label, disabled=disabled)
        self.target, self.page = target, page

    async def callback(self, interaction):
        await interaction.response.edit_message(view=People(self.target.service, self.target.title, self.target.ids, self.page),
                                                 allowed_mentions=discord.AllowedMentions.none())


class People(Layout):
    def __init__(self, service, title, ids, page=0):
        super().__init__(service, owner=True)
        self.title, self.ids = title, ids
        pages = max(1, (len(ids) + 19) // 20)
        lines = '\n'.join(f'{index + 1}. <@{uid}> • `{uid}`' for index, uid in enumerate(ids[page*20:(page+1)*20], start=page*20))
        self.add_item(discord.ui.Container(
            discord.ui.TextDisplay(f'### {title}\n{lines or "Nenhuma pessoa."}\n-# Página {page+1}/{pages} • Resultado da consulta.'),
            discord.ui.ActionRow(PageButton(self, page-1, 'Anterior', page == 0), PageButton(self, page+1, 'Próxima', page+1 >= pages)),
            accent_colour=c.CYAN))


class Stats(Layout):
    def __init__(self, service, groups):
        super().__init__(service, owner=True)
        items = [discord.ui.TextDisplay('### Estatísticas de pings\nSomente pessoas; bots não entram na contagem. Uma pessoa pode ter vários pings.')]
        for rid, ids in groups.items():
            title = ROLES[rid][0] if rid else 'Sem cargo de ping definido'
            items.append(discord.ui.Section(discord.ui.TextDisplay(f'**{title}**\n{len(ids)} pessoas'),
                                            accessory=PeopleButton(service, title, ids)))
        items.append(discord.ui.ActionRow(PrepareDM(service)))
        previous = service.last_report()
        if previous:
            items.append(discord.ui.TextDisplay(previous))
        self.add_item(discord.ui.Container(*items, accent_colour=c.CYAN))


class PrepareDM(discord.ui.Button):
    def __init__(self, service):
        super().__init__(label='Preparar lembretes por DM', emoji='✉️')
        self.service = service

    async def callback(self, interaction):
        await interaction.response.defer(ephemeral=True, thinking=True)
        groups = await self.service.groups()
        ids = [uid for uid in groups[0] if self.service.eligible(uid)]
        if not ids:
            return await respond(interaction, 'Nenhum membro elegível: todos escolheram pings ou já receberam uma tentativa de lembrete.')
        view = Layout(self.service, owner=True)
        view.add_item(discord.ui.Container(discord.ui.TextDisplay(
            f'### Confirmar lembretes\nEnviar o painel **Escolha seus pings no RyzeMC** por DM para até **{len(ids)} pessoas** sem cargos de ping?\n'
            'Quem escolher cargos antes do envio será ignorado. Se já enviamos um painel, ele será apagado e substituído por um recente. Outras mensagens serão preservadas.'),
            discord.ui.ActionRow(ConfirmDM(self.service, ids)), accent_colour=c.CYAN))
        await respond(interaction, view=view)


class ConfirmDM(discord.ui.Button):
    def __init__(self, service, ids):
        super().__init__(label='Confirmar envio', style=discord.ButtonStyle.success)
        self.service, self.ids, self.used = service, ids, False

    async def callback(self, interaction):
        async with self.service.locks['campaign']:
            if self.used or (self.service.campaign and not self.service.campaign.done()):
                return await respond(interaction, 'Este envio já foi iniciado. Aguarde o resumo na confirmação ou consulte /estatisticas.')
            await interaction.response.send_message('Envio iniciado. Ao terminar, esta mensagem mostrará o resultado. O resumo também ficará em /estatisticas e no canal de logs.', ephemeral=True,
                                                    allowed_mentions=discord.AllowedMentions.none())
            self.used = True
            self.service.campaign = asyncio.create_task(self.service.send_reminders(self.ids, interaction=interaction))


class Pings:
    def __init__(self, bot, folder=None):
        self.bot = bot
        folder = folder or c.DATA_DIR
        folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(folder / 'pings.sqlite3')
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS acquired (user_id INTEGER PRIMARY KEY, source TEXT, logged INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS deliveries (user_id INTEGER PRIMARY KEY, status TEXT);
            CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY, content TEXT, logged INTEGER DEFAULT 0);
        ''')
        if 'message_id' not in {row[1] for row in self.db.execute('PRAGMA table_info(deliveries)')}:
            self.db.execute('ALTER TABLE deliveries ADD COLUMN message_id INTEGER')
            self.db.commit()
        self.locks = defaultdict(asyncio.Lock)
        self.panel_lock = asyncio.Lock()
        self.worker = self.campaign = None
        self.panel_audited = False

    def register(self):
        self.bot.add_view(Panel(self))

    async def member(self, uid):
        guild = self.bot.get_guild(c.GUILD_ID)
        if guild is None:
            raise ValueError('Servidor indisponível')
        try:
            member = await guild.fetch_member(uid)
            return None if member.bot else member
        except discord.NotFound:
            return None

    async def groups(self):
        guild = self.bot.get_guild(c.GUILD_ID)
        if guild is None:
            raise ValueError('Servidor indisponível')
        return summarize([m async for m in guild.fetch_members(limit=None)])

    async def change(self, interaction, selected, adding):
        if not selected <= ROLES.keys():
            return await respond(interaction, 'Cargo inválido.')
        async with self.locks[interaction.user.id]:
            member = await self.member(interaction.user.id)
            if member is None:
                return await respond(interaction, 'Você precisa estar no RyzeMC.')
            before = held(member)
            changing = selected - before if adding else selected & before
            roles = [member.guild.get_role(rid) for rid in changing]
            if any(r is None or r.managed or r >= member.guild.me.top_role for r in roles) or not member.guild.me.guild_permissions.manage_roles:
                return await respond(interaction, 'O bot precisa de permissão e estar acima dos cargos de ping. Avise a equipe.')
            try:
                if roles:
                    method = member.add_roles if adding else member.remove_roles
                    await method(*roles, reason='Preferências de notificações — RyzeMC', atomic=True)
            finally:
                # Re-read after partial API failures too; never log an assignment that failed.
                after = await self.member(member.id)
                if adding and not before and after and held(after):
                    self.db.execute('INSERT OR IGNORE INTO acquired(user_id,source) VALUES (?,?)',
                                    (member.id, 'DM' if interaction.guild_id is None else 'painel do canal'))
                    self.db.commit()
            await self.flush_logs()
            await respond(interaction, 'Preferências atualizadas!' if changing else 'Suas preferências já estavam assim.')

    async def write_log(self, text):
        channel = self.bot.get_channel(LOG_ID)
        if channel is None:
            raise ValueError('Canal de logs indisponível')
        await audit.send(channel, text=text)

    async def flush_logs(self):
        # Serialize retries and interaction logs to prevent simultaneous duplicates.
        async with self.locks['logs']:
            for report_id, content in self.db.execute('SELECT id,content FROM reports WHERE logged=0 ORDER BY id').fetchall():
                try:
                    await self.write_log(content)
                except Exception:
                    log.exception('Resumo de lembretes pendente; nova tentativa automática')
                    return
                self.db.execute('UPDATE reports SET logged=1 WHERE id=?', (report_id,))
                self.db.commit()
            for uid, source in self.db.execute('SELECT user_id,source FROM acquired WHERE logged=0').fetchall():
                try:
                    await self.write_log(f'### 🔔 Pings definidos\n<@{uid}> pegou seu cargo de ping através de **{source}**.')
                except Exception:
                    log.exception('Registro de aquisição pendente')
                    return
                self.db.execute('UPDATE acquired SET logged=1 WHERE user_id=?', (uid,))
                self.db.commit()

    def delivery(self, uid):
        return self.db.execute('SELECT status FROM deliveries WHERE user_id=?', (uid,)).fetchone()

    def eligible(self, uid):
        row = self.delivery(uid)
        return row is None or row[0] == 'sent'

    async def remove_previous_panel(self, member):
        row = self.db.execute('SELECT message_id FROM deliveries WHERE user_id=?', (member.id,)).fetchone()
        channel = await member.create_dm()
        if row and row[0]:
            try:
                message = await channel.fetch_message(row[0])
            except discord.NotFound:
                return
            if self.is_panel(message):
                await message.delete()
            return
        # Older versions did not retain message IDs. Find only our latest ping panel.
        async for message in channel.history(limit=None):
            if self.is_panel(message):
                await message.delete()
                return

    def last_report(self):
        row = self.db.execute('SELECT content FROM reports ORDER BY id DESC LIMIT 1').fetchone()
        return row[0] if row else None

    async def send_reminders(self, ids, *, interaction=None):
        sent = skipped = failed = 0
        try:
            for uid in ids:
                async with self.locks[uid]:
                    if not self.eligible(uid):
                        skipped += 1
                        continue
                    member = await self.member(uid)
                    if member is None or held(member):
                        skipped += 1
                        continue
                    # Persist before sending: a restart cannot cause duplicate DMs.
                    previous = self.delivery(uid)
                    self.db.execute("INSERT INTO deliveries(user_id,status) VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET status=excluded.status", (uid, 'attempted'))
                    self.db.commit()
                    try:
                        if previous:
                            await self.remove_previous_panel(member)
                        message = await member.send(view=Panel(self, dm=True), allowed_mentions=discord.AllowedMentions.none())
                    except discord.HTTPException:
                        failed += 1
                        status = 'failed'
                    else:
                        sent += 1
                        status = 'sent'
                        self.db.execute('UPDATE deliveries SET message_id=? WHERE user_id=?', (message.id, uid))
                    self.db.execute('UPDATE deliveries SET status=? WHERE user_id=?', (status, uid))
                    self.db.commit()
                await asyncio.sleep(2)
        except Exception:
            log.exception('Envio de lembretes interrompido')
        finally:
            text = (f'### ✉️ Resultado dos lembretes\nEnviados: **{sent}**\nIgnorados: **{skipped}**\n'
                    f'Falhas de DM: **{failed}**\nNão processados: **{len(ids)-sent-skipped-failed}**\n'
                    f'-# Finalizado <t:{int(discord.utils.utcnow().timestamp())}:f>.')
            self.db.execute('INSERT INTO reports(content) VALUES (?)', (text,))
            self.db.commit()
            if interaction is not None:
                try:
                    await interaction.edit_original_response(content=text, allowed_mentions=discord.AllowedMentions.none())
                except Exception:
                    log.exception('Confirmação indisponível; resumo salvo em /estatisticas e na fila de logs')
            await self.flush_logs()

    def is_panel(self, message):
        def matches(items):
            return any(x.get('custom_id') == 'ryze:pings:add:v1' or matches(x.get('components', [])) for x in items)
        return message.author.id == self.bot.user.id and matches([x.to_dict() for x in message.components])

    async def ensure_panel(self):
        async with self.panel_lock:
            guild = self.bot.get_guild(c.GUILD_ID)
            channel = self.bot.get_channel(PANEL_ID)
            if channel is None and guild is not None:
                try:
                    channel = await guild.fetch_channel(PANEL_ID)
                except discord.NotFound:
                    raise ValueError(f'Canal do painel de pings {PANEL_ID} não existe neste servidor')
            if channel is None:
                raise ValueError('Servidor ainda não carregado; tentarei de novo')
            perms = channel.permissions_for(channel.guild.me)
            missing = [n for n, ok in (('Ver canal', perms.view_channel), ('Enviar mensagens', perms.send_messages),
                                       ('Anexar arquivos', perms.attach_files), ('Ler histórico', perms.read_message_history)) if not ok]
            if missing:
                raise ValueError('Faltam permissões no canal de pings: ' + ', '.join(missing))
            saved = self.db.execute("SELECT value FROM settings WHERE key='panel'").fetchone()
            if saved and self.panel_audited:
                try:
                    if self.is_panel(await channel.fetch_message(int(saved[0]))):
                        return
                except discord.NotFound:
                    pass
            kept = None
            async for message in channel.history(limit=None, oldest_first=True):
                if self.is_panel(message):
                    if kept is None:
                        kept = message
                    else:
                        with contextlib.suppress(discord.NotFound):
                            await message.delete()
            if kept is None:
                path = c.BASE / 'assets' / 'ping-panel.png'
                kwargs = dict(view=Panel(self), allowed_mentions=discord.AllowedMentions.none())
                if path.exists():
                    attachment = discord.File(path)
                    try:
                        kept = await channel.send(**kwargs, file=attachment)
                    finally:
                        attachment.close()
                else:
                    kept = await channel.send(**kwargs)
            self.db.execute("INSERT OR REPLACE INTO settings VALUES ('panel',?)", (str(kept.id),))
            self.db.commit()
            self.panel_audited = True

    async def on_panel_delete(self, guild_id, channel_id):
        if guild_id == c.GUILD_ID and channel_id == PANEL_ID:
            await self.check_panel()

    async def check_panel(self):
        try:
            await self.ensure_panel()
        except Exception:
            log.exception('Falha ao conferir painel de pings; nova tentativa em breve')

    def start(self):
        if self.worker is None or self.worker.done():
            self.worker = asyncio.create_task(self.run())

    async def run(self):
        while True:
            await self.check_panel()
            await self.flush_logs()
            await asyncio.sleep(60)

    async def stop(self):
        for task in (self.worker, self.campaign):
            if task:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
        self.db.close()
