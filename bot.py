import asyncio
import logs as audit
import os
import discord
from discord import app_commands
import config as c
from cards import make_card
from messages import welcome_view
from presence import Presence, PresencePanel
from discord_rate_limits import install as install_rate_limit_fix, trace_config

log = audit.get_logger('ryzebot')


class RyzeBot(discord.Client):
    def __init__(self):
        install_rate_limit_fix()
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none(), max_ratelimit_timeout=30.0,
                         http_trace=trace_config())
        self.tree = app_commands.CommandTree(self)
        self.card_slots = asyncio.Semaphore(3)
        self.tickets = None
        self.pings = None
        self.cleanup = None
        self.presence_editor = None
        self.audit = audit.Logs(self)

    async def setup_hook(self):
        audit.configure()
        self.presence_editor = Presence(self)
        if os.getenv('RAILWAY_ENVIRONMENT_ID') and not os.getenv('RAILWAY_VOLUME_MOUNT_PATH'):
            log.error('Tickets indisponíveis: adicione um volume persistente ao serviço na Railway.')
        else:
            from tickets import Tickets
            self.tickets = Tickets(self)
            self.tickets.register()
            from pings import Pings
            self.pings = Pings(self)
            self.pings.register()
            from cleanup import Cleanup
            self.cleanup = Cleanup(self)
        # Guild registration makes these commands available in the configured server.
        await self.tree.sync(guild=discord.Object(id=c.GUILD_ID))
        # This dedicated bot has no global commands (removes old converter commands).
        await self.tree.sync()

    async def on_ready(self):
        log.info('RyzeBot conectado: %s', self.user)
        if self.presence_editor:
            try:
                await self.presence_editor.restore()
            except Exception:
                log.exception('Não consegui restaurar a presença; os demais serviços continuam iniciando.')
        guild = self.get_guild(c.GUILD_ID)
        if guild is None:
            log.error('Adicione este bot ao servidor configurado em GUILD_ID.')
            return
        await self.audit.snapshot(guild)
        if self.tickets:
            self.tickets.start()
        if self.pings:
            self.pings.start()
        for role_id in (c.MEMBER_ROLE_ID, c.BOT_ROLE_ID):
            role = guild.get_role(role_id)
            if role is None or role.managed or role >= guild.me.top_role or not guild.me.guild_permissions.manage_roles:
                log.error('Não consigo atribuir o cargo %s: confira existência, permissão e hierarquia.', role_id)
        channel = guild.get_channel(c.WELCOME_CHANNEL_ID)
        if channel:
            p = channel.permissions_for(guild.me)
            if not (p.view_channel and p.send_messages and p.attach_files):
                log.error('Faltam permissões no canal de boas-vindas.')
            if not (p.add_reactions and p.read_message_history):
                log.warning('Permita Adicionar reações e Ler histórico de mensagens para o aceno automático.')

    async def card(self, member):
        async with self.card_slots:
            try:
                avatar = await member.display_avatar.with_static_format('png').with_size(256).read()
            except discord.HTTPException:
                avatar = None
                log.warning('Avatar indisponível para %s; usando imagem padrão.', member.id)
            return await asyncio.to_thread(make_card, member.display_name, avatar)

    async def assign_role(self, member):
        role = member.guild.get_role(c.BOT_ROLE_ID if member.bot else c.MEMBER_ROLE_ID)
        if not role:
            log.error('Cargo não encontrado para membro %s', member.id)
            return
        try:
            await member.add_roles(role, reason='Cargo automático de entrada — RyzeBot')
        except discord.HTTPException as error:
            log.error('Falha ao atribuir cargo ao membro %s: HTTP %s', member.id, error.status)

    async def send_welcome(self, member):
        channel = member.guild.get_channel(c.WELCOME_CHANNEL_ID)
        if channel is None:
            log.error('Canal de boas-vindas não encontrado.')
            return
        card = None
        try:
            card = await self.card(member)
        except Exception:
            log.exception('Não consegui montar o cartão; enviando boas-vindas em texto.')
        kwargs = dict(view=welcome_view(member, with_image=card is not None),
                      allowed_mentions=discord.AllowedMentions(users=[member], roles=False, everyone=False, replied_user=False))
        if card is not None:
            kwargs['file'] = discord.File(card, filename='boas-vindas.png')
        try:
            message = await channel.send(**kwargs)
        except discord.HTTPException as error:
            log.error('Boas-vindas não enviadas para %s: HTTP %s', member.id, error.status)
            return
        try:
            await message.add_reaction('👋')
        except discord.HTTPException as error:
            log.warning('Boas-vindas enviadas, mas não consegui reagir com aceno: HTTP %s', error.status)

    async def send_dm(self, member):
        try:
            await member.send(view=welcome_view(member, with_image=False, dm=True))
        except discord.Forbidden:
            log.info('DM fechada para %s; boas-vindas públicas e cargo continuam independentes.', member.id)
        except discord.HTTPException as error:
            log.warning('DM não enviada para %s: HTTP %s', member.id, error.status)

    async def on_member_join(self, member):
        if member.guild.id != c.GUILD_ID:
            return
        jobs = [self.assign_role(member)]
        jobs.append(self.audit.joined(member))
        # Bots get their own role, without public welcome or DM.
        if not member.bot:
            jobs.extend([self.send_welcome(member), self.send_dm(member)])
        results = await asyncio.gather(*jobs, return_exceptions=True)
        for result in results:
            if isinstance(result, Exception):
                log.error('Falha em uma tarefa de entrada: %s', type(result).__name__)

    async def on_message(self, message):
        if self.tickets:
            await self.tickets.on_message(message)

    async def on_raw_message_delete(self, payload):
        if payload.guild_id == c.GUILD_ID:
            await self.audit.deleted(payload)
        if self.pings:
            await self.pings.on_panel_delete(payload.guild_id, payload.channel_id)
        if self.tickets:
            await self.tickets.on_panel_delete(payload.guild_id, payload.channel_id)

    async def on_raw_bulk_message_delete(self, payload):
        if payload.guild_id == c.GUILD_ID and payload.channel_id != c.TICKET_LOG_ID:
            ids = [mid for mid in payload.message_ids if not audit.consume_delete(mid)]
            if ids:
                await self.audit.emit('🗑️ Exclusão em lote', f'**Canal:** <#{payload.channel_id}>\n**Mensagens:** {len(ids)}\n**IDs:** ' + ', '.join(str(mid) for mid in sorted(ids)) + '\n**Responsável:** Não identificado')
        if self.pings:
            await self.pings.on_panel_delete(payload.guild_id, payload.channel_id)
        if self.tickets:
            await self.tickets.on_panel_delete(payload.guild_id, payload.channel_id)

    async def on_raw_message_edit(self, payload):
        if payload.guild_id == c.GUILD_ID:
            await self.audit.edited(payload)

    async def on_member_remove(self, member):
        if member.guild.id == c.GUILD_ID:
            await self.audit.left(member)

    async def on_member_update(self, before, after):
        if after.guild.id == c.GUILD_ID:
            await self.audit.member_updated(before, after)

    async def on_invite_create(self, invite):
        if invite.guild and invite.guild.id == c.GUILD_ID:
            await self.audit.invite_created(invite)

    async def on_invite_delete(self, invite):
        if invite.guild and invite.guild.id == c.GUILD_ID:
            await self.audit.invite_deleted(invite)

    async def on_audit_log_entry_create(self, entry):
        if entry.guild.id == c.GUILD_ID and entry.action in (discord.AuditLogAction.ban, discord.AuditLogAction.unban, discord.AuditLogAction.kick):
            actor = f'<@{entry.user_id}>' if entry.user_id else 'Não identificado'
            await self.audit.emit('🛡️ Moderação', f'**Ação:** {entry.action.name}\n**Membro:** `{getattr(entry.target,"id","Não identificado")}`\n**Responsável:** {actor}\n**Motivo:** {audit.safe(entry.reason or "Não informado")}')

    async def on_guild_channel_create(self, channel):
        if channel.guild.id == c.GUILD_ID:
            await self.audit.structure('➕ Canal criado', channel)

    async def on_guild_channel_delete(self, channel):
        if channel.guild.id == c.GUILD_ID:
            await self.audit.structure('➖ Canal excluído', channel)

    async def on_guild_channel_update(self, before, after):
        if after.guild.id == c.GUILD_ID:
            await self.audit.structure('⚙️ Canal alterado', after, before)

    async def on_guild_role_create(self, role):
        if role.guild.id == c.GUILD_ID:
            await self.audit.structure('➕ Cargo criado', role)

    async def on_guild_role_delete(self, role):
        if role.guild.id == c.GUILD_ID:
            await self.audit.structure('➖ Cargo excluído', role)

    async def on_guild_role_update(self, before, after):
        if after.guild.id == c.GUILD_ID:
            await self.audit.structure('⚙️ Cargo alterado', after, before)

    async def close(self):
        if self.pings:
            await self.pings.stop()
            self.pings = None
        if self.tickets:
            await self.tickets.stop()
            self.tickets = None
        await super().close()


