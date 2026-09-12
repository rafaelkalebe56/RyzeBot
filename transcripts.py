"""Static, escaped HTML. No scripts or remote resources loaded automatically."""
import html
import json
from urllib.parse import urlsplit
from ticket_data import CATEGORIES


def esc(value):
    return html.escape(str(value), quote=True)


def component_text(items):
    result = []
    for item in items:
        content = getattr(item, 'content', None)
        if content:
            result.append(content)
        result.extend(component_text(getattr(item, 'children', [])))
    return result


def message_html(message):
    text = message.content or ''
    text += '\n' + '\n'.join(component_text(message.components))
    for embed in message.embeds:
        text += '\n' + (embed.title or '') + '\n' + (embed.description or '')
        for field in embed.fields:
            text += '\n' + field.name + ': ' + field.value
    attachments = []
    for a in message.attachments:
        url = a.url
        if urlsplit(url).scheme == 'https':
            attachments.append(f'<a rel="noreferrer noopener" href="{esc(url)}">{esc(a.filename)}</a>')
    edited = f' · editada {esc(message.edited_at.isoformat())}' if message.edited_at else ''
    return (f'<article><header><b>{esc(message.author.display_name)}</b> '
            f'<small>ID {message.author.id} · {esc(message.created_at.isoformat())}{edited}</small></header>'
            f'<pre>{esc(text.strip())}</pre>{"<br>".join(attachments)}</article>')


def html_header(ticket):
    pairs = ''.join(f'<dt>{esc(q)}</dt><dd>{esc(a)}</dd>' for q,a in zip(CATEGORIES[ticket['category']][3], json.loads(ticket['answers'])))
    return f'''<!doctype html><html lang="pt-BR"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>RyzeMC — Ticket #{ticket['id']:04d}</title>
<style>body{{background:#111923;color:#eaf6ff;font:16px system-ui;max-width:980px;margin:32px auto;padding:24px}}h1,dt{{color:#20ddef}}article{{background:#1c2936;padding:18px;margin:14px 0;border-left:3px solid #20ddef}}pre,dd{{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}}small{{color:#a9bccb}}a{{color:#79e9ff}}dt{{margin-top:12px}}</style>
<h1>RyzeMC · Ticket #{ticket['id']:04d}</h1><p>Categoria: {esc(CATEGORIES[ticket['category']][0])}</p>
<p>Autor: {esc(ticket['owner_name'])} · ID {ticket['owner_id']}<br>Atendente: {ticket['assignee_id'] or 'Não assumido'}<br>
Encerrado por: {ticket['closed_by']} · {esc(ticket['closed_at'])}</p><p>Motivo: {esc(ticket['reason'])}</p><dl>{pairs}</dl>
<p><small>Registro das mensagens disponíveis no momento do encerramento. Horários em UTC. Links de anexos do Discord podem expirar; os originais continuam no canal arquivado para a equipe. Mensagens apagadas não são recuperadas.</small></p><hr>'''


async def export_html(channel, ticket, destination):
    temporary = destination.with_suffix('.tmp')
    try:
        with temporary.open('w', encoding='utf-8') as output:
            output.write(html_header(ticket))
            async for message in channel.history(limit=None, oldest_first=True):
                output.write(message_html(message))
            output.write('</html>')
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
