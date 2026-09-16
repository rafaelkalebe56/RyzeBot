import discord
import config as c
from ticket_data import CATEGORIES, ASSUME, END, STAR, CLOCK, WAITING
import json
from datetime import datetime, timezone, timedelta

REDUCED_STAFF_NOTICE = f'-# {CLOCK} Das 12h às 13h e das 23h às 8h (horário de Brasília), a equipe estará reduzida e o atendimento poderá demorar mais que o normal.'
REDUCED_MODAL = 'Lembre-se: neste momento a equipe está reduzida e o atendimento pode demorar mais.'
REDUCED_NOW = f'{CLOCK} {REDUCED_MODAL}'


def reduced_staff(at=None):
    hour = (at or datetime.now(timezone.utc)).astimezone(timezone(timedelta(hours=-3))).hour
    return hour < 8 or hour == 12 or hour >= 23


def safe(text, limit=450):
    return discord.utils.escape_mentions(discord.utils.escape_markdown(str(text)))[:limit]


async def reply(interaction, text):
    extras = getattr(interaction, 'extras', None)
    if isinstance(extras, dict) and extras.get('ticket_progress'):
        await interaction.edit_original_response(view=StatusView(text),allowed_mentions=discord.AllowedMentions.none())
        extras.pop('ticket_progress',None)
        return
    if interaction.response.is_done():
        await interaction.followup.send(text, ephemeral=True)
    else:
        await interaction.response.send_message(text, ephemeral=True)


class StatusView(discord.ui.LayoutView):
    def __init__(self,text):
        super().__init__(timeout=None)
        self.add_item(discord.ui.Container(discord.ui.TextDisplay(text),accent_colour=c.CYAN))


async def progress(interaction,text):
    await interaction.response.defer(ephemeral=True,thinking=True)
    await interaction.edit_original_response(view=StatusView(f'{WAITING} **{text}**'),allowed_mentions=discord.AllowedMentions.none())
    interaction.extras['ticket_progress'] = True


class Layout(discord.ui.LayoutView):
    async def on_error(self, interaction, error, item):
        self.service.log.exception('Falha na interação de ticket', exc_info=error)
        await reply(interaction, 'Não consegui concluir. A equipe pode verificar os registros e tentar novamente.')


class TicketForm(discord.ui.Modal):
    def __init__(self, service, category):
        super().__init__(title=CATEGORIES[category][0], timeout=600)
        self.service, self.category, self.fields = service, category, []
        for index, question in enumerate(CATEGORIES[category][3]):
            field = discord.ui.TextInput(style=discord.TextStyle.paragraph, min_length=1, max_length=700, required=True)
            self.fields.append(field)
            self.add_item(discord.ui.Label(text=question, component=field,
                                          description=REDUCED_MODAL if index==0 and reduced_staff() else None))

    async def on_submit(self, interaction):
        await progress(interaction,'Criando seu ticket…')
        await self.service.create(interaction, self.category, [f.value.strip() for f in self.fields])

    async def on_error(self, interaction, error):
        self.service.log.exception('Falha no formulário', exc_info=error)
        await reply(interaction, 'Não consegui abrir o ticket. Tente novamente; se persistir, procure a equipe.')


class CategorySelect(discord.ui.Select):
    def __init__(self, service):
        self.service = service
        super().__init__(custom_id='ryze:tickets:category:v1', placeholder='Selecione o motivo do atendimento',
                         options=[discord.SelectOption(label=v[0], value=k, emoji=v[1], description=v[2]) for k,v in CATEGORIES.items()])

    async def callback(self, interaction):
        if interaction.guild_id != c.GUILD_ID or interaction.channel_id != c.TICKET_PANEL_ID:
            return await reply(interaction, 'Use o painel oficial do RyzeMC.')
        current = self.service.store.active(c.GUILD_ID, interaction.user.id)
        if current and current['state']=='creating':
            return await reply(interaction,self.service.creation_wait_message())
        if current:
            return await reply(interaction, 'Você já tem um ticket em andamento. Aguarde o encerramento antes de abrir outro.')
        await interaction.response.send_modal(TicketForm(self.service, self.values[0]))