bot = RyzeBot()


@bot.tree.command(name='limpar', description='Apaga mensagens com transcrição nos logs.', guild=discord.Object(id=c.GUILD_ID))
@app_commands.default_permissions()
@app_commands.describe(quantidade='Quantidade de mensagens a apagar (1 a 100).', membro='Opcional: apagar somente mensagens deste membro.')
async def cleanup_command(interaction: discord.Interaction, quantidade: app_commands.Range[int, 1, 100], membro: discord.Member = None):
    from cleanup import ALLOWED_USERS, container
    if interaction.user.id not in ALLOWED_USERS:
        return await interaction.response.send_message(view=container('Você não tem autorização para usar /limpar.'), ephemeral=True)
    if bot.cleanup is None:
        return await interaction.response.send_message(view=container('Configure o volume persistente do bot antes de usar /limpar.'), ephemeral=True)
    await bot.cleanup.run(interaction, quantidade, membro)


@bot.tree.command(name='estatisticas', description='Consulta privada dos cargos de ping do RyzeMC.', guild=discord.Object(id=c.GUILD_ID))
@app_commands.default_permissions(administrator=True)
async def ping_statistics(interaction: discord.Interaction):
    from pings import OWNER_ID, Stats, respond
    if interaction.user.id != OWNER_ID:
        return await respond(interaction, 'Somente o fundador pode usar este comando.')
    if bot.pings is None:
        return await respond(interaction, 'Configure o volume persistente do bot para habilitar os pings.')
    await interaction.response.defer(ephemeral=True, thinking=True)
    await respond(interaction, view=Stats(bot.pings, await bot.pings.groups()))


