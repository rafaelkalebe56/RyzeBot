"""Read-only Discord-style HTML; user markup cannot execute scripts."""
import html
import json
import re
from datetime import timezone, timedelta
from urllib.parse import urlsplit
from markdown_it import MarkdownIt
from ticket_data import CATEGORIES

ZONE = timezone(timedelta(hours=-3))
MEDIA_HOSTS = {'cdn.discordapp.com','media.discordapp.net','images-ext-1.discordapp.net','images-ext-2.discordapp.net'}


def esc(value):
    return html.escape(str(value), quote=True)


def https(value):
    if not isinstance(value,str): return ''
    try:
        parsed = urlsplit(value)
        return value if parsed.scheme=='https' and parsed.hostname and not parsed.username and not parsed.password else ''
    except ValueError:
        return ''


def media_url(value):
    value = https(value)
    return value if value and urlsplit(value).hostname in MEDIA_HOSTS else ''


def link(url,label):
    url = https(url)
    return f'<a href="{esc(url)}" target="_blank" rel="noopener noreferrer">{label}</a>' if url else label


def picture(url,alt='',cls='image'):
    url = media_url(url)
    return f'<img class="{cls}" src="{esc(url)}" alt="{esc(alt)}" loading="lazy" referrerpolicy="no-referrer">' if url else ''


def emoji_html(emoji):
    if isinstance(emoji,dict):
        name,id,animated = emoji.get('name','emoji'),emoji.get('id'),emoji.get('animated',False)
    else:
        name,id,animated = str(emoji),getattr(emoji,'id',None),getattr(emoji,'animated',False)
    if id and str(id).isdigit():
        return picture(f'https://cdn.discordapp.com/emojis/{id}.{"gif" if animated else "png"}?size=48',f':{name}:','emoji')
    return esc(name)


def resolve(guild,kind,id):
    if guild is not None:
        obj = getattr(guild,{'@':'get_member','@&':'get_role','#':'get_channel'}[kind])(int(id))
        name = getattr(obj,'display_name' if kind=='@' else 'name',None)
        if isinstance(name,str): return name
    return id


def discord_inline(state,silent):
    source = state.src[state.pos:state.posMax]
    match = re.match(r'<(a?):([A-Za-z0-9_]+):(\d+)>|<(@&|@!|@|#)(\d+)>',source)
    if match:
        if match[3]:
            rendered = emoji_html({'name':match[2],'id':match[3],'animated':bool(match[1])})
        else:
            kind = '@' if match[4]=='@!' else match[4]
            rendered = f'<span class="mention">{"#" if kind=="#" else "@"}{esc(resolve(state.env.get("guild"),kind,match[5]))}</span>'
        length = match.end()
    elif source.startswith(('||','__')):
        delimiter = source[:2]; end = source.find(delimiter,2)
        if end<0: return False
        inner = esc(source[2:end])
        rendered = f'<u>{inner}</u>' if delimiter=='__' else f'<span class="spoiler" tabindex="0" title="Toque para revelar">{inner}</span>'
        length = end+2
    else:
        return False
    if not silent:
        token = state.push('html_inline','',0); token.content = rendered
    state.pos += length
    return True


MARKDOWN = MarkdownIt('commonmark',{'html':False,'breaks':True}).enable('strikethrough')
def discord_text(state,silent):
    stop = re.search(r'[\n\\`*_\[\]!<>&~|]',state.src[state.pos:state.posMax])
    end = state.pos+stop.start() if stop else state.posMax
    if end==state.pos: return False
    if not silent: state.pending += state.src[state.pos:end]
    state.pos=end
    return True

MARKDOWN.inline.ruler.at('text',discord_text)
MARKDOWN.inline.ruler.before('emphasis','discord',discord_inline)


def markdown(text,guild=None):
    if not isinstance(text,str): return ''
    rendered = MARKDOWN.render(text,{'guild':guild})
    return re.sub(r'<p>-# (.*?)</p>',r'<p class="subtext">\1</p>',rendered,flags=re.S)


