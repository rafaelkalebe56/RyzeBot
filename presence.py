"""Administrator-only custom presence editor, persisted across restarts."""
import asyncio
import json
import time
import discord
import config as c
from ticket_views import safe, reply


def authorized(interaction):
    return (interaction.guild_id == c.GUILD_ID and isinstance(interaction.user,discord.Member)
            and interaction.user.guild_permissions.administrator)


class Presence:
    def __init__(self, bot, folder=None):
        self.bot = bot
        self.path = (folder or c.DATA_DIR) / 'presence.json'
        self.text = ''
        self.lock = asyncio.Lock()
        self.changed_at = None
        if self.path.exists():
            self.text = json.loads(self.path.read_text(encoding='utf-8'))['text']

    async def restore(self):
        async with self.lock:
            await self.bot.change_presence(activity=discord.CustomActivity(name=self.text) if self.text else None)

    async def update(self,text):
        text = text.strip()
        if len(text)>128:
            raise ValueError('Use até 128 caracteres.')
        async with self.lock:
            if self.changed_at is not None and time.monotonic()-self.changed_at<15:
                raise ValueError('Aguarde 15 segundos entre alterações de presença.')
            self.path.parent.mkdir(parents=True,exist_ok=True)
            temporary = self.path.with_suffix('.tmp')
            temporary.write_text(json.dumps({'text':text},ensure_ascii=False),encoding='utf-8')
            temporary.replace(self.path)
            self.text = text
            await self.bot.change_presence(activity=discord.CustomActivity(name=text) if text else None)
            self.changed_at = time.monotonic()


class PresenceModal(discord.ui.Modal):
    def __init__(self,service):
        super().__init__(title='Presença do RyzeBot',timeout=600)
        self.service = service
        self.thought = discord.ui.TextInput(label='O que o RyzeBot está pensando?',placeholder='💭 Preparando novidades para o RyzeMC!',
                                           default=service.text,required=False,max_length=128,style=discord.TextStyle.paragraph)
        self.add_item(self.thought)

    async def on_submit(self,interaction):
        if not authorized(interaction):
            return await reply(interaction,'Somente administradores podem alterar a presença.')
        await interaction.response.defer(ephemeral=True,thinking=True)
        try:
            await self.service.update(self.thought.value)
        except ValueError as error:
            return await reply(interaction,str(error))
        await interaction.followup.send(view=PresencePanel(self.service),ephemeral=True)

    async def on_error(self,interaction,error):
        await reply(interaction,'Não consegui aplicar a presença agora. Tente novamente em instantes.')


class EditPresence(discord.ui.Button):
    def __init__(self,service):
        super().__init__(label='Editar pensamento',emoji='💭',style=discord.ButtonStyle.primary)
        self.service = service

    async def callback(self,interaction):
        if not authorized(interaction):
            return await reply(interaction,'Somente administradores podem alterar a presença.')
        await interaction.response.send_modal(PresenceModal(self.service))


class PresencePanel(discord.ui.LayoutView):
    def __init__(self,service):
        super().__init__(timeout=600)
        self.add_item(discord.ui.Container(
            discord.ui.TextDisplay('### 💭 Presença do RyzeBot\nEdite o pensamento exibido no perfil do bot.'),
            discord.ui.Separator(),
            discord.ui.TextDisplay('**Pensamento configurado:**\n'+(safe(service.text) if service.text else 'Nenhum pensamento definido.')),
            discord.ui.ActionRow(EditPresence(service)),
            discord.ui.TextDisplay('-# Você pode incluir um emoji comum no texto. Deixe o campo vazio para remover. A presença será restaurada após reinícios.'),
            accent_colour=c.CYAN))
