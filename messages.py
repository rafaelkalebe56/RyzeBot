import discord
import config as c


def welcome_view(member, with_image=True, dm=False):
    name = discord.utils.escape_mentions(discord.utils.escape_markdown(member.display_name))
    heading = f'### {c.WELCOME_EMOJI} Boas-vindas ao RyzeMC!'
    body = (f'Olá, **{name}**! Sou o **RyzeBot**, o bot oficial do RyzeMC.\nQue bom ter você na nossa comunidade!'
            if dm else f'Olá, {member.mention}! Que bom ter você na nossa comunidade.')
    items = [discord.ui.TextDisplay(heading), discord.ui.TextDisplay(body)]
    if with_image:
        items.append(discord.ui.MediaGallery(discord.MediaGalleryItem('attachment://boas-vindas.png', description='Cartão de boas-vindas personalizado do RyzeMC')))
    items.extend([discord.ui.Separator(), discord.ui.TextDisplay('Confira as regras e aproveite seu tempo por aqui.')])
    buttons = [discord.ui.Button(label='Ler regras', url=c.RULES_URL, emoji=c.RULES_EMOJI)]
    if dm:
        buttons.append(discord.ui.Button(label='Abrir servidor', url=c.SERVER_URL, emoji=c.SERVER_EMOJI))
    items.append(discord.ui.ActionRow(*buttons))
    items.append(discord.ui.TextDisplay('-# Esta é uma mensagem automática. Se precisar de ajuda, procure a equipe no servidor.' if dm else '-# Respeite os outros membros e divirta-se!'))
    view = discord.ui.LayoutView(timeout=None)
    view.add_item(discord.ui.Container(*items, accent_colour=c.CYAN))
    return view