class Panel(Layout):
    def __init__(self, service):
        super().__init__(timeout=None)
        self.service = service
        self.add_item(discord.ui.Container(
            discord.ui.MediaGallery(discord.MediaGalleryItem('attachment://ticket-panel.png')),
            discord.ui.TextDisplay('### Como podemos ajudar?\nEscolha uma categoria abaixo e preencha o formulário. Depois, abriremos um ticket privado para você conversar com a equipe.'),
            discord.ui.Separator(), discord.ui.ActionRow(CategorySelect(service)),
            discord.ui.TextDisplay('-# Envie provas e arquivos dentro do ticket, se necessário.'), accent_colour=c.CYAN))
        self.children[0].add_item(discord.ui.TextDisplay(REDUCED_STAFF_NOTICE))
        if reduced_staff():
            self.children[0].add_item(discord.ui.TextDisplay(f'{CLOCK} **Staff reduzida agora** — o atendimento pode demorar mais que o normal.'))


class Action(discord.ui.Button):
    def __init__(self, service, action, disabled=False):
        self.service, self.action = service, action
        super().__init__(label='Assumir atendimento' if action=='claim' else 'Encerrar ticket',
                         custom_id=f'ryze:tickets:{action}:v1', emoji=ASSUME if action=='claim' else END,
                         style=discord.ButtonStyle.secondary if action=='claim' else discord.ButtonStyle.danger,
                         disabled=disabled)

    async def callback(self, interaction):
        if not self.service.is_staff(interaction.user):
            return await reply(interaction, 'Somente a equipe configurada pode assumir ou encerrar tickets.')
        ticket = self.service.store.find('channel_id', interaction.channel_id)
        if not ticket or ticket['guild_id'] != interaction.guild_id or ticket['state'] not in ('open','claimed','closing'):
            return await reply(interaction, 'Este ticket não está aberto.')
        if self.action == 'claim':
            if ticket['owner_id'] == interaction.user.id:
                return await reply(interaction, 'Você é o autor deste ticket. Outro membro da equipe precisa assumir o atendimento.')
            await interaction.response.defer(ephemeral=True)
            won = await self.service.claim(ticket['id'], interaction.user)
            if won:
                await reply(interaction, 'Você assumiu o atendimento.')
            else:
                current = self.service.store.get(ticket['id'])
                text = f"Este atendimento já foi assumido por <@{current['assignee_id']}>." if current['assignee_id'] else 'Não foi possível assumir: o ticket está sendo encerrado ou não está disponível.'
                await reply(interaction, text)
        else:
            await interaction.response.send_modal(CloseForm(self.service, ticket['id']))


class TicketView(Layout):
    def __init__(self, service, ticket=None):
        super().__init__(timeout=None)
        self.service = service
        if ticket is None:
            self.add_item(discord.ui.ActionRow(Action(service,'claim'), Action(service,'close')))
            return
        title, emoji, _, questions = CATEGORIES[ticket['category']]
        state = {'open':'Aguardando atendimento','claimed':'Em atendimento','closing':'Encerramento em andamento','closed':'Encerrado'}.get(ticket['state'], 'Preparando atendimento')
        assignee = f"<@{ticket['assignee_id']}>" if ticket['assignee_id'] else 'Aguardando equipe'
        items = [discord.ui.MediaGallery(discord.MediaGalleryItem('attachment://ticket-open.png')),
                 discord.ui.TextDisplay(f"### {emoji} {title} • Ticket #{ticket['id']:04d}\nOlá, <@{ticket['owner_id']}>! Seu ticket foi criado. A equipe vai analisar as informações abaixo."),
                 discord.ui.TextDisplay(f"**Aberto por:** <@{ticket['owner_id']}>\n**Status:** {state}\n**Atendente:** {assignee}"), discord.ui.Separator()]
        for q,a in zip(questions, json.loads(ticket['answers'])):
            items.append(discord.ui.TextDisplay(f'**{q}**\n{safe(a)}'))
        items.extend([discord.ui.Separator(), discord.ui.TextDisplay('Você pode enviar provas e complementar as informações aqui.')])
        if ticket['state']=='closed':
            items.append(discord.ui.TextDisplay(f"**Motivo do encerramento:** {safe(ticket['reason'])}\n-# Arquivado. Visível somente para a equipe."))
        else:
            items.append(discord.ui.ActionRow(Action(service,'claim', ticket['state']!='open'), Action(service,'close')))
            items.append(discord.ui.TextDisplay(REDUCED_STAFF_NOTICE))
            items.append(discord.ui.TextDisplay('-# Atendimento privado para você e a equipe. Respostas completas ficam no histórico HTML.'))
        self.add_item(discord.ui.Container(*items, accent_colour=c.CYAN))


