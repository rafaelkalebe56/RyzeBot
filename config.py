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
TICKETS_ENABLED = os.getenv('TICKETS_ENABLED', 'false').lower() == 'true'
TICKET_PANEL_ID = int(os.getenv('TICKET_PANEL_ID', '1541537702107676672'))
TICKET_OPEN_CATEGORY_ID = int(os.getenv('TICKET_OPEN_CATEGORY_ID', '1541537672063881266'))
TICKET_ARCHIVE_CATEGORY_ID = int(os.getenv('TICKET_ARCHIVE_CATEGORY_ID', '1541631057718411284'))
TICKET_LOG_ID = int(os.getenv('TICKET_LOG_ID', '1541537942416400595'))
STAFF_ROLE_IDS = tuple(int(x.strip()) for x in os.getenv('STAFF_ROLE_IDS', '1541640875887697970').split(',') if x.strip())
DATA_DIR = Path(os.getenv('DATA_DIR') or os.getenv('RAILWAY_VOLUME_MOUNT_PATH') or str(BASE / 'data'))
