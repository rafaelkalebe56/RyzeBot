import os
from pathlib import Path
from dotenv import load_dotenv

BASE = Path(__file__).resolve().parent
load_dotenv(BASE / '.env')
GUILD_ID = int(os.getenv('GUILD_ID', '1532183952427581491'))
WELCOME_CHANNEL_ID = int(os.getenv('WELCOME_CHANNEL_ID', '1541635549465677894'))
RULES_CHANNEL_ID = int(os.getenv('RULES_CHANNEL_ID', '1532183953489006786'))
MEMBER_ROLE_ID = int(os.getenv('MEMBER_ROLE_ID', '1540148986021810267'))
BOT_ROLE_ID = int(os.getenv('BOT_ROLE_ID', '1540147333898047599'))
CYAN = 0x20DDEF
WELCOME_EMOJI = '<a:boas_vindas:1548078324054499379>'
RULES_EMOJI = '<:regras:1548078360645599283>'
SERVER_EMOJI = '<:servidor:1548078380610490559>'
RULES_URL = f'https://discord.com/channels/{GUILD_ID}/{RULES_CHANNEL_ID}'
SERVER_URL = f'https://discord.com/channels/{GUILD_ID}'
