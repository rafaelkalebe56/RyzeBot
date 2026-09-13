"""Ticket definitions and durable state. One bot replica owns this database."""
import json
import sqlite3
from datetime import datetime, timezone

ASSUME = '<:assumir:1548387873970061372>'
END = '<:encerrar:1548387120559816734>'
STAR = '<:estrela:1548413001990799411>'
CLOCK = '<:relogio:1548690461982466078>'
WAITING = '<a:aguardando:1548691281193205861>'
CATEGORIES = {
    'denuncia': ('Denunciar', '<:denuncia:1548369485717704725>', 'Relate uma situação à equipe.', [
        'Quem deseja denunciar?', 'O que aconteceu?', 'Quando aconteceu?', 'Onde aconteceu?', 'Possui provas?']),
    'duvidas': ('Dúvidas', '<:duvida:1548369488578224261>', 'Tire suas dúvidas sobre o servidor.', ['Qual é sua dúvida?']),
    'parceria': ('Parceria', '<:parceria:1548369489886838905>', 'Apresente sua comunidade e proposta.', [
        'Qual é o nome do servidor?', 'Qual é o convite do servidor?', 'Conte um pouco sobre a comunidade.', 'Qual é a proposta de parceria?']),
    'bug': ('Reportar bug', '<:bug:1548369487126990991>', 'Avise sobre erros ou problemas.', [
        'Onde aconteceu?', 'Qual foi o erro?', 'Como podemos reproduzir o problema?', 'Possui imagens ou vídeos para nos mostrar?']),
    'criador': ('Seja um criador', '<:criador:1548369491086282834>', 'Conte sobre suas redes e sua proposta.', [
        'Qual é a rede social?', 'Quais são os links das suas redes?', 'Conte um pouco sobre sua proposta.']),
    'apoiador': ('Seja um apoiador', '<:apoiador:1548369492466466866>', 'Doações, boosts e outras formas de apoio.', [
        'Como deseja apoiar?', 'Conte mais sobre seu apoio ou tire suas dúvidas.']),
}


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(folder / 'tickets.sqlite3')
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS tickets (
            id INTEGER PRIMARY KEY AUTOINCREMENT, guild_id INTEGER NOT NULL,
            owner_id INTEGER NOT NULL, owner_name TEXT NOT NULL, category TEXT NOT NULL,
            answers TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'creating',
            channel_id INTEGER UNIQUE, message_id INTEGER, assignee_id INTEGER,
            created_at TEXT NOT NULL, closed_at TEXT, closed_by INTEGER, reason TEXT,
            log_message_id INTEGER, dm_message_id INTEGER UNIQUE, dm_failed INTEGER DEFAULT 0,
            rating INTEGER, comment TEXT, rating_logged INTEGER DEFAULT 0
        );
        CREATE UNIQUE INDEX IF NOT EXISTS one_active_ticket ON tickets(guild_id,owner_id)
          WHERE state IN ('creating','open','claimed','closing');
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        ''')

    def get(self, ticket_id):
        row = self.db.execute('SELECT * FROM tickets WHERE id=?', (ticket_id,)).fetchone()
        return dict(row) if row else None

    def find(self, field, value):
        assert field in ('channel_id', 'dm_message_id')
        row = self.db.execute(f'SELECT * FROM tickets WHERE {field}=?', (value,)).fetchone()
        return dict(row) if row else None

    def active(self, guild, owner):
        row = self.db.execute("SELECT * FROM tickets WHERE guild_id=? AND owner_id=? AND state IN ('creating','open','claimed','closing')", (guild, owner)).fetchone()
        return dict(row) if row else None

    def create(self, guild, owner, name, category, answers):
        with self.db:
            cur = self.db.execute('INSERT INTO tickets(guild_id,owner_id,owner_name,category,answers,created_at) VALUES(?,?,?,?,?,?)',
                                  (guild, owner, name, category, json.dumps(answers, ensure_ascii=False), now()))
        return self.get(cur.lastrowid)

    def update(self, ticket_id, **values):
        allowed = set(self.get(ticket_id)) - {'id', 'guild_id', 'owner_id'}
        assert values and set(values) <= allowed
        with self.db:
            self.db.execute('UPDATE tickets SET ' + ','.join(k+'=?' for k in values) + ' WHERE id=?', (*values.values(), ticket_id))

    def claim(self, ticket_id, staff):
        with self.db:
            return self.db.execute("UPDATE tickets SET assignee_id=?,state='claimed' WHERE id=? AND state='open' AND assignee_id IS NULL", (staff,ticket_id)).rowcount == 1

    def rate(self, ticket_id, owner, rating, comment):
        if not 1 <= rating <= 5 or not comment.strip():
            raise ValueError('Nota ou comentário inválido')
        with self.db:
            return self.db.execute("UPDATE tickets SET rating=?,comment=? WHERE id=? AND owner_id=? AND state='closed' AND rating IS NULL", (rating,comment.strip(),ticket_id,owner)).rowcount == 1

    def setting(self, key, value=None):
        if value is not None:
            with self.db:
                self.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key,str(value)))
        row = self.db.execute('SELECT value FROM settings WHERE key=?', (key,)).fetchone()
        return row[0] if row else None

    def rows(self):
        return [dict(r) for r in self.db.execute('SELECT * FROM tickets')]
