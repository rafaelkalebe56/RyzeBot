import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import discord
import config as c
from role_restore import RoleRestore
from logs import Logs


class Role:
    def __init__(self, rid, *, managed=False, high=False, default=False):
        self.id, self.managed, self.high, self.default = rid, managed, high, default
    def is_default(self):
        return self.default
    def __ge__(self, other):
        return self.high


class RestoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bot = NS(audit=NS(emit=AsyncMock()))
        self.service = RoleRestore(self.bot, Path(self.tmp.name))
        self.roles = {10:Role(10),20:Role(20,high=True),30:Role(30,managed=True)}
        self.guild = NS(id=c.GUILD_ID, get_role=lambda rid:self.roles.get(rid),
                        me=NS(top_role=Role(100),guild_permissions=NS(manage_roles=True)))
        self.member = NS(id=123,bot=False,guild=self.guild,roles=[],add_roles=AsyncMock())
        self.guild.fetch_member = AsyncMock(return_value=self.member)

    async def asyncTearDown(self):
        self.service.close()
        self.tmp.cleanup()

    async def test_member_only_clears_old_snapshot(self):
        self.member.roles=[Role(10)]
        await self.service.save(self.member)
        self.member.roles=[Role(c.GUILD_ID,default=True),Role(c.MEMBER_ROLE_ID)]
        await self.service.save(self.member)
        self.assertEqual(self.service.saved(123),[])

    async def test_restore_survives_restart_and_logs_return(self):
        self.member.roles=[Role(c.MEMBER_ROLE_ID),Role(10),Role(30,managed=True)]
        await self.service.save(self.member)
        self.service.close()
        self.service=RoleRestore(self.bot,Path(self.tmp.name))
        self.member.roles=[]
        await self.service.restore(self.member)
        self.member.add_roles.assert_awaited_once()
        self.assertEqual(self.member.add_roles.call_args.args[0].id,10)
        self.assertTrue(self.member.add_roles.call_args.kwargs['atomic'])
        self.assertIn('recebeu seus cargos de volta',self.bot.audit.emit.call_args.args[0])
        self.assertEqual(self.service.saved(123),[])
        await self.service.restore(self.member)
        self.member.add_roles.assert_awaited_once()

    async def test_missing_managed_hierarchy_and_failure(self):
        self.member.roles=[Role(10),Role(20),Role(30),Role(40)]
        await self.service.save(self.member)
        self.member.roles=[]
        self.member.add_roles.side_effect=discord.Forbidden(NS(status=403,reason='Forbidden'),'No')
        await self.service.restore(self.member)
        self.assertEqual(self.service.saved(123),[10,20])
        self.assertNotIn('recebeu seus cargos de volta',self.bot.audit.emit.call_args.args[0])

    async def test_onboarding_roles_preserved_not_readded(self):
        self.member.roles=[Role(10)]
        await self.service.save(self.member)
        await self.service.restore(self.member)
        self.member.add_roles.assert_not_awaited()
        self.assertEqual(self.service.saved(123),[])

    async def test_audit_actor_is_from_entry_not_target(self):
        service=Logs(NS(user=NS(id=999)))
        service.emit=AsyncMock()
        entry=NS(id=100,user_id=777,target=NS(id=123),reason='Teste',
                 action=discord.AuditLogAction.member_role_update,before={'roles':[]},after={'roles':[Role(10)]})
        await service.audit_entry(entry)
        await service.audit_entry(entry)
        service.emit.assert_awaited_once()
        self.assertIn('**Responsável:** <@777>',service.emit.call_args.args[1])
        self.assertIn('123',service.emit.call_args.args[1])

    async def test_bot_cleanup_audit_not_duplicated(self):
        service=Logs(NS(user=NS(id=999)))
        service.emit=AsyncMock()
        await service.audit_entry(NS(id=100,user_id=999,action=discord.AuditLogAction.message_delete))
        service.emit.assert_not_awaited()
