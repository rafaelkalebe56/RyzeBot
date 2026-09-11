from io import BytesIO
import unicodedata
from PIL import Image, ImageDraw, ImageFont, ImageOps
from config import BASE


def font(size):
    return ImageFont.truetype(str(BASE / 'assets' / 'DejaVuSans.ttf'), size)


def fit(draw, text, width, size):
    while size > 18 and draw.textbbox((0, 0), text, font=font(size))[2] > width:
        size -= 1
    while text and draw.textbbox((0, 0), text, font=font(size))[2] > width:
        text = text[:-2] + '…'
    return text, font(size)


def make_card(name, avatar_bytes=None):
    image = Image.open(BASE / 'assets' / 'welcome.png').convert('RGBA').resize((1200, 600), Image.Resampling.LANCZOS)
    shade = Image.new('RGBA', image.size)
    pen = ImageDraw.Draw(shade)
    for x in range(850):
        pen.line((x, 0, x, 600), fill=(2, 14, 38, int(155 * (1 - x / 850))))
    image = Image.alpha_composite(image, shade)
    draw = ImageDraw.Draw(image)
    draw.ellipse((42, 165, 282, 405), fill='#20DDEF')
    draw.ellipse((49, 172, 275, 398), fill='#07192D')
    if avatar_bytes:
        try:
            avatar = ImageOps.fit(Image.open(BytesIO(avatar_bytes)).convert('RGBA'), (212, 212))
        except (OSError, ValueError):
            avatar = None
    else:
        avatar = None
    if avatar is None:
        avatar = Image.new('RGBA', (212, 212), '#145D79')
        ImageDraw.Draw(avatar).text((68, 52), 'R', font=font(88), fill='#95EEFF')
    mask = Image.new('L', (212, 212))
    ImageDraw.Draw(mask).ellipse((0, 0, 211, 211), fill=255)
    image.paste(avatar, (56, 179), mask)
    draw = ImageDraw.Draw(image)
    name = ''.join(c for c in name if not unicodedata.category(c).startswith('C')).strip() or 'Membro'
    name = name[:100]
    text, heading_font = fit(draw, 'BOAS-VINDAS AO RYZEMC!', 530, 28)
    draw.text((316, 209), text, font=heading_font, fill='#27E5F5', stroke_width=1, stroke_fill='#063053')
    text, name_font = fit(draw, name, 530, 76)
    draw.text((312, 249), text, font=name_font, fill='white', stroke_width=1, stroke_fill='#09213D')
    draw.text((316, 346), 'Que bom ter você aqui!', font=font(30), fill='#D2F6FF', stroke_width=1, stroke_fill='#09213D')
    output = BytesIO()
    image.convert('RGB').save(output, format='PNG', optimize=True)
    output.seek(0)
    return output
