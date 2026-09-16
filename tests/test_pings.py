import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import discord
import pings
from ticket_views import Panel as TicketPanel


def member(uid, ids=(), bot=False):
    return NS(id=uid, roles=[NS(id=x) for x in ids], bot=bot)


def interaction(uid=1, guild_id=pings.c.GUILD_ID):
    return NS(user=NS(id=uid), guild_id=guild_id,
              response=NS(is_done=lambda: True, defer=AsyncMock()),
              followup=NS(send=AsyncMock()))


class PingsTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.bot = NS(get_channel=lambda _: None)
        self.service = pings.Pings(self.bot, Path(self.temp.name))
        self.service.write_log = AsyncMock()

    async def asyncTearDown(self):
        await self.service.stop()
        self.temp.cleanup()

    async def test_counts_overlap_exclude_bots(self):
        a, b = list(pings.ROLES)[:2]
        groups = pings.summarize([member(1, [a,b]), member(2), member(3, [a], True)])
        self.assertEqual(groups[a], [1])
        self.assertEqual(groups[b], [1])
        self.assertEqual(groups[0], [2])

    async def test_private_owner_checks(self):
        for view in (pings.Stats(self.service, pings.summarize([])), pings.People(self.service, 'Teste', [])):
            self.assertFalse(await view.interaction_check(interaction(55)))
            self.assertTrue(await view.interaction_check(interaction(pings.OWNER_ID)))
            view.to_components()

    async def test_individual_add_remove(self):
        rid = next(iter(pings.ROLES))
        self.service.member = AsyncMock(return_value=member(1, [rid]))
        for action, expected in [('add', set(pings.ROLES)-{rid}), ('remove', {rid})]:
            i = interaction()
            await pings.Action(self.service, action, action, '🔔').callback(i)
            view = i.followup.send.call_args.kwargs['view']
            choice = next(x for x in view.walk_children() if isinstance(x, pings.Choice))
            self.assertEqual({int(x.value) for x in choice.options}, expected)

    async def test_first_assignment_log_and_idempotency(self):
        rid = next(iter(pings.ROLES))
        role = NS(id=rid, managed=False)
        # Comparison with a fake top role supported by the fake role itself.
        class Role:
            id = rid
            managed = False
            def __ge__(self, other):
                return False
        role = Role()
        target = member(1)
        target.guild = NS(get_role=lambda _: role, me=NS(top_role=object(), guild_permissions=NS(manage_roles=True)))
        async def add(*args, **kwargs):
            target.roles = [role]
        target.add_roles = AsyncMock(side_effect=add)
        target.remove_roles = AsyncMock()
        self.service.member = AsyncMock(return_value=target)
        await self.service.change(interaction(guild_id=None), {rid}, True)
        await self.service.change(interaction(guild_id=None), {rid}, True)
        self.service.write_log.assert_awaited_once()
        self.assertIn('**DM**', self.service.write_log.call_args.args[0])
        target.add_roles.assert_awaited_once()
        self.assertTrue(target.add_roles.call_args.kwargs['atomic'])

    async def test_existing_ping_no_log(self):
        rid = next(iter(pings.ROLES))
        target = member(1, [rid])
        target.guild = NS(me=NS(guild_permissions=NS(manage_roles=True)))
        self.service.member = AsyncMock(return_value=target)
        await self.service.change(interaction(), {rid}, True)
        self.service.write_log.assert_not_awaited()

    async def test_invalid_role_never_mutates(self):
        self.service.member = AsyncMock()
        await self.service.change(interaction(), {123}, True)
        self.service.member.assert_not_awaited()

    async def test_confirmed_resend_replaces_previous_and_skips_members_with_roles(self):
        rid = next(iter(pings.ROLES))
        targets = {1: member(1), 2: member(2, [rid])}
        for target in targets.values():
            target.send = AsyncMock(return_value=NS(id=999))
        self.service.remove_previous_panel = AsyncMock()
        self.service.member = AsyncMock(side_effect=lambda uid: targets[uid])
        with patch('pings.asyncio.sleep', new=AsyncMock()):
            await self.service.send_reminders([1,2])
            await self.service.send_reminders([1,2])
        self.assertEqual(targets[1].send.await_count, 2)
        self.service.remove_previous_panel.assert_awaited_once_with(targets[1])
        targets[2].send.assert_not_awaited()
        self.assertEqual(self.service.delivery(1), ('sent',))
        self.service.db.close()
        self.service = pings.Pings(self.bot, Path(self.temp.name))
        self.assertEqual(self.service.delivery(1), ('sent',))

    async def test_summary_updates_private_confirmation_when_logs_fail(self):
        target = member(1)
        target.send = AsyncMock(return_value=NS(id=999))
        self.service.member = AsyncMock(return_value=target)
        self.service.write_log = AsyncMock(side_effect=RuntimeError('Logs indisponíveis'))
        i = NS(edit_original_response=AsyncMock())
        with patch('pings.asyncio.sleep', new=AsyncMock()), self.assertLogs('ryzebot.pings', level='ERROR'):
            await self.service.send_reminders([1], interaction=i)
        text = i.edit_original_response.call_args.kwargs['content']
        self.assertIn('Enviados: **1**', text)
        self.assertEqual(self.service.last_report(), text)
        self.assertIn('Resultado dos lembretes', str(pings.Stats(self.service, pings.summarize([])).to_components()))
        self.assertEqual(self.service.db.execute('SELECT logged FROM reports').fetchone(), (0,))
        # A restart retries only the summary, never the delivered DM.
        self.service.db.close()
        self.service = pings.Pings(self.bot, Path(self.temp.name))
        self.service.write_log = AsyncMock()
        await self.service.flush_logs()
        await self.service.flush_logs()
        self.service.write_log.assert_awaited_once_with(text)
        target.send.assert_awaited_once()

    async def test_expired_confirmation_still_logs_summary(self):
        i = NS(edit_original_response=AsyncMock(side_effect=RuntimeError('Expirou')))
        with self.assertLogs('ryzebot.pings', level='ERROR'):
            await self.service.send_reminders([], interaction=i)
        self.service.write_log.assert_awaited_once()
        self.assertIn('Enviados: **0**', self.service.last_report())
        self.assertEqual(self.service.db.execute('SELECT logged FROM reports').fetchone(), (1,))

    async def test_previous_panel_removal_preserves_other_messages(self):
        self.bot.user = NS(id=100)
        data = pings.Panel(self.service).to_components()
        panel = NS(author=NS(id=100), components=[NS(to_dict=lambda value=value: value) for value in data], delete=AsyncMock())
        other = NS(author=NS(id=100), components=[], delete=AsyncMock())
        async def history(**kwargs):
            for item in [other, panel]:
                yield item
        target = NS(id=1, create_dm=AsyncMock(return_value=NS(history=history)))
        self.service.db.execute("INSERT INTO deliveries(user_id,status) VALUES (1,'sent')")
        await self.service.remove_previous_panel(target)
        panel.delete.assert_awaited_once()
        other.delete.assert_not_awaited()

    async def test_summary_counts_delivery_failures(self):
        target = member(1)
        target.send = AsyncMock(side_effect=discord.Forbidden(NS(status=403, reason='Forbidden'), 'DM fechada'))
        self.service.member = AsyncMock(return_value=target)
        with patch('pings.asyncio.sleep', new=AsyncMock()):
            await self.service.send_reminders([1])
        self.assertIn('Falhas de DM: **1**', self.service.last_report())
        self.assertIn('Não processados: **0**', self.service.last_report())

    async def test_panel_deduplicates_only_own_panel(self):
        self.bot.user = NS(id=100)
        view = pings.Panel(self.service)
        components = [NS(to_dict=lambda data=data: data) for data in view.to_components()]
        def message(uid, author):
            return NS(id=uid, author=NS(id=author), components=components, delete=AsyncMock())
        first, duplicate, other = message(1,100), message(2,100), message(3,200)
        async def history(**kwargs):
            for msg in (first,duplicate,other):
                yield msg
        channel = NS(history=history, fetch_message=AsyncMock(return_value=first), send=AsyncMock())
        self.bot.get_channel = lambda _: channel
        await self.service.ensure_panel()
        await self.service.ensure_panel()
        duplicate.delete.assert_awaited_once()
        first.delete.assert_not_awaited()
        other.delete.assert_not_awaited()
        channel.send.assert_not_awaited()

    async def test_publish_panel_with_real_banner_and_restore(self):
        self.assertTrue((pings.c.BASE / 'assets' / 'ping-panel.png').exists())
        async def history(**kwargs):
            for msg in []:
                yield msg
        async def send(**kwargs):
            attachment = kwargs['file']
            self.assertFalse(attachment.fp.closed)
            self.assertEqual(attachment.filename, 'ping-panel.png')
            self.assertIn('attachment://ping-panel.png', str(kwargs['view'].to_components()))
            return NS(id=987)
        channel = NS(history=history, send=AsyncMock(side_effect=send))
        self.bot.get_channel = lambda _: channel
        await self.service.ensure_panel()
        channel.send.assert_awaited_once()
        self.assertTrue(channel.send.call_args.kwargs['file'].fp.closed)
        self.assertEqual(self.service.db.execute("SELECT value FROM settings WHERE key='panel'").fetchone(), ('987',))
        # Saved message deleted: discover no remaining panel and rebuild with banner.
        channel.fetch_message = AsyncMock(side_effect=discord.NotFound(NS(status=404, reason='Not Found'), 'Deleted'))
        await self.service.ensure_panel()
        self.assertEqual(channel.send.await_count, 2)

    async def test_ticket_schedule_banner(self):
        for reduced in (False, True):
            with patch('ticket_views.reduced_staff', return_value=reduced):
                payload = str(TicketPanel(self.service).to_components())
                self.assertEqual('Staff reduzida agora' in payload, reduced)
                self.assertIn('Das 12h', payload)
                self.assertIn('relogio', payload)


if __name__ == '__main__':
    unittest.main()