class LogView(discord.ui.LayoutView):
    """Staff-facing Components V2 records, including the HTML file component."""
    def __init__(self, ticket, kind='closed', filename=None):
        super().__init__(timeout=None)
        title, emoji, _, _ = CATEGORIES[ticket['category']]
        attendant = f"<@{ticket['assignee_id']}>" if ticket['assignee_id'] else 'Não assumido'
        heading = f'{END} Atendimento encerrado' if kind=='closed' else f'{STAR} Avaliação recebida' if kind=='rating' else '📭 Avaliação não entregue'
        items = [discord.ui.TextDisplay(f"### {heading}\n**Ticket #{ticket['id']:04d}** • {emoji} {title}"),
                 discord.ui.Separator(),
                 discord.ui.TextDisplay(f"**Autor:** <@{ticket['owner_id']}>\n**Atendente:** {attendant}\n**Canal arquivado:** <#{ticket['channel_id']}>")]
        if kind=='closed':
            items.append(discord.ui.TextDisplay(f"**Encerrado por:** <@{ticket['closed_by']}>\n**Motivo:** {safe(ticket['reason'],900)}"))
            if filename:
                items.extend([discord.ui.Separator(),discord.ui.File(f'attachment://{filename}')])
        elif kind=='rating':
            items.append(discord.ui.TextDisplay(f"**Nota:** {STAR * ticket['rating']} **({ticket['rating']}/5)**\n**Comentário:**\n{safe(ticket['comment'],1800)}"))
        else:
            items.append(discord.ui.TextDisplay('Não consegui enviar a avaliação porque a DM do membro está bloqueada. O ticket permanece arquivado.'))
        items.append(discord.ui.TextDisplay('-# Registro reservado à equipe do RyzeMC.'))
        self.add_item(discord.ui.Container(*items,accent_colour=c.CYAN))


class CloseForm(discord.ui.Modal):
    def __init__(self, service, ticket_id):
        super().__init__(title='Encerrar ticket', timeout=600)
        self.service, self.ticket_id = service, ticket_id
        self.reason = discord.ui.TextInput(label='Motivo do encerramento', style=discord.TextStyle.paragraph, required=True, min_length=3, max_length=700)
        self.add_item(self.reason)

    async def on_submit(self, interaction):
        if not self.service.is_staff(interaction.user):
            return await reply(interaction, 'Apenas a equipe pode encerrar.')
        if len(self.reason.value.strip()) < 3:
            return await reply(interaction, 'Informe um motivo válido.')
        await interaction.response.send_message(f'Confirmar o encerramento? O canal será arquivado e a avaliação enviada por DM.\n**Motivo:** {safe(self.reason.value)}',
                                                view=ConfirmClose(self.service, self.ticket_id, interaction.user.id, self.reason.value.strip()), ephemeral=True)


class ConfirmClose(discord.ui.View):
    def __init__(self, service, ticket_id, staff_id, reason):
        super().__init__(timeout=180)
        self.service, self.ticket_id, self.staff_id, self.reason = service,ticket_id,staff_id,reason

    @discord.ui.button(label='Confirmar encerramento', style=discord.ButtonStyle.danger, emoji=END)
    async def confirm(self, interaction, button):
        if interaction.user.id != self.staff_id or not self.service.is_staff(interaction.user):
            return await reply(interaction, 'Esta confirmação pertence ao atendente que a iniciou.')
        await progress(interaction,'Encerrando o ticket e preparando o histórico…')
        try:
            await self.service.close_ticket(self.ticket_id, interaction.user, self.reason)
            await reply(interaction, 'Ticket arquivado. O histórico foi salvo e o envio da avaliação foi processado.')
            self.stop()
        except Exception:
            self.service.log.exception('Falha no encerramento do ticket %s', self.ticket_id)
            await reply(interaction, 'O encerramento ficou pendente. Nenhum canal foi excluído. Verifique os registros; a equipe pode tentar Encerrar novamente.')

    @discord.ui.button(label='Cancelar', style=discord.ButtonStyle.secondary)
    async def cancel(self, interaction, button):
        if interaction.user.id != self.staff_id:
            return await reply(interaction, 'Esta confirmação pertence a outro atendente.')
        await interaction.response.edit_message(content='Encerramento cancelado.', view=None)
        self.stop()