def component_html(component,guild=None,attachments=None):
    data = component if isinstance(component,dict) else component.to_dict()
    kind = data.get('type')
    children = ''.join(component_html(x,guild,attachments) for x in data.get('components',[]))
    if kind==17:
        color = data.get('accent_color')
        color = f'#{color:06x}' if isinstance(color,int) and 0<=color<=0xffffff else '#20ddef'
        return f'<div class="container" style="border-left-color:{color}">{children}</div>'
    if kind==10: return '<div class="component-text">'+markdown(data.get('content',''),guild)+'</div>'
    if kind==14: return '<hr>'
    if kind==1: return f'<div class="actions">{children}</div>'
    if kind==2:
        label = (emoji_html(data['emoji'])+' ' if data.get('emoji') else '')+esc(data.get('label',''))
        return f'<span class="button style-{int(data.get("style",2))}" aria-disabled="true">{label}</span>'
    if kind==3: return f'<div class="select">{esc(data.get("placeholder","Selecionar"))}<span>⌄</span></div>'
    if kind==12:
        images = []
        for item in data.get('items',[]):
            media = item.get('media',{}); url = media.get('proxy_url') or media.get('url','')
            if url.startswith('attachment://'): url = (attachments or {}).get(url[13:],'')
            image = picture(url,item.get('description') or 'Imagem do painel')
            images.append(f'<div class="spoiler" tabindex="0">{image}</div>' if item.get('spoiler') else image)
        return '<div class="gallery">'+''.join(images)+'</div>'
    if kind==9: return '<div class="section">'+children+component_html(data.get('accessory',{}),guild,attachments)+'</div>'
    if kind==11:
        media = data.get('media',{})
        return picture(media.get('proxy_url') or media.get('url'),'Miniatura','thumbnail')
    return children


def embed_html(embed,guild=None):
    data = embed.to_dict(); color = data.get('color',0x5865f2)
    color = color if isinstance(color,int) and 0<=color<=0xffffff else 0x5865f2
    result = f'<div class="embed" style="border-left-color:#{color:06x}">'
    if data.get('author'): result += '<div class="embed-author">'+esc(data['author'].get('name',''))+'</div>'
    if data.get('title'): result += '<strong>'+link(data.get('url'),esc(data['title']))+'</strong>'
    result += markdown(data.get('description',''),guild)+'<div class="fields">'
    for field in data.get('fields',[]):
        result += f'<div class="field {"inline" if field.get("inline") else ""}"><strong>{esc(field.get("name",""))}</strong>{markdown(field.get("value",""),guild)}</div>'
    result += '</div>'
    for key in ('thumbnail','image'):
        media = data.get(key,{})
        result += picture(media.get('proxy_url') or media.get('url'),key,'thumbnail' if key=='thumbnail' else 'image')
    if data.get('footer'): result += '<small>'+esc(data['footer'].get('text',''))+'</small>'
    return result+'</div>'


def attachment_html(attachment):
    url = https(attachment.url)
    if not url: return ''
    name = str(attachment.filename); content_type = getattr(attachment,'content_type','')
    content_type = content_type if isinstance(content_type,str) else ''
    image = picture(url,name) if content_type.startswith('image/') or name.lower().endswith(('.png','.jpg','.jpeg','.gif','.webp')) else ''
    if image:
        result = link(url,image)
    elif content_type.startswith(('video/','audio/')) and media_url(url):
        tag = 'video' if content_type.startswith('video/') else 'audio'
        result = f'<{tag} controls preload="none" src="{esc(url)}"></{tag}>'+link(url,esc(name))
    else:
        size = getattr(attachment,'size',None); size_label = f'{size/1024:.1f} KB' if isinstance(size,int) else 'Arquivo anexado'
        result = f'<div class="file">📄 <div>{link(url,esc(name))}<small>{size_label}</small></div><span>↓</span></div>'
    if name.startswith('SPOILER_'): result = f'<div class="spoiler" tabindex="0">{result}</div>'
    return f'<div class="attachment">{result}</div>'