@bot.tree.command(name='presenca', description='Configura o pensamento exibido no perfil do RyzeBot.', guild=discord.Object(id=c.GUILD_ID))
@app_commands.default_permissions(administrator=True)
@app_commands.checks.has_permissions(administrator=True)
async def presence_command(interaction: discord.Interaction):
    await interaction.response.send_message(view=PresencePanel(bot.presence_editor), ephemeral=True)


@bot.tree.error
async def command_error(interaction, error):
    text = 'Você precisa ser administrador para usar este comando.' if isinstance(error, app_commands.MissingPermissions) else 'Não consegui concluir o comando. Confira os registros do bot.'
    if not isinstance(error, app_commands.MissingPermissions):
        log.error('Erro no comando: %s', type(error).__name__)
    if interaction.response.is_done():
        await interaction.followup.send(text, ephemeral=True)
    else:
        await interaction.response.send_message(text, ephemeral=True)


if __name__ == '__main__':
    token = os.getenv('DISCORD_TOKEN', '').strip()
    if not token or token == 'COLE_O_TOKEN_NA_RAILWAY':
        raise SystemExit('Configure DISCORD_TOKEN no .env local ou nas Variables da Railway.')
    discord.utils.setup_logging()
    try:
        bot.run(token, log_handler=None)
    except discord.LoginFailure:
        raise SystemExit('Token inválido: atualize DISCORD_TOKEN.')
    except discord.PrivilegedIntentsRequired:
        raise SystemExit('Ative Server Members Intent e Message Content Intent na seção Bot do Developer Portal.')
    except discord.Forbidden:
        raise SystemExit('Sem acesso para registrar comandos: confira GUILD_ID e instale com bot e applications.commands.')
