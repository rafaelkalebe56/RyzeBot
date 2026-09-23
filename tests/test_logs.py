import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
import asyncio
import discord
import logs


class LogsTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_reports_permission_and_version(self):
        service = logs.Logs(NS())
        service.emit = AsyncMock()
        guild = NS(me=NS(guild_permissions=NS(view_audit_log=False)))
        await service.start(guild)
        await service.start(guild)
        service.emit.assert_awaited_once()
        self.assertIn('auditoria-v3', service.emit.call_args.args[1])
        self.assertIn('SEM PERMISSÃO', service.emit.call_args.args[1])
        await service.stop()

    async def test_poll_recovers_actor_without_gateway_duplicates(self):
        service = logs.Logs(NS(user=NS(id=999)))
        service.emit = AsyncMock()
        entry = NS(id=987,user_id=321,target=NS(id=123),reason=None,
                   action=discord.AuditLogAction.channel_update,before={'name':'old'},after={'name':'new'})
        async def history(**kwargs):
            yield entry
        guild=NS(me=NS(guild_permissions=NS(view_audit_log=True)),audit_logs=history)
        with patch('logs.asyncio.sleep',new=AsyncMock(side_effect=asyncio.CancelledError)):
            with self.assertRaises(asyncio.CancelledError):
                await service.poll(guild)
        await service.audit_entry(entry)
        service.emit.assert_awaited_once()
        self.assertIn('<@321>', service.emit.call_args.args[1])

    def test_invites_no_guessing(self):
        one = NS(code='one', uses=4)
        self.assertIs(logs.invite_delta({'one':3}, [one]), one)
        for previous, current in [(None,[one]), ({},[one]), ({'one':4},[one]),
                                  ({'one':1},[one]), ({'one':3,'two':0},[one,NS(code='two',uses=1)])]:
            self.assertIsNone(logs.invite_delta(previous,current))

    async def test_central_send_disables_mentions(self):
        channel = NS(send=AsyncMock(return_value='sent'))
        result = await logs.send(channel,text='@everyone <@123>')
        self.assertEqual(result,'sent')
        self.assertFalse(channel.send.call_args.kwargs['allowed_mentions'].everyone)
        self.assertFalse(channel.send.call_args.kwargs['allowed_mentions'].users)
        self.assertIsInstance(channel.send.call_args.kwargs['view'],discord.ui.LayoutView)

    async def test_join_snapshot_refreshes_and_attributes_once(self):
        invite = NS(code='abc',uses=1,inviter=NS(id=7))
        guild = NS(invites=AsyncMock(return_value=[invite]))
        member = NS(id=8,guild=guild,created_at=discord.utils.utcnow())
        service = logs.Logs(NS())
        service.invites = {'abc':0}
        service.emit = AsyncMock()
        await service.joined(member)
        self.assertIn('<@7>',service.emit.call_args.args[1])
        await service.joined(member)
        self.assertIn('Convite não identificado',service.emit.call_args.args[1])

    async def test_delete_suppresses_cleanup_and_log_channel(self):
        service = logs.Logs(NS())
        service.emit = AsyncMock()
        logs.suppress_delete(42)
        await service.deleted(NS(channel_id=10,message_id=42))
        await service.deleted(NS(channel_id=logs.c.TICKET_LOG_ID,message_id=43))
        service.emit.assert_not_awaited()
        await service.deleted(NS(channel_id=10,message_id=44,cached_message=None))
        self.assertIn('não disponíveis',service.emit.call_args.args[1])

    async def test_edit_ignores_embed_refresh_and_bot(self):
        service = logs.Logs(NS())
        service.emit = AsyncMock()
        await service.edited(NS(channel_id=10,data={'embeds':[]}))
        await service.edited(NS(channel_id=10,data={'content':'new','author':{'bot':True}},cached_message=None))
        service.emit.assert_not_awaited()

    async def test_invite_create_delete_updates_only_known_baseline(self):
        service = logs.Logs(NS())
        invite=NS(code='abc',uses=0)
        await service.invite_created(invite)
        self.assertIsNone(service.invites)
        service.invites={}
        await service.invite_created(invite)
        self.assertEqual(service.invites,{'abc':0})
        await service.invite_deleted(invite)
        self.assertEqual(service.invites,{})