def message_html(message,previous=None,guild=None):
    author = message.author; date = message.created_at.astimezone(ZONE)
    reference = getattr(message,'reference',None)
    reference = reference if isinstance(getattr(reference,'message_id',None),int) else None
    grouped = (previous is not None and previous.author.id==author.id and not reference
               and 0<=(message.created_at-previous.created_at).total_seconds()<420
               and previous.created_at.astimezone(ZONE).date()==date.date())
    result = ''
    if previous is None or previous.created_at.astimezone(ZONE).date()!=date.date():
        result += f'<div class="date-divider"><span>{date:%d/%m/%Y}</span></div>'
    id = getattr(message,'id',0); id = id if isinstance(id,int) else 0
    result += f'<article class="message {"grouped" if grouped else ""}" id="message-{id}">'
    if reference:
        resolved = getattr(reference,'resolved',None)
        name = getattr(getattr(resolved,'author',None),'display_name',None); content = getattr(resolved,'content',None)
        label = f'{name}: {content[:120]}' if isinstance(name,str) and isinstance(content,str) else 'Mensagem respondida'
        result += f'<a class="reply" href="#message-{reference.message_id}">↳ {esc(label)}</a>'
    avatar = picture(str(getattr(getattr(author,'display_avatar',None),'url','')),author.display_name,'avatar')
    fallback = '<div class="avatar-fallback">'+esc(str(author.display_name)[:1])+'</div>'
    result += f'<div class="avatar-slot">{avatar or fallback}</div><div class="message-body">'
    color = getattr(getattr(author,'colour',None),'value',0)
    color = f'#{color:06x}' if isinstance(color,int) and 0<color<=0xffffff else '#f2f3f5'
    badge = '<span class="bot-badge">✓ APP</span>' if getattr(author,'bot',False) is True else ''
    result += f'<header class="message-header"><b style="color:{color}" title="ID {esc(author.id)}">{esc(author.display_name)}</b>{badge}<time datetime="{esc(message.created_at.isoformat())}">{date:%d/%m/%Y %H:%M}</time></header><time class="compact-time">{date:%H:%M}</time>'
    result += '<div class="message-content">'+markdown(message.content or '',guild)
    if message.edited_at: result += f'<small title="{esc(message.edited_at.isoformat())}">(editada)</small>'
    result += '</div>'
    attachments = {a.filename:a.url for a in message.attachments}
    for component in message.components: result += component_html(component,guild,attachments)
    for embed in message.embeds: result += embed_html(embed,guild)
    # Images already displayed in galleries should not appear a second time.
    component_data = json.dumps([x.to_dict() for x in message.components])
    for attachment in message.attachments:
        if attachment.url not in component_data and ('attachment://'+attachment.filename) not in component_data:
            result += attachment_html(attachment)
    stickers = getattr(message,'stickers',[])
    if isinstance(stickers,(list,tuple)):
        for sticker in stickers: result += picture(str(sticker.url),sticker.name,'sticker')
    reactions = getattr(message,'reactions',[])
    if isinstance(reactions,(list,tuple)) and reactions:
        result += '<div class="reactions">'+''.join(f'<span>{emoji_html(r.emoji)} {int(r.count)}</span>' for r in reactions)+'</div>'
    return result+'</div></article>'