class RatingButton(discord.ui.Button):
    def __init__(self, service, score):
        self.service, self.score = service, score
        super().__init__(label=str(score), emoji=STAR, custom_id=f'ryze:tickets:rate:{score}:v1')

    async def callback(self, interaction):
        ticket = self.service.store.find('dm_message_id', interaction.message.id)
        if not ticket or ticket['owner_id'] != interaction.user.id or interaction.guild_id is not None:
            return await reply(interaction, 'Esta avaliação não está disponível para você.')
        if ticket['rating'] is not None:
            return await reply(interaction, 'Você já avaliou este atendimento. Obrigado!')
        await interaction.response.send_modal(RatingForm(self.service,ticket['id'],self.score))


class TranscriptButton(discord.ui.Button):
    def __init__(self, service):
        self.service = service
        super().__init__(label='Ver transcript', emoji='📄', custom_id='ryze:tickets:transcript:v1')

    async def callback(self, interaction):
        ticket = self.service.store.find('dm_message_id',interaction.message.id)
        if not ticket or ticket['owner_id'] != interaction.user.id or interaction.guild_id is not None:
            return await reply(interaction,'Este histórico não está disponível para você.')
        path = self.service.transcript_path(ticket['id'])
        if not path.exists():
            return await reply(interaction,'Histórico indisponível. Solicite uma cópia à equipe.')
        await interaction.response.defer(ephemeral=True)
        await interaction.followup.send('Baixe o HTML e abra no navegador para ler seu atendimento.', file=discord.File(path), ephemeral=True)


class RatingView(Layout):
    def __init__(self,service,ticket=None):
        super().__init__(timeout=None)
        self.service = service
        items = []
        if ticket:
            description = f"Sua conversa com <@{ticket['assignee_id']}> foi encerrada." if ticket['assignee_id'] else 'Seu ticket foi encerrado sem um atendente assumir.'
            items.append(discord.ui.TextDisplay(f"### {STAR} Como foi o seu atendimento?\n{description} Avalie o atendimento:\n**Ticket:** #{ticket['id']:04d} • {CATEGORIES[ticket['category']][0]}\n**Motivo:** {safe(ticket['reason'])}"))
        if not ticket or ticket['rating'] is None:
            items.append(discord.ui.ActionRow(*(RatingButton(service,n) for n in range(1,6))))
        else:
            items.append(discord.ui.TextDisplay(f"Obrigado! Sua avaliação de **{ticket['rating']}/5** foi registrada."))
        items.append(discord.ui.ActionRow(TranscriptButton(service)))
        self.add_item(discord.ui.Container(*items,accent_colour=c.CYAN))


class RatingForm(discord.ui.Modal):
    def __init__(self,service,ticket_id,score):
        super().__init__(title=f'Avaliação do Atendimento • {score}/5',timeout=600)
        self.service,self.ticket_id,self.score=service,ticket_id,score
        self.comment=discord.ui.TextInput(label='Deixe um comentário',placeholder='Ex.: Atendimento rápido e eficiente!',style=discord.TextStyle.paragraph,required=True,min_length=3,max_length=1000)
        self.add_item(self.comment)

    async def on_submit(self,interaction):
        await interaction.response.defer(ephemeral=True)
        if len(self.comment.value.strip()) < 3:
            return await reply(interaction,'Escreva um comentário sobre o atendimento.')
        if not self.service.store.rate(self.ticket_id,interaction.user.id,self.score,self.comment.value):
            return await reply(interaction,'Avaliação já enviada ou indisponível.')
        await self.service.deliver_rating(self.ticket_id)
        await reply(interaction,'Obrigado! Sua avaliação foi registrada.')
