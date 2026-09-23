"""Persistent role snapshots taken when a member leaves."""
import asyncio
import json
import sqlite3
from collections import defaultdict
import discord
import config as c
import logs


class RoleRestore:
    def __init__(self, bot, folder=None):
        self.bot = bot
        folder = folder or c.DATA_DIR
        folder.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(folder / 'member-roles.sqlite3')
        self.db.execute('CREATE TABLE IF NOT EXISTS snapshots (user_id INTEGER PRIMARY KEY, roles TEXT NOT NULL)')
        self.db.commit()
        self.locks = defaultdict(asyncio.Lock)

    def saved(self, user_id):
        row = self.db.execute('SELECT roles FROM snapshots WHERE user_id=?', (user_id,)).fetchone()
        return json.loads(row[0]) if row else []

    async def save(self, member):
        if member.guild.id != c.GUILD_ID or member.bot:
            return
        async with self.locks[member.id]:
            ids = [r.id for r in member.roles if not r.is_default() and not r.managed and r.id != c.MEMBER_ROLE_ID]
            if ids:
                self.db.execute('INSERT OR REPLACE INTO snapshots VALUES (?,?)', (member.id, json.dumps(ids)))
            else:
                self.db.execute('DELETE FROM snapshots WHERE user_id=?', (member.id,))
            self.db.commit()

    async def restore(self, member):
        if member.guild.id != c.GUILD_ID or member.bot:
            return
        async with self.locks[member.id]:
            ids = self.saved(member.id)
            if not ids:
                return
            # REST state may include roles added by onboarding since the join event.
            try:
                current = await member.guild.fetch_member(member.id)
            except discord.NotFound:
                return
            restored, pending, unavailable = [], [], []
            present = {r.id for r in current.roles}
            for rid in ids:
                role = member.guild.get_role(rid)
                if role is None or role.managed or role.is_default():
                    unavailable.append(rid)
                    continue
                if rid in present:
                    continue
                if not member.guild.me.guild_permissions.manage_roles or role >= member.guild.me.top_role:
                    pending.append(rid)
                    continue
                try:
                    await current.add_roles(role, reason='Restaurar cargos salvos na saída — RyzeBot', atomic=True)
                except (discord.HTTPException, discord.RateLimited):
                    pending.append(rid)
                else:
                    restored.append(rid)
            if pending:
                self.db.execute('UPDATE snapshots SET roles=? WHERE user_id=?', (json.dumps(pending), member.id))
            else:
                self.db.execute('DELETE FROM snapshots WHERE user_id=?', (member.id,))
            self.db.commit()
            names = lambda values: ', '.join(f'<@&{rid}>' for rid in values) or 'Nenhum'
            title = '♻️ Membro reentrou e recebeu seus cargos de volta' if restored else '♻️ Verificação dos cargos salvos na reentrada'
            await self.bot.audit.emit(title, f'**Membro:** <@{member.id}> (`{member.id}`)\n**Cargos devolvidos:** {names(restored)}\n**Pendentes por permissão/hierarquia ou falha:** {names(pending)}\n**Indisponíveis:** {names(unavailable)}\n**Responsável:** RyzeBot')

    async def recover(self, guild):
        for (uid,) in self.db.execute('SELECT user_id FROM snapshots').fetchall():
            member = guild.get_member(uid)
            if member:
                try:
                    await self.restore(member)
                except Exception:
                    logs.get_logger('ryzebot.roles').exception('Restauração pendente para %s', uid)

    def close(self):
        self.db.close()