CSS = '''
:root{color-scheme:dark;--bg:#313338;--panel:#2b2d31;--muted:#949ba4}*{box-sizing:border-box}body{margin:0;background:#1e1f22;color:#dbdee1;font:15px/1.45 "Segoe UI",Arial,sans-serif}a{color:#00a8fc;text-decoration:none}a:hover{text-decoration:underline}
.app{max-width:1280px;margin:auto;min-height:100vh;display:grid;grid-template-columns:224px minmax(0,1fr)}aside{background:var(--panel);padding:22px 14px}aside h2{font-size:17px;color:#f2f3f5;margin:0 6px 28px}.channel-label{font-size:11px;font-weight:700;color:var(--muted);letter-spacing:.8px;margin:22px 8px 8px}.channel{padding:9px;background:#404249;border-radius:5px;color:#f2f3f5;overflow-wrap:anywhere}aside small{display:block;color:var(--muted);margin:16px 8px}.brand{display:grid;place-items:center;background:#062b38;color:#20ddef;border:1px solid #146275;width:38px;height:38px;border-radius:12px;font-weight:900;font-size:24px;margin:0 6px 16px}
main{min-width:0;background:var(--bg)}.topbar{min-height:54px;border-bottom:1px solid #222428;padding:14px 24px;display:flex;align-items:center;gap:12px;flex-wrap:wrap}.hash{color:var(--muted);font-size:24px}.topbar strong{color:#f2f3f5}.topbar small{margin-left:auto;color:var(--muted)}.intro{padding:30px 28px 12px}.intro h1{font-size:27px;line-height:1.2;margin:14px 0 8px;color:#f2f3f5}.intro p{color:#b5bac1;margin:4px 0}.status{font-size:11px;font-weight:700;color:#b8f5de;background:#21493d;border:1px solid #356651;padding:3px 8px;border-radius:4px}.summary{margin:12px 28px 24px;background:var(--panel);border:1px solid #242529;border-left:3px solid #20ddef;border-radius:7px;padding:14px 18px}.summary summary{cursor:pointer;font-weight:600;color:#f2f3f5}.metadata{display:flex;gap:28px;flex-wrap:wrap;margin:14px 0}.metadata small{display:block;color:var(--muted)}dt{font-weight:600;color:#f2f3f5;margin-top:12px}dd{margin:4px 0;white-space:pre-wrap;overflow-wrap:anywhere}
.date-divider{margin:24px 20px 14px;border-top:1px solid #45474e;text-align:center;height:1px}.date-divider span{position:relative;top:-11px;padding:0 10px;background:var(--bg);font-size:12px;font-weight:600;color:var(--muted)}.message{position:relative;padding:4px 28px 4px 72px;margin-top:16px;min-height:48px}.message:hover{background:#2e3035}.avatar-slot{position:absolute;left:20px;top:5px}.avatar,.avatar-fallback{width:40px;height:40px;border-radius:50%}.avatar-fallback{display:grid;place-items:center;background:#5865f2;color:white;font-weight:bold}.message-header{display:flex;align-items:center;gap:8px;margin-bottom:2px;flex-wrap:wrap}.message-header b{font-size:16px;font-weight:600}.message-header time{font-size:11px;color:var(--muted)}.bot-badge{font-size:10px;font-weight:600;background:#5865f2;color:#fff;padding:0 4px;border-radius:3px}.compact-time{display:none;position:absolute;left:21px;top:5px;color:var(--muted);font-size:10px}.grouped{margin-top:0;min-height:26px}.grouped .avatar-slot,.grouped .message-header{display:none}.grouped:hover .compact-time{display:block}.reply{display:block;color:var(--muted);font-size:12px;margin-bottom:5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.reply~.avatar-slot{top:28px}
p{margin:0 0 5px}p:last-child{margin-bottom:0}.message-content{overflow-wrap:anywhere}small,.subtext{color:var(--muted);font-size:12px}.message-content h1{font-size:24px}.message-content h2{font-size:20px}h3{font-size:17px;margin:6px 0 8px}h1,h2,h3{color:#f2f3f5}blockquote{margin:5px 0;padding:0 12px;border-left:4px solid #4e5058}code{background:#1e1f22;font:13px Consolas,monospace;padding:2px 4px;border-radius:3px}pre{background:#2b2d31;border:1px solid #1e1f22;border-radius:5px;padding:12px;overflow:auto;max-width:100%}pre code{background:none;padding:0}.mention{background:#5865f24d;color:#c9cdfb;border-radius:3px;padding:0 2px}.emoji{width:22px;height:22px;vertical-align:middle;object-fit:contain}.spoiler{background:#1e1f22;color:transparent;border-radius:3px;cursor:pointer}.spoiler:hover,.spoiler:focus{color:inherit;background:#45474e}.spoiler img{filter:blur(20px)}.spoiler:hover img,.spoiler:focus img{filter:none}
.container,.embed{background:#2b2d31;border:1px solid #202125;border-left:4px solid #20ddef;border-radius:8px;max-width:620px;padding:16px;margin:8px 0}.container hr{border:0;border-top:1px solid #41434a;margin:13px 0}.component-text{margin:10px 0;overflow-wrap:anywhere}.gallery .image{width:100%;max-height:260px;object-fit:cover;border-radius:5px}.image{display:block;max-width:100%;max-height:400px;object-fit:contain;border-radius:6px}.actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}.button{display:inline-flex;align-items:center;gap:5px;padding:7px 12px;background:#4e5058;border-radius:4px;font-size:13px;font-weight:500;color:#fff}.style-1{background:#5865f2}.style-3{background:#248046}.style-4{background:#da373c}.select{padding:10px 12px;background:#1e1f22;border:1px solid #18191c;border-radius:4px;width:100%;color:#b5bac1}.select span{float:right}.fields{display:flex;flex-wrap:wrap;gap:12px;margin-top:8px}.field{width:100%}.field.inline{flex:1;min-width:120px}.thumbnail{max-width:80px;max-height:80px;border-radius:4px}.section{display:flex;justify-content:space-between;gap:14px}.section .component-text{flex:1}.embed-author{font-weight:600;font-size:13px;margin-bottom:8px}.attachment{margin:8px 0;max-width:560px}.file{display:flex;align-items:center;gap:12px;background:#2b2d31;border:1px solid #232428;padding:12px;border-radius:5px}.file small{display:block}.file>span{margin-left:auto}video,audio{display:block;max-width:100%;margin-bottom:4px}.sticker{width:160px;height:160px;object-fit:contain}.reactions{display:flex;gap:4px;margin-top:7px}.reactions>span{background:#2b2d31;border:1px solid #45474e;border-radius:7px;padding:2px 7px;font-size:13px}.reactions .emoji{width:18px;height:18px}footer{margin:28px;color:var(--muted);font-size:12px;border-top:1px solid #45474e;padding-top:16px}
@media(max-width:760px){.app{display:block}aside{display:none}.intro,.topbar{padding-left:18px;padding-right:18px}.summary{margin-left:18px;margin-right:18px}.message{padding-right:16px;padding-left:62px}.avatar-slot{left:12px}.compact-time{left:12px}.topbar small{margin-left:0}.intro h1{font-size:23px}}
'''


def html_header(ticket):
    pairs = ''.join(f'<dt>{esc(q)}</dt><dd>{esc(a)}</dd>' for q,a in zip(CATEGORIES[ticket['category']][3],json.loads(ticket['answers'])))
    title = f'{ticket["category"]}・{ticket["owner_name"]}'
    hosts = ' '.join('https://'+h for h in sorted(MEDIA_HOSTS))
    return f'''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src {hosts}; media-src {hosts}; base-uri 'none'; form-action 'none'">
<title>RyzeMC — Ticket #{ticket['id']:04d}</title><style>{CSS}</style></head><body><div class="app">
<aside><div class="brand">R</div><h2>RyzeMC</h2><div class="channel-label">ATENDIMENTOS ARQUIVADOS</div><div class="channel"># {esc(title)}</div><small>Histórico de atendimento<br>Somente leitura</small></aside>
<main><div class="topbar"><span class="hash">#</span><strong>{esc(title)}</strong><small>Ticket #{ticket['id']:04d} · Transcript</small></div>
<section class="intro"><span class="status">ENCERRADO</span><h1>Histórico do atendimento</h1><p>Esta é a conversa de {esc(ticket['owner_name'])} com a equipe do RyzeMC.</p></section>
<details class="summary"><summary>Informações do ticket · {esc(CATEGORIES[ticket['category']][0])}</summary><div class="metadata"><div><small>Autor</small>{esc(ticket['owner_name'])} · {ticket['owner_id']}</div><div><small>Atendente · ID</small>{ticket['assignee_id'] or 'Não assumido'}</div><div><small>Encerrado por · ID</small>{ticket['closed_by']}</div></div><p><b>Motivo:</b> {esc(ticket['reason'])}</p><p><small>{esc(ticket['closed_at'])}</small></p><dl>{pairs}</dl></details><div class="conversation">'''


async def export_html(channel,ticket,destination):
    temporary = destination.with_suffix('.tmp')
    try:
        with temporary.open('w',encoding='utf-8') as output:
            output.write(html_header(ticket)); previous = None
            async for message in channel.history(limit=None,oldest_first=True):
                output.write(message_html(message,previous,getattr(channel,'guild',None))); previous = message
            output.write('</div><footer>Fim do histórico · Horários em UTC−3. Cópia do conteúdo disponível no encerramento; mensagens apagadas anteriormente não são recuperadas. Imagens, avatares e emojis são carregados do Discord e precisam de internet; links podem expirar. Botões são apenas uma representação visual.</footer></main></div></body></html>')
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)
